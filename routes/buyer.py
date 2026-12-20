import random
from flask import Blueprint, flash, g, jsonify, redirect, render_template, request, session, url_for
from models import Merchant, Order, OrderItem, Product, db
from routes import login_required

buyer_bp = Blueprint("buyer", __name__)


def _get_cart() -> dict:
    return session.setdefault("cart", {})


def _generate_order_code() -> str:
    while True:
        code = f"LB-{random.randint(1000, 9999)}"
        if not Order.query.filter_by(order_code=code).first():
            return code


@buyer_bp.route("/explore")
def explore():
    category = request.args.get("category", "").strip()
    query_text = request.args.get("q", "").strip()

    q = (
        Product.query.join(Merchant)
        .filter(
            Merchant.status == "approved",
            Product.is_active.is_(True),
            Product.stock_qty > 0,
        )
    )
    if category and category.lower() != "all":
        q = q.filter(Product.category.ilike(category))
    if query_text:
        q = q.filter(
            db.or_(
                Product.name.ilike(f"%{query_text}%"),
                Merchant.business_name.ilike(f"%{query_text}%"),
            )
        )

    products = q.order_by(Product.created_at.desc()).all()
    return render_template(
        "buyer/explore.html",
        products=products,
        active_category=category,
        search_query=query_text,
    )


@buyer_bp.route("/nearby")
def nearby():
    merchants = Merchant.query.filter_by(status="approved").order_by(Merchant.distance_km.asc()).all()
    featured_product = (
        Product.query.join(Merchant)
        .filter(Merchant.status == "approved", Product.is_active.is_(True), Product.stock_qty > 0)
        .order_by(Product.created_at.desc())
        .first()
    )
    return render_template(
        "buyer/nearby.html",
        merchants=merchants,
        featured_product=featured_product,
    )


@buyer_bp.route("/food/<int:product_id>")
def food_detail(product_id: int):
    product = Product.query.get_or_404(product_id)
    return render_template("buyer/food_detail.html", product=product)


@buyer_bp.route("/cart/add/<int:product_id>", methods=["POST"])
def cart_add(product_id: int):
    product = Product.query.get_or_404(product_id)
    try:
        qty = int(request.form.get("quantity", 1))
    except ValueError:
        qty = 1
    qty = max(1, min(qty, product.stock_qty or 1))

    cart = _get_cart()
    key = str(product.id)
    current = int(cart.get(key, 0))
    cart[key] = min(product.stock_qty, current + qty)
    session.modified = True

    flash(f"Added {qty}x {product.name} to your reservation.", "success")
    return redirect(url_for("buyer.reservation"))


@buyer_bp.route("/cart/update/<int:product_id>", methods=["POST"])
def cart_update(product_id: int):
    product = Product.query.get_or_404(product_id)
    data = request.get_json(silent=True) or request.form
    try:
        qty = int(data.get("quantity", 1))
    except (TypeError, ValueError):
        qty = 1

    cart = _get_cart()
    key = str(product.id)
    if qty <= 0:
        cart.pop(key, None)
    else:
        cart[key] = min(qty, max(1, product.stock_qty))
    session.modified = True

    if request.is_json:
        return jsonify({"ok": True, "cart": cart})
    return redirect(url_for("buyer.reservation"))


@buyer_bp.route("/reservation")
def reservation():
    cart = _get_cart()
    items = []
    total_price = 0
    total_saved = 0
    total_weight = 0.0

    for pid_str, qty in list(cart.items()):
        product = Product.query.get(int(pid_str))
        if not product or not product.is_available:
            continue
        safe_qty = min(int(qty), product.stock_qty)
        line_total = product.rescue_price * safe_qty
        line_saved = (product.original_price - product.rescue_price) * safe_qty
        line_weight = round(product.weight_kg * safe_qty, 2)
        items.append({"product": product, "qty": safe_qty, "subtotal": line_total, "weight": line_weight})
        total_price += line_total
        total_saved += line_saved
        total_weight += line_weight

    return render_template(
        "buyer/reservation.html",
        items=items,
        total_price=total_price,
        total_saved=total_saved,
        total_weight=round(total_weight, 2),
    )


@buyer_bp.route("/orders/create", methods=["POST"])
@login_required
def create_order():
    cart = _get_cart()
    if not cart:
        flash("Your reservation bag is empty.", "error")
        return redirect(url_for("buyer.explore"))

    selected_items = []
    for pid_str, qty in cart.items():
        product = Product.query.get(int(pid_str))
        if product and product.is_available:
            safe_qty = min(int(qty), product.stock_qty)
            if safe_qty > 0:
                selected_items.append((product, safe_qty))

    if not selected_items:
        session.pop("cart", None)
        flash("Selected items are no longer available.", "error")
        return redirect(url_for("buyer.explore"))

    # Group by first merchant for single-store pickup pass
    merchant_id = selected_items[0][0].merchant_id
    total_price = 0
    total_saved = 0
    total_weight = 0.0

    order = Order(
        order_code=_generate_order_code(),
        buyer_id=g.current_user.id,
        merchant_id=merchant_id,
        total_price=0,
        total_saved=0,
        total_weight_kg=0.0,
        status="reserved",
    )
    db.session.add(order)
    db.session.flush()

    for product, qty in selected_items:
        if product.merchant_id != merchant_id:
            continue
        item = OrderItem(
            order_id=order.id,
            product_id=product.id,
            product_name=product.name,
            quantity=qty,
            unit_price=product.rescue_price,
            unit_original_price=product.original_price,
            unit_weight_kg=product.weight_kg,
        )
        db.session.add(item)
        product.stock_qty = max(0, product.stock_qty - qty)
        total_price += product.rescue_price * qty
        total_saved += (product.original_price - product.rescue_price) * qty
        total_weight += product.weight_kg * qty

    order.total_price = total_price
    order.total_saved = total_saved
    order.total_weight_kg = round(total_weight, 2)
    db.session.commit()

    session.pop("cart", None)
    flash(f"Reservation {order.order_code} confirmed!", "success")
    return redirect(url_for("buyer.pickup_pass", order_code=order.order_code))


@buyer_bp.route("/orders/<order_code>/pass")
@login_required
def pickup_pass(order_code: str):
    order = Order.query.filter_by(order_code=order_code).first_or_404()
    return render_template("buyer/qr_pickup_pass.html", order=order)


@buyer_bp.route("/orders/latest-pass")
@login_required
def latest_pass():
    order = (
        Order.query.filter_by(buyer_id=g.current_user.id)
        .order_by(Order.created_at.desc())
        .first()
    )
    if not order:
        flash("You do not have an active pickup pass yet.", "info")
        return redirect(url_for("buyer.explore"))
    return redirect(url_for("buyer.pickup_pass", order_code=order.order_code))


@buyer_bp.route("/profile/impact")
@login_required
def impact_profile():
    orders = (
        Order.query.filter_by(buyer_id=g.current_user.id)
        .order_by(Order.created_at.desc())
        .all()
    )
    counted = [o for o in orders if o.status in ("reserved", "completed")]
    total_meals = sum(sum(i.quantity for i in o.items) for o in counted)
    total_weight_kg = round(sum(o.total_weight_kg for o in counted), 2)
    total_saved_k = sum(o.total_saved for o in counted)
    co2_avoided_kg = round(total_weight_kg * 2.5, 2)

    return render_template(
        "buyer/impact_profile.html",
        user=g.current_user,
        orders=orders,
        total_meals=total_meals,
        total_weight_kg=total_weight_kg,
        total_saved_k=total_saved_k,
        co2_avoided_kg=co2_avoided_kg,
    )
