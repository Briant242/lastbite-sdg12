import segno
from flask import Blueprint, abort, flash, g, jsonify, redirect, render_template, request, session, url_for
from models import Merchant, Order, Product, User, db
from routes import login_required
from services import ServiceError, cancel_order, expire_stale_orders, place_order

buyer_bp = Blueprint("buyer", __name__)

MAX_PER_ITEM = 20


def _get_cart() -> dict:
    return session.setdefault("cart", {})


def _int(raw, default=1) -> int:
    try:
        return int(raw)
    except (TypeError, ValueError):
        return default


def _visible_products():
    """Produk yang boleh dilihat/dibeli publik: merchant approved + aktif + ada stok."""
    return (
        Product.query.join(Merchant)
        .outerjoin(User, Merchant.owner_id == User.id)
        .filter(Merchant.status == "approved", Product.is_active.is_(True), Product.stock_qty > 0,
                db.or_(User.id.is_(None), User.is_active.is_(True)))
    )


@buyer_bp.route("/explore")
def explore():
    category = request.args.get("category", "").strip()
    query_text = request.args.get("q", "").strip()[:100]

    q = _visible_products()
    if category and category.lower() != "all":
        q = q.filter(Product.category.ilike(category))
    if query_text:
        like = f"%{query_text}%"
        q = q.filter(db.or_(Product.name.ilike(like), Merchant.business_name.ilike(like)))

    products = q.order_by(Product.created_at.desc()).all()
    return render_template("buyer/explore.html", products=products, active_category=category, search_query=query_text)


@buyer_bp.route("/nearby")
def nearby():
    deals = []
    for m in Merchant.query.filter_by(status="approved").order_by(Merchant.distance_km.asc()).all():
        best = next((p for p in sorted(m.products, key=lambda p: p.rescue_price) if p.is_available), None)
        if best:
            deals.append({
                "merchant": m, "product": best,
                # posisi pin deterministik di peta ilustrasi (persen)
                "left": 14 + (m.id * 37) % 66, "top": 16 + (m.id * 53) % 46,
            })
    return render_template("buyer/nearby.html", deals=deals)


@buyer_bp.route("/food/<int:product_id>")
def food_detail(product_id: int):
    product = db.get_or_404(Product, product_id)
    owner = g.current_user and g.current_user.merchant
    # produk toko yang belum/tidak approved hanya terlihat oleh pemiliknya
    if not product.merchant.is_approved and not (owner and owner.id == product.merchant_id):
        abort(404)
    return render_template("buyer/food_detail.html", product=product)


# ----------------------------------------------------------------------- cart
@buyer_bp.route("/cart/add/<int:product_id>", methods=["POST"])
def cart_add(product_id: int):
    product = db.get_or_404(Product, product_id)
    if not product.is_available:
        flash("Item ini sudah tidak tersedia.", "error")
        return redirect(url_for("buyer.explore"))

    cart = _get_cart()
    for pid in cart:  # satu reservasi = satu toko
        other = db.session.get(Product, int(pid))
        if other and other.merchant_id != product.merchant_id:
            flash(f"Tas reservasimu berisi item dari {other.merchant.business_name}. "
                  "Selesaikan atau kosongkan dulu sebelum memesan dari toko lain.", "error")
            return redirect(url_for("buyer.reservation"))

    qty = max(1, min(_int(request.form.get("quantity", 1)), product.stock_qty, MAX_PER_ITEM))
    key = str(product.id)
    cart[key] = min(product.stock_qty, MAX_PER_ITEM, _int(cart.get(key, 0), 0) + qty)
    session.modified = True
    flash(f"Added {qty}x {product.name} to your reservation.", "success")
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
    elif key in cart:  # hanya ubah item yang memang sudah ada di tas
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
            cart.pop(pid_str, None)  # bersihkan item yang sudah tidak valid
            removed = True
            continue
        safe_qty = max(1, min(_int(qty), product.stock_qty))
        items.append({
            "product": product, "qty": safe_qty, "subtotal": product.rescue_price * safe_qty,
            "weight": round(product.weight_kg * safe_qty, 2),
        })
        total_price += product.rescue_price * safe_qty
        total_saved += (product.original_price - product.rescue_price) * safe_qty
        total_weight += product.weight_kg * safe_qty
    if removed:
        session.modified = True
        flash("Beberapa item sudah tidak tersedia dan dihapus dari tas.", "info")

    return render_template(
        "buyer/reservation.html", items=items, total_price=total_price, total_saved=total_saved,
        total_weight=round(total_weight, 2),
        pickup_by=min((i["product"].pickup_end for i in items), default=None),
    )


# --------------------------------------------------------------------- orders
@buyer_bp.route("/orders/create", methods=["POST"])
@login_required
def create_order():
    cart = _get_cart()
    if not cart:
        flash("Your reservation bag is empty.", "error")
        return redirect(url_for("buyer.explore"))
    if g.current_user.role == "admin":
        flash("Akun admin tidak bisa memesan.", "error")
        return redirect(url_for("admin.verifications"))
    own = g.current_user.merchant
    if own is not None and any(
        (p := db.session.get(Product, _int(pid, 0))) and p.merchant_id == own.id for pid in cart
    ):
        flash("Kamu tidak bisa memesan produk dari tokomu sendiri.", "error")
        return redirect(url_for("buyer.reservation"))
    try:
        order = place_order(g.current_user.id, cart)
    except ServiceError as exc:
        flash(str(exc), "error")
        return redirect(url_for("buyer.reservation"))

    session.pop("cart", None)
    flash(f"Reservation {order.order_code} confirmed!", "success")
    return redirect(url_for("buyer.pickup_pass", order_code=order.order_code))


def _own_order_or_404(order_code: str) -> Order:
    order = Order.query.filter_by(order_code=order_code.upper(), buyer_id=g.current_user.id).first()
    if order is None:
        abort(404)  # milik orang lain = tidak ada
    return order


@buyer_bp.route("/orders/<order_code>/pass")
@login_required
def pickup_pass(order_code: str):
    expire_stale_orders()
    order = _own_order_or_404(order_code)
    qr = segno.make(order.order_code, error="m", micro=False)
    qr_svg = qr.svg_inline(scale=4, border=1, dark="#181D13", light=None, svgclass="w-full h-full", omitsize=True)
    return render_template("buyer/qr_pickup_pass.html", order=order, qr_svg=qr_svg)


@buyer_bp.route("/orders/<order_code>/cancel", methods=["POST"])
@login_required
def cancel(order_code: str):
    order = _own_order_or_404(order_code)
    if cancel_order(order, buyer_id=g.current_user.id):
        flash("Reservasi dibatalkan dan stok dikembalikan.", "success")
    else:
        flash("Reservasi ini tidak bisa dibatalkan lagi.", "error")
    return redirect(url_for("buyer.pickup_pass", order_code=order.order_code))


@buyer_bp.route("/orders/latest-pass")
@login_required
def latest_pass():
    order = Order.query.filter_by(buyer_id=g.current_user.id).order_by(Order.created_at.desc()).first()
    if not order:
        flash("You do not have an active pickup pass yet.", "info")
        return redirect(url_for("buyer.explore"))
    return redirect(url_for("buyer.pickup_pass", order_code=order.order_code))


@buyer_bp.route("/profile/impact")
@login_required
def impact_profile():
    expire_stale_orders()
    orders = Order.query.filter_by(buyer_id=g.current_user.id).order_by(Order.created_at.desc()).all()
    counted = [o for o in orders if o.status in ("reserved", "completed")]
    total_weight_kg = round(sum(o.total_weight_kg for o in counted), 2)
    return render_template(
        "buyer/impact_profile.html", user=g.current_user, orders=orders,
        total_meals=sum(sum(i.quantity for i in o.items) for o in counted),
        total_weight_kg=total_weight_kg,
        total_saved=sum(o.total_saved for o in counted),
        co2_avoided_kg=round(total_weight_kg * 2.5, 2),
    )
