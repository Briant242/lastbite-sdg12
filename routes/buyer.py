import secrets

import segno
from flask import Blueprint, abort, flash, g, jsonify, redirect, render_template, request, session, url_for

from clock import now_hhmm, today
from models import Merchant, Order, Product, User, db
from routes import login_required
from services import ServiceError, cancel_order, expire_stale_orders, place_order

buyer_bp = Blueprint("buyer", __name__)

MAX_PER_ITEM = 20
CATEGORIES = ("Bakery", "Meals", "Drinks", "Produce")


def _get_cart() -> dict:
    return session.setdefault("cart", {})


def _int(raw, default=1) -> int:
    try:
        return int(raw)
    except (TypeError, ValueError):
        return default


def _visible_products():
    """Publicly visible and buyable: approved store, active owner, live listing with stock."""
    return (
        Product.query.join(Merchant)
        .outerjoin(User, Merchant.owner_id == User.id)
        .filter(Merchant.status == "approved", Product.is_active.is_(True), Product.stock_qty > 0,
                Product.deleted_at.is_(None), Product.listed_on == today(), Product.pickup_end >= now_hhmm(),
                db.or_(User.id.is_(None), User.is_active.is_(True)))
    )


@buyer_bp.route("/explore")
def explore():
    expire_stale_orders()
    raw = request.args.get("category", "").strip().title()
    category = raw if raw in CATEGORIES else ""
    query_text = request.args.get("q", "").strip()[:100]

    q = _visible_products()
    if category:
        q = q.filter(Product.category == category)
    if query_text:
        escaped = query_text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        like = f"%{escaped}%"
        q = q.filter(db.or_(Product.name.ilike(like, escape="\\"), Merchant.business_name.ilike(like, escape="\\")))

    products = q.order_by(Product.pickup_end.asc(), Product.created_at.desc()).all()
    return render_template("buyer/explore.html", products=products, categories=CATEGORIES,
                           active_category=category, search_query=query_text)


@buyer_bp.route("/nearby")
def nearby():
    expire_stale_orders()
    by_store: dict[int, list] = {}
    for p in _visible_products().order_by(Product.rescue_price.asc()).all():
        by_store.setdefault(p.merchant_id, []).append(p)
    stores = [{"merchant": ps[0].merchant, "products": ps} for ps in by_store.values()]
    # nearest first; stores without a known distance go last
    stores.sort(key=lambda s: (s["merchant"].distance_km is None, s["merchant"].distance_km or 0,
                               s["merchant"].business_name))
    return render_template("buyer/nearby.html", stores=stores)


@buyer_bp.route("/food/<int:product_id>")
def food_detail(product_id: int):
    product = db.get_or_404(Product, product_id)
    owner = g.current_user and g.current_user.merchant
    merchant = product.merchant
    hidden = not merchant.is_approved or (merchant.owner is not None and not merchant.owner.is_active)
    if product.deleted_at is not None or (hidden and not (owner and owner.id == merchant.id)):
        abort(404)
    return render_template("buyer/food_detail.html", product=product)


# ----------------------------------------------------------------------- bag
@buyer_bp.route("/cart/add/<int:product_id>", methods=["POST"])
def cart_add(product_id: int):
    product = db.get_or_404(Product, product_id)
    user = g.current_user
    if user is not None and user.role == "admin":
        flash("Admin accounts cannot reserve food.", "error")
        return redirect(url_for("buyer.explore"))
    if user is not None and user.merchant is not None and user.merchant.id == product.merchant_id:
        flash("You cannot reserve food from your own store.", "error")
        return redirect(url_for("buyer.explore"))
    if not product.is_available:
        flash("This item is no longer available.", "error")
        return redirect(url_for("buyer.explore"))

    cart = _get_cart()
    for pid in list(cart):  # one reservation = one store
        other = db.session.get(Product, _int(pid, 0))
        if other is None or not other.is_available:
            cart.pop(pid)
        elif other.merchant_id != product.merchant_id:
            flash(f"Your bag has items from {other.merchant.business_name}. "
                  "Check out or empty it before ordering from another store.", "error")
            return redirect(url_for("buyer.reservation"))

    qty = max(1, min(_int(request.form.get("quantity", 1)), product.stock_qty, MAX_PER_ITEM))
    key = str(product.id)
    cart[key] = min(product.stock_qty, MAX_PER_ITEM, _int(cart.get(key, 0), 0) + qty)
    session.modified = True
    flash(f"Added {qty} × {product.name} to your bag.", "success")
    return redirect(url_for("buyer.reservation"))


@buyer_bp.route("/cart/update/<int:product_id>", methods=["POST"])
def cart_update(product_id: int):
    product = db.get_or_404(Product, product_id)
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = request.form
    qty = _int(data.get("quantity", 1))

    cart = _get_cart()
    key = str(product.id)
    if qty <= 0:
        cart.pop(key, None)
    elif key in cart:  # only change items already in the bag
        cart[key] = min(qty, max(1, product.stock_qty), MAX_PER_ITEM)
    session.modified = True

    if request.is_json:
        return jsonify({"ok": True, "cart": cart})
    return redirect(url_for("buyer.reservation"))


@buyer_bp.route("/cart/clear", methods=["POST"])
def cart_clear():
    session.pop("cart", None)
    return redirect(url_for("buyer.reservation"))


@buyer_bp.route("/reservation")
def reservation():
    cart = _get_cart()
    items, removed = [], False
    total_price = total_saved = 0
    total_weight = 0.0

    for pid_str, qty in list(cart.items()):
        product = db.session.get(Product, _int(pid_str, 0))
        if not product or not product.is_available:
            cart.pop(pid_str, None)
            removed = True
            continue
        safe_qty = max(1, min(_int(qty), product.stock_qty))
        items.append({"product": product, "qty": safe_qty, "subtotal": product.rescue_price * safe_qty})
        total_price += product.rescue_price * safe_qty
        total_saved += (product.original_price - product.rescue_price) * safe_qty
        total_weight += product.weight_kg * safe_qty
    if removed:
        session.modified = True
        flash("Some items are no longer available and were removed from your bag.", "info")

    return render_template(
        "buyer/reservation.html", items=items, total_price=total_price, total_saved=total_saved,
        total_weight=round(total_weight, 2), checkout_token=secrets.token_urlsafe(24),
        pickup_by=min((i["product"].pickup_end for i in items), default=None),
    )


# --------------------------------------------------------------------- orders
@buyer_bp.route("/orders/create", methods=["POST"])
@login_required
def create_order():
    if g.current_user.role == "admin":
        flash("Admin accounts cannot reserve food.", "error")
        return redirect(url_for("admin.verifications"))
    token = request.form.get("checkout_token", "")[:64]
    repeat = Order.query.filter_by(checkout_token=token, buyer_id=g.current_user.id).first() if token else None
    if repeat:  # double submit: show the order that already exists
        return redirect(url_for("buyer.pickup_pass", order_code=repeat.order_code))

    cart = _get_cart()
    if not cart:
        flash("Your bag is empty.", "error")
        return redirect(url_for("buyer.explore"))
    own = g.current_user.merchant
    if own is not None and any(
        (p := db.session.get(Product, _int(pid, 0))) and p.merchant_id == own.id for pid in cart
    ):
        flash("You cannot reserve food from your own store.", "error")
        return redirect(url_for("buyer.reservation"))
    try:
        order = place_order(g.current_user.id, dict(cart), token)
    except ServiceError as exc:
        flash(str(exc), "error")
        return redirect(url_for("buyer.reservation"))

    session.pop("cart", None)
    flash(f"Reservation {order.order_code} confirmed.", "success")
    return redirect(url_for("buyer.pickup_pass", order_code=order.order_code))


def _own_order_or_404(order_code: str) -> Order:
    order = Order.query.filter_by(order_code=order_code.upper(), buyer_id=g.current_user.id).first()
    if order is None:
        abort(404)  # someone else's order does not exist for you
    return order


@buyer_bp.route("/orders/<order_code>/pass")
@login_required
def pickup_pass(order_code: str):
    expire_stale_orders()
    order = _own_order_or_404(order_code)
    qr = segno.make(order.order_code, error="m", micro=False)
    qr_svg = qr.svg_inline(scale=4, border=1, dark="#1B1F1A", light=None, svgclass="w-full h-full", omitsize=True)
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
    """The Pass tab: the active reservation, otherwise the order history."""
    expire_stale_orders()
    order = (Order.query.filter_by(buyer_id=g.current_user.id, status="reserved")
             .order_by(Order.created_at.desc()).first())
    if not order:
        flash("You have no active pickup pass.", "info")
        return redirect(url_for("buyer.impact_profile"))
    return redirect(url_for("buyer.pickup_pass", order_code=order.order_code))


@buyer_bp.route("/profile/impact")
@login_required
def impact_profile():
    expire_stale_orders()
    orders = Order.query.filter_by(buyer_id=g.current_user.id).order_by(Order.created_at.desc()).all()
    collected = [o for o in orders if o.status == "completed"]  # only food actually picked up counts
    total_weight_kg = round(sum(o.total_weight_kg for o in collected), 2)
    return render_template(
        "buyer/impact_profile.html", user=g.current_user, orders=orders,
        total_meals=sum(sum(i.quantity for i in o.items) for o in collected),
        total_weight_kg=total_weight_kg,
        total_saved=sum(o.total_saved for o in collected),
        co2_avoided_kg=round(total_weight_kg * 2.5, 2),
    )
