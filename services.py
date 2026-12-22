"""Rules for stores, orders, stock and accounts."""
from datetime import timedelta

from flask import current_app
from sqlalchemy import case, update
from sqlalchemy.exc import IntegrityError

from clock import deadline_utc, today, utcnow
from models import Merchant, Order, OrderItem, PasswordReset, Product, User, db, new_order_code

MAX_OPEN_RESERVATIONS = 2
MAX_STOCK = 9999
MAX_ORDER_VALUE = 2_000_000_000  # what fits in the integer price columns

# Approved and rejected stores go back to pending before they can change again.
MERCHANT_TRANSITIONS = {
    "pending": {"approved", "rejected"},
    "approved": {"pending"},
    "rejected": {"pending"},
}


class ServiceError(Exception):
    """The message is shown to the user."""


def lock_user(user_id: int) -> None:
    """Make other requests for the same user wait until this transaction ends.

    SQLite has no SELECT ... FOR UPDATE, but an update that changes nothing works on both databases.
    """
    db.session.execute(
        update(User).where(User.id == user_id).values(session_version=User.session_version)
    )


# Stores


def transition_merchant(
    merchant_id: int, new_status: str, admin_id: int, reason: str | None = None
) -> Merchant:
    merchant = db.session.get(Merchant, merchant_id)
    if merchant is None:
        raise ServiceError("Store not found.")
    if merchant.deleted_at is not None:
        raise ServiceError("This store's account was deleted, so it cannot be reviewed again.")

    old_status = merchant.status
    if new_status not in MERCHANT_TRANSITIONS[old_status]:
        raise ServiceError(f"Cannot change status from '{old_status}' to '{new_status}'.")
    reason = (reason or "").strip()[:255] or None
    if new_status == "rejected" and reason is None:
        raise ServiceError("A rejection reason is required.")

    # Matching on the old status means only one of two admins clicking at once succeeds.
    changed = db.session.execute(
        update(Merchant)
        .where(Merchant.id == merchant_id, Merchant.status == old_status)
        .values(
            status=new_status,
            reviewed_by_id=admin_id,
            reviewed_at=utcnow(),
            rejection_reason=reason if new_status == "rejected" else None,
        )
    ).rowcount
    if not changed:
        db.session.rollback()
        raise ServiceError("Another admin already changed this store. Reload the page.")
    db.session.commit()

    if old_status == "approved":
        cancel_store_orders(merchant_id, "The store is being reviewed again.")
    db.session.refresh(merchant)
    return merchant


# Stock


def adjust_stock(product_id: int, delta: int) -> None:
    """Add to (or take from) the stock in the database, so sales made meanwhile still count."""
    wanted = Product.stock_qty + delta
    db.session.execute(
        update(Product)
        .where(Product.id == product_id)
        .values(stock_qty=case((wanted < 0, 0), (wanted > MAX_STOCK, MAX_STOCK), else_=wanted))
    )


# Orders


def place_order(
    buyer_id: int, cart: dict, token: str | None = None, expected_total: int | None = None
) -> Order:
    """Reserve everything in the bag, or nothing.

    `token` identifies one checkout page: sending it twice returns the first order.
    `expected_total` is the total the buyer saw. If it changed, they have to look again.
    """
    expire_stale_orders()
    try:
        order = _reserve(buyer_id, cart, token or None, expected_total)
        db.session.commit()
    except ServiceError:
        db.session.rollback()
        raise
    except IntegrityError:
        db.session.rollback()
        raise ServiceError("Could not create the order. Please try again.") from None
    return order


def _reserve(buyer_id: int, cart: dict, token: str | None, expected_total: int | None) -> Order:
    lock_user(buyer_id)

    if token:
        existing = Order.query.filter_by(checkout_token=token, buyer_id=buyer_id).first()
        if existing:
            return existing

    open_orders = Order.query.filter_by(buyer_id=buyer_id, status="reserved").count()
    if open_orders >= MAX_OPEN_RESERVATIONS:
        raise ServiceError(
            f"You already have {MAX_OPEN_RESERVATIONS} open reservations. "
            "Pick one up or cancel it before reserving again."
        )

    products = _lock_products(cart)
    quantities = {p.id: int(cart[str(p.id)]) for p in products}

    total = sum(p.rescue_price * quantities[p.id] for p in products)
    original_total = sum(p.original_price * quantities[p.id] for p in products)
    if original_total > MAX_ORDER_VALUE:
        raise ServiceError("This reservation is too large. Lower the quantities.")
    if expected_total is not None and expected_total != total:
        raise ServiceError(
            "Your bag changed since you opened it. Check the total, then reserve again."
        )

    order = Order(
        order_code=_unused_order_code(),
        buyer_id=buyer_id,
        merchant_id=products[0].merchant_id,
        checkout_token=token,
        status="reserved",
        total_price=total,
        total_saved=original_total - total,
        total_weight_kg=round(sum(p.weight_kg * quantities[p.id] for p in products), 2),
        pickup_deadline=min(deadline_utc(today(), p.pickup_end) for p in products),
    )
    for product in products:
        quantity = quantities[product.id]
        product.stock_qty -= quantity
        order.items.append(
            OrderItem(
                product_id=product.id,
                product_name=product.name,
                quantity=quantity,
                unit_price=product.rescue_price,
                unit_original_price=product.original_price,
                unit_weight_kg=product.weight_kg,
            )
        )
    db.session.add(order)
    return order


def _lock_products(cart: dict) -> list[Product]:
    """Lock the bag's products and store, and check that all of it can be reserved."""
    ids = [int(pid) for pid, quantity in cart.items() if int(quantity) > 0]
    # Always lock in id order. Two buyers locking the same items in opposite order would deadlock.
    products = (
        Product.query.filter(Product.id.in_(ids))
        .order_by(Product.id)
        .populate_existing()
        .with_for_update()
        .all()
    )
    if not products:
        raise ServiceError("Your bag is empty, or its items are no longer available.")

    merchant_ids = {p.merchant_id for p in products}
    if len(merchant_ids) > 1:
        raise ServiceError("A reservation can only come from one store.")
    # Holding the store row stops an admin from closing the store halfway through.
    db.session.get(
        Merchant, merchant_ids.pop(), populate_existing=True, with_for_update={"read": True}
    )

    for product in products:
        if not product.is_available:
            raise ServiceError(f"'{product.name}' is no longer available. Remove it from your bag.")
        if product.stock_qty < int(cart[str(product.id)]):
            raise ServiceError(f"Not enough stock left for '{product.name}'.")
    return products


def _unused_order_code() -> str:
    code = new_order_code()
    while Order.query.filter_by(order_code=code).first():
        code = new_order_code()
    return code


def _close_order(order_id: int, status: str, reason: str | None = None, **owner) -> bool:
    """Close a reservation and, unless it was collected, put the stock back.

    False if it was already closed or does not belong to `owner` (buyer_id or merchant_id).
    """
    closed_at = "completed_at" if status == "completed" else "cancelled_at"
    closed = db.session.execute(
        update(Order)
        .filter_by(id=order_id, status="reserved", **owner)
        .values(status=status, cancel_reason=reason, **{closed_at: utcnow()})
    ).rowcount
    if not closed:
        db.session.rollback()
        return False

    if status != "completed":
        items = OrderItem.query.filter_by(order_id=order_id).order_by(OrderItem.product_id)
        for item in items.all():
            adjust_stock(item.product_id, item.quantity)
    db.session.commit()
    return True


def complete_order(order: Order, merchant_id: int) -> bool:
    return _close_order(order.id, "completed", merchant_id=merchant_id)


def cancel_order(order: Order, reason: str | None = None, **owner) -> bool:
    return _close_order(order.id, "cancelled", reason, **owner)


def _cancel_open_orders(reason: str, **owner) -> None:
    for (order_id,) in db.session.query(Order.id).filter_by(status="reserved", **owner).all():
        _close_order(order_id, "cancelled", reason)


def cancel_store_orders(merchant_id: int, reason: str) -> None:
    _cancel_open_orders(reason, merchant_id=merchant_id)


def cancel_buyer_orders(buyer_id: int, reason: str) -> None:
    _cancel_open_orders(reason, buyer_id=buyer_id)


def expire_stale_orders() -> int:
    """Close reservations nobody collected. There is no scheduler, so pages that show orders or
    stock call this first."""
    now = utcnow()
    oldest = now - timedelta(hours=current_app.config["ORDER_EXPIRY_HOURS"])
    no_deadline = db.and_(Order.pickup_deadline.is_(None), Order.created_at < oldest)
    stale = (
        db.session.query(Order.id)
        .filter(Order.status == "reserved", db.or_(Order.pickup_deadline < now, no_deadline))
        .all()
    )
    return sum(_close_order(order_id, "expired") for (order_id,) in stale)


# Accounts


def deactivate_account(user: User) -> None:
    user.is_active = False  # first, so nothing new can be reserved while we cancel
    db.session.commit()
    cancel_buyer_orders(user.id, "The buyer deactivated their account.")
    if user.merchant is not None:
        cancel_store_orders(user.merchant.id, "The store is no longer available.")


def delete_account(user: User) -> None:
    """Delete the user and their own order history.

    A store that other people ordered from stays as a closed store, so their history keeps
    making sense.
    """
    user_id = user.id
    merchant_id = user.merchant.id if user.merchant else None

    user.is_active = False
    db.session.commit()
    cancel_buyer_orders(user_id, "The buyer deleted their account.")
    if merchant_id is not None:
        cancel_store_orders(merchant_id, "The store closed its account.")
    db.session.expire_all()

    for order in Order.query.filter_by(buyer_id=user_id).all():
        db.session.delete(order)
    db.session.flush()

    if merchant_id is not None:
        _remove_store(db.session.get(Merchant, merchant_id))

    Merchant.query.filter_by(reviewed_by_id=user_id).update({"reviewed_by_id": None})
    PasswordReset.query.filter_by(user_id=user_id).delete()
    PasswordReset.query.filter_by(created_by_id=user_id).update({"created_by_id": None})
    db.session.delete(db.session.get(User, user_id))
    db.session.commit()


def _remove_store(merchant: Merchant) -> None:
    if Order.query.filter_by(merchant_id=merchant.id).count() == 0:
        db.session.delete(merchant)
    else:
        merchant.owner_id = None
        merchant.business_email = f"deleted-{merchant.id}@deleted.invalid"
        merchant.status = "rejected"
        merchant.rejection_reason = "Vendor account was deleted"
        merchant.deleted_at = utcnow()
        for product in merchant.products:
            product.is_active = False
            product.stock_qty = 0
            product.image_data = None
            product.image_hash = None
    db.session.flush()
