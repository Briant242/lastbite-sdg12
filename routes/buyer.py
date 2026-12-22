"""Browsing, the bag and reservations."""
import secrets

import segno
from flask import (
    Blueprint,
    abort,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from sqlalchemy.orm import contains_eager, joinedload, selectinload

from clock import now_hhmm, today
from models import CATEGORIES, Merchant, Order, Product, User, db
from routes import login_required
from services import ServiceError, cancel_order, expire_stale_orders, place_order

buyer_bp = Blueprint("buyer", __name__)

MAX_PER_ITEM = 20
CO2_PER_KG = 2.5  # rough estimate: kg of CO2e per kg of food


def _whole_number(raw, default: int = 1) -> int:
    try:
        return int(raw)
    except (TypeError, ValueError, OverflowError):
        return default


def _available_products():
    """The query version of Product.is_available."""
    return (
        Product.query.join(Product.merchant)
        .outerjoin(Merchant.owner)
        .options(contains_eager(Product.merchant).contains_eager(Merchant.owner))
        .filter(
            Merchant.status == "approved",
            db.or_(User.id.is_(None), User.is_active.is_(True)),
            Product.deleted_at.is_(None),
            Product.is_active.is_(True),
            Product.stock_qty > 0,
            Product.listed_on == today(),
            Product.pickup_end >= now_hhmm(),
        )
    )


@buyer_bp.route("/explore")
def explore():
    expire_stale_orders()
    category = request.args.get("category", "").strip().title()
    search = request.args.get("q", "").strip()[:100]

    products = _available_products()
    if category in CATEGORIES:
        products = products.filter(Product.category == category)
    else:
        category = ""
    if search:
        products = products.filter(
            db.or_(
                Product.name.icontains(search, autoescape=True),
                Merchant.business_name.icontains(search, autoescape=True),
            )
        )
    return render_template(
        "buyer/explore.html",
        products=products.order_by(Product.pickup_end, Product.created_at.desc()).all(),
        active_category=category,
        search_query=search,
    )


@buyer_bp.route("/nearby")
def nearby():
    expire_stale_orders()
    products_by_store: dict[Merchant, list[Product]] = {}
    for product in _available_products().order_by(Product.rescue_price):
        products_by_store.setdefault(product.merchant, []).append(product)

    def nearest_first(entry):
        merchant = entry["merchant"]
        unknown = merchant.distance_km is None
        return unknown, merchant.distance_km or 0, merchant.business_name

    stores = [{"merchant": m, "products": p} for m, p in products_by_store.items()]
    return render_template("buyer/nearby.html", stores=sorted(stores, key=nearest_first))


@buyer_bp.route("/food/<int:product_id>")
def food_detail(product_id: int):
    product = db.get_or_404(Product, product_id)
    is_owner = g.current_user is not None and g.current_user.merchant == product.merchant
    if product.deleted_at is not None or not (product.merchant.is_open or is_owner):
        abort(404)
    return render_template("buyer/food_detail.html", product=product)


# The bag lives in the session as {"product id": quantity}.


def _cart() -> dict:
    session.modified = True
    return session.setdefault("cart", {})


@buyer_bp.route("/cart/add/<int:product_id>", methods=["POST"])
def cart_add(product_id: int):
    product = db.get_or_404(Product, product_id)
    user = g.current_user
    problem = None
    if user is not None and user.role == "admin":
        problem = "Admin accounts cannot reserve food."
    elif user is not None and user.merchant == product.merchant:
        problem = "You cannot reserve food from your own store."
    elif not product.is_available:
        problem = "This item is no longer available."
    if problem:
        flash(problem, "error")
        return redirect(url_for("buyer.explore"))

    cart = _cart()
    for key in list(cart):
        other = db.session.get(Product, int(key))
        if other is None or not other.is_available:
            del cart[key]
        elif other.merchant_id != product.merchant_id:
            flash(
                f"Your bag has items from {other.merchant.business_name}. "
                "Check out or empty it before ordering from another store.",
                "error",
            )
            return redirect(url_for("buyer.reservation"))

    key = str(product.id)
    limit = min(product.stock_qty, MAX_PER_ITEM)
    already = cart.get(key, 0)
    added = max(1, _whole_number(request.form.get("quantity")))
    cart[key] = min(already + added, limit)
    if cart[key] > already:
        flash(f"Added {cart[key] - already} × {product.name} to your bag.", "success")
    else:
        flash(f"Your bag already has the most you can reserve of {product.name}.", "info")
    return redirect(url_for("buyer.reservation"))


@buyer_bp.route("/cart/update/<int:product_id>", methods=["POST"])
def cart_update(product_id: int):
    product = db.get_or_404(Product, product_id)
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = request.form
    quantity = _whole_number(data.get("quantity"))

    cart = _cart()
    key = str(product.id)
    if quantity <= 0:
        cart.pop(key, None)
    elif key in cart:
        cart[key] = min(quantity, max(1, product.stock_qty), MAX_PER_ITEM)

    if request.is_json:
        return jsonify({"ok": True, "cart": cart})
    return redirect(url_for("buyer.reservation"))


@buyer_bp.route("/cart/clear", methods=["POST"])
def cart_clear():
    session.pop("cart", None)
    return redirect(url_for("buyer.reservation"))


def _bag_items() -> list[dict]:
    """Bring the bag in line with today's stock and tell the buyer what changed."""
    cart = _cart()
    items = []
    for key, quantity in list(cart.items()):
        product = db.session.get(Product, int(key))
        if product is None or not product.is_available:
            del cart[key]
            name = product.name if product else "An item"
            flash(f"{name} is no longer available and was removed from your bag.", "info")
            continue
        if quantity > product.stock_qty:
            quantity = cart[key] = product.stock_qty
            flash(f"Only {quantity} × {product.name} left, so we updated your bag.", "info")
        items.append(
            {"product": product, "qty": quantity, "subtotal": product.rescue_price * quantity}
        )
    return items


@buyer_bp.route("/reservation")
def reservation():
    items = _bag_items()
    total_price = sum(i["subtotal"] for i in items)
    full_price = sum(i["product"].original_price * i["qty"] for i in items)
    return render_template(
        "buyer/reservation.html",
        items=items,
        total_price=total_price,
        total_saved=full_price - total_price,
        total_weight=round(sum(i["product"].weight_kg * i["qty"] for i in items), 2),
        pickup_by=min((i["product"].pickup_end for i in items), default=None),
        max_per_item=MAX_PER_ITEM,
        checkout_token=secrets.token_urlsafe(24),
    )


@buyer_bp.route("/orders/create", methods=["POST"])
@login_required
def create_order():
    user = g.current_user
    if user.role == "admin":
        flash("Admin accounts cannot reserve food.", "error")
        return redirect(url_for("admin.verifications"))

    # The second half of a double click arrives after the bag was emptied. Show the same order.
    token = request.form.get("checkout_token", "")[:64]
    order = Order.query.filter_by(checkout_token=token, buyer_id=user.id).first() if token else None
    if order is None:
        cart = session.get("cart")
        if not cart:
            flash("Your bag is empty.", "error")
            return redirect(url_for("buyer.explore"))
        if user.merchant is not None and _has_items_from(user.merchant, cart):
            flash("You cannot reserve food from your own store.", "error")
            return redirect(url_for("buyer.reservation"))
        expected_total = request.form.get("expected_total")
        if expected_total is not None:
            expected_total = _whole_number(expected_total, default=-1)
        try:
            order = place_order(user.id, cart, token, expected_total)
        except ServiceError as error:
            flash(str(error), "error")
            return redirect(url_for("buyer.reservation"))
        session.pop("cart")
        flash(f"Reservation {order.order_code} confirmed.", "success")
    return redirect(url_for("buyer.pickup_pass", order_code=order.order_code))


def _has_items_from(merchant: Merchant, cart: dict) -> bool:
    ids = [int(key) for key in cart]
    return Product.query.filter(Product.id.in_(ids), Product.merchant == merchant).count() > 0


def _own_order_or_404(order_code: str) -> Order:
    return Order.query.filter_by(
        order_code=order_code.upper(), buyer_id=g.current_user.id
    ).first_or_404()


@buyer_bp.route("/orders/<order_code>/pass")
@login_required
def pickup_pass(order_code: str):
    expire_stale_orders()
    order = _own_order_or_404(order_code)
    qr = segno.make(order.order_code, error="m", micro=False)
    qr_svg = qr.svg_inline(border=1, dark="#1B1F1A", light=None, omitsize=True)
    return render_template("buyer/qr_pickup_pass.html", order=order, qr_svg=qr_svg)


@buyer_bp.route("/orders/<order_code>/cancel", methods=["POST"])
@login_required
def cancel(order_code: str):
    order = _own_order_or_404(order_code)
    if cancel_order(order, buyer_id=g.current_user.id):
        flash("Reservation cancelled. The stock went back to the store.", "success")
    else:
        flash("This reservation can no longer be cancelled.", "error")
    return redirect(url_for("buyer.pickup_pass", order_code=order.order_code))


@buyer_bp.route("/orders/latest-pass")
@login_required
def latest_pass():
    """The Pass tab: the newest open reservation, or the history if there is none."""
    expire_stale_orders()
    order = (
        Order.query.filter_by(buyer_id=g.current_user.id, status="reserved")
        .order_by(Order.created_at.desc())
        .first()
    )
    if order is None:
        flash("You have no active pickup pass.", "info")
        return redirect(url_for("buyer.impact_profile"))
    return redirect(url_for("buyer.pickup_pass", order_code=order.order_code))


@buyer_bp.route("/profile/impact")
@login_required
def impact_profile():
    expire_stale_orders()
    orders = (
        Order.query.filter_by(buyer_id=g.current_user.id)
        .options(joinedload(Order.merchant), selectinload(Order.items))
        .order_by(Order.created_at.desc())
        .all()
    )
    collected = [o for o in orders if o.status == "completed"]
    weight = round(sum(o.total_weight_kg for o in collected), 2)
    return render_template(
        "buyer/impact_profile.html",
        user=g.current_user,
        orders=orders,
        total_meals=sum(item.quantity for o in collected for item in o.items),
        total_weight_kg=weight,
        total_saved=sum(o.total_saved for o in collected),
        co2_avoided_kg=round(weight * CO2_PER_KG, 2),
    )
