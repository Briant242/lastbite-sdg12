"""Business logic that must be atomic and consistent (store status, orders, stock, accounts)."""
from datetime import timedelta

from flask import current_app
from sqlalchemy import or_, update
from sqlalchemy.exc import IntegrityError

from clock import deadline_utc, today, utcnow
from models import Merchant, Order, OrderItem, PasswordReset, Product, User, db, new_order_code

MAX_OPEN_RESERVATIONS = 2


class ServiceError(Exception):
    """Message that is safe to show to the user."""


# ---------------------------------------------------------------------------
# Store verification state machine
#   pending  -> approved | rejected
#   approved -> pending  (revoke / review again)
#   rejected -> pending  (reopen)
# approved <-> rejected must always pass through pending.
# ---------------------------------------------------------------------------
MERCHANT_TRANSITIONS = {
    "pending": {"approved", "rejected"},
    "approved": {"pending"},
    "rejected": {"pending"},
}


def transition_merchant(merchant_id: int, new_status: str, admin_id: int, reason: str | None = None) -> Merchant:
    merchant = db.session.get(Merchant, merchant_id)
    if merchant is None:
        raise ServiceError("Store not found.")
    if merchant.deleted_at is not None:
        raise ServiceError("This store's account was deleted, so it cannot be reviewed again.")
    old = merchant.status
    if new_status not in MERCHANT_TRANSITIONS.get(old, set()):
        raise ServiceError(f"Cannot change status from '{old}' to '{new_status}'.")
    reason = (reason or "").strip()[:255] or None
    if new_status == "rejected" and not reason:
        raise ServiceError("A rejection reason is required.")

    # Conditional UPDATE: if another admin changed the status first, rowcount is 0.
    result = db.session.execute(
        update(Merchant)
        .where(Merchant.id == merchant_id, Merchant.status == old)
        .values(status=new_status, reviewed_by_id=admin_id, reviewed_at=utcnow(),
                rejection_reason=reason if new_status == "rejected" else None)
    )
    if result.rowcount != 1:
        db.session.rollback()
        raise ServiceError("Another admin already changed this store. Reload the page.")
    db.session.commit()
    if old == "approved":
        cancel_store_orders(merchant_id, "The store is being reviewed again.")
    db.session.refresh(merchant)
    return merchant


# ---------------------------------------------------------------------------
# Orders
# ---------------------------------------------------------------------------
def _order_for_token(buyer_id: int, token: str | None) -> Order | None:
    if not token:
        return None
    return Order.query.filter_by(checkout_token=token, buyer_id=buyer_id).first()


def place_order(buyer_id: int, cart: dict, token: str | None = None) -> Order:
    """Create an order from the bag. All or nothing; stock is taken atomically.
    Sending the same checkout token again returns the first order."""
    expire_stale_orders()
    token = (token or "")[:64] or None

    # A no-op write on the buyer row serialises concurrent checkouts by the same buyer
    # (row lock on PostgreSQL, write lock on SQLite) until commit or rollback.
    db.session.execute(update(User).where(User.id == buyer_id).values(session_version=User.session_version))

    existing = _order_for_token(buyer_id, token)
    if existing:
        db.session.rollback()
        return existing
    if Order.query.filter_by(buyer_id=buyer_id, status="reserved").count() >= MAX_OPEN_RESERVATIONS:
        db.session.rollback()
        raise ServiceError(f"You already have {MAX_OPEN_RESERVATIONS} open reservations. "
                           "Pick one up or cancel it before reserving again.")

    wanted: list[tuple[Product, int]] = []
    for pid_str, qty in cart.items():
        try:
            product = db.session.get(Product, int(pid_str), populate_existing=True)
            qty = int(qty)
        except (TypeError, ValueError):
            continue
        if product is None or qty < 1:
            continue
        if not product.is_available:
            name = product.name
            db.session.rollback()
            raise ServiceError(f"'{name}' is no longer available. Remove it from your bag.")
        wanted.append((product, qty))

    if not wanted:
        db.session.rollback()
        raise ServiceError("Your bag is empty, or its items are no longer available.")
    if len({p.merchant_id for p, _ in wanted}) > 1:
        db.session.rollback()
        raise ServiceError("A reservation can only come from one store.")

    code = new_order_code()
    while Order.query.filter_by(order_code=code).first() is not None:
        code = new_order_code()
    order = Order(
        order_code=code, buyer_id=buyer_id, merchant_id=wanted[0][0].merchant_id,
        total_price=0, total_saved=0, total_weight_kg=0.0, status="reserved", checkout_token=token,
        pickup_deadline=min(deadline_utc(today(), p.pickup_end) for p, _ in wanted),
    )
    db.session.add(order)
    try:
        db.session.flush()
    except IntegrityError:
        db.session.rollback()
        existing = _order_for_token(buyer_id, token)
        if existing:
            return existing
        raise ServiceError("Could not create the order. Please try again.")

    total_price = total_saved = 0
    total_weight = 0.0
    for product, qty in wanted:
        # Atomic stock decrement: fails if another buyer took the stock first.
        res = db.session.execute(
            update(Product)
            .where(Product.id == product.id, Product.stock_qty >= qty, Product.is_active.is_(True))
            .values(stock_qty=Product.stock_qty - qty)
        )
        if res.rowcount != 1:
            name = product.name
            db.session.rollback()
            raise ServiceError(f"Not enough stock left for '{name}'.")
        db.session.add(OrderItem(
            order_id=order.id, product_id=product.id, product_name=product.name, quantity=qty,
            unit_price=product.rescue_price, unit_original_price=product.original_price,
            unit_weight_kg=product.weight_kg,
        ))
        total_price += product.rescue_price * qty
        total_saved += (product.original_price - product.rescue_price) * qty
        total_weight += product.weight_kg * qty

    order.total_price = total_price
    order.total_saved = total_saved
    order.total_weight_kg = round(total_weight, 2)
    db.session.commit()
    return order


def _close_order(order_id: int, new_status: str, restock: bool, merchant_id: int | None = None,
                 buyer_id: int | None = None, reason: str | None = None) -> bool:
    """Move reserved -> completed / cancelled / expired atomically. True on success."""
    cond = [Order.id == order_id, Order.status == "reserved"]
    if merchant_id is not None:
        cond.append(Order.merchant_id == merchant_id)
    if buyer_id is not None:
        cond.append(Order.buyer_id == buyer_id)
    values = {"status": new_status, "cancel_reason": reason}
    values["completed_at" if new_status == "completed" else "cancelled_at"] = utcnow()
    res = db.session.execute(update(Order).where(*cond).values(**values))
    if res.rowcount != 1:
        db.session.rollback()
        return False
    if restock:
        for item in db.session.query(OrderItem).filter_by(order_id=order_id).all():
            db.session.execute(
                update(Product).where(Product.id == item.product_id)
                .values(stock_qty=Product.stock_qty + item.quantity)
            )
    db.session.commit()
    return True


def complete_order(order: Order, merchant_id: int) -> bool:
    return _close_order(order.id, "completed", restock=False, merchant_id=merchant_id)


def cancel_order(order: Order, *, merchant_id: int | None = None, buyer_id: int | None = None,
                 reason: str | None = None) -> bool:
    return _close_order(order.id, "cancelled", restock=True, merchant_id=merchant_id, buyer_id=buyer_id,
                        reason=reason)


def _cancel_matching(reason: str, **filters) -> int:
    ids = [oid for (oid,) in db.session.query(Order.id).filter_by(status="reserved", **filters).all()]
    return sum(1 for oid in ids if _close_order(oid, "cancelled", restock=True, reason=reason))


def cancel_store_orders(merchant_id: int, reason: str) -> int:
    return _cancel_matching(reason, merchant_id=merchant_id)


def cancel_buyer_orders(buyer_id: int, reason: str) -> int:
    return _cancel_matching(reason, buyer_id=buyer_id)


def expire_stale_orders() -> int:
    """Return stock for reservations past their pickup deadline. Called when order data is shown."""
    now = utcnow()
    age_cutoff = now - timedelta(hours=current_app.config.get("ORDER_EXPIRY_HOURS", 24))
    stale = db.session.query(Order.id).filter(
        Order.status == "reserved",
        or_(Order.pickup_deadline < now,
            db.and_(Order.pickup_deadline.is_(None), Order.created_at < age_cutoff)),
    ).all()
    return sum(1 for (oid,) in stale if _close_order(oid, "expired", restock=True))


# ------------------------------------------------------------------ accounts
def deactivate_account(user: User) -> None:
    cancel_buyer_orders(user.id, "The buyer deactivated their account.")
    if user.merchant is not None:
        cancel_store_orders(user.merchant.id, "The store is no longer available.")
    user.is_active = False
    db.session.commit()


def delete_account(user: User) -> None:
    """Permanently delete an account.

    - Open reservations are cancelled first, so stock returns to stores.
    - Buyers: order history is deleted with the account.
    - Vendors: a store without orders is deleted. A store that other buyers ordered from is
      anonymised and marked deleted, so their history stays intact.
    """
    uid = user.id
    merchant_id = user.merchant.id if user.merchant else None

    cancel_buyer_orders(uid, "The buyer deleted their account.")
    if merchant_id is not None:
        cancel_store_orders(merchant_id, "The store closed its account.")
    db.session.expire_all()

    for order in Order.query.filter_by(buyer_id=uid).all():
        db.session.delete(order)  # items cascade
    db.session.flush()

    merchant = db.session.get(Merchant, merchant_id) if merchant_id is not None else None
    if merchant is not None:
        if Order.query.filter_by(merchant_id=merchant.id).count() == 0:
            db.session.delete(merchant)  # products cascade
        else:
            merchant.owner_id = None
            merchant.business_email = f"deleted-{merchant.id}@deleted.invalid"
            merchant.status = "rejected"
            merchant.rejection_reason = "Vendor account was deleted"
            merchant.deleted_at = utcnow()
            for p in merchant.products:
                p.is_active = False
                p.stock_qty = 0
                p.image_data = None
                p.image_hash = None
    db.session.flush()

    Merchant.query.filter_by(reviewed_by_id=uid).update({"reviewed_by_id": None})
    PasswordReset.query.filter_by(user_id=uid).delete()
    PasswordReset.query.filter_by(created_by_id=uid).update({"created_by_id": None})
    db.session.delete(db.session.get(User, uid))
    db.session.commit()
