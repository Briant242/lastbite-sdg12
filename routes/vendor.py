from flask import Blueprint, abort, flash, g, jsonify, redirect, render_template, request, session, url_for
from models import Merchant, Order, Product, User, db, utcnow
from images import ImageError, process_upload
from routes import login_required, vendor_required
from services import cancel_order, complete_order, expire_stale_orders
from utils import ValidationError, email_error, parse_float, parse_int, parse_time, password_error

vendor_bp = Blueprint("vendor", __name__)

CATEGORIES = ("Bakery", "Meals", "Drinks", "Produce")


def _category(raw: str, default: str = "Bakery") -> str:
    value = (raw or "").strip().title()
    return value if value in CATEGORIES else default


# ---------------------------------------------------------------- registrasi
@vendor_bp.route("/merchant/register", methods=["GET", "POST"])
def register():
    """Pendaftaran mitra. Tamu langsung membuat akun (email + password) sekaligus mengajukan toko,
    sehingga bisa masuk kapan saja untuk melihat status. Pembeli yang sudah login cukup mengisi data toko."""
    user = g.current_user
    merchant = user.merchant if user else None
    if user and user.role == "admin":
        flash("Akun admin tidak bisa mendaftarkan toko.", "error")
        return redirect(url_for("admin.verifications"))
    # toko yang masih pending/approved tidak perlu daftar ulang; yang rejected boleh ajukan ulang
    if merchant is not None and merchant.status != "rejected":
        return redirect(url_for("vendor.pending"))

    def render(error=None, status=200):
        return render_template("vendor/merchant_register.html", merchant=merchant, error=error, form=request.form), status

    if request.method == "POST":
        business_name = " ".join(request.form.get("business_name", "").split())[:150]
        address = request.form.get("address", "").strip()[:255] or "Lumajang"
        food_category = _category(request.form.get("food_category"))

        error = None
        if len(business_name) < 2:
            error = "Nama usaha wajib diisi (minimal 2 karakter)."

        if user is None and not error:
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            error = (email_error(email) or password_error(password)
                     or (None if password == request.form.get("confirm_password", "") else "Konfirmasi password tidak sama."))
            if not error and User.query.filter_by(email=email).first():
                error = "Email ini sudah terdaftar. Silakan masuk sebagai mitra, atau gunakan email lain."
            if not error:
                user = User(name=request.form.get("owner_name", "").strip()[:120] or business_name,
                            email=email, role="vendor")
                user.set_password(password)
                db.session.add(user)
                db.session.flush()
        if error:
            db.session.rollback()
            return render(error, 400)

        contact_email = user.email
        if merchant is None:
            merchant = Merchant(owner_id=user.id, business_name=business_name, business_email=contact_email,
                                address=address, food_category=food_category, status="pending")
            db.session.add(merchant)
        else:  # ajukan ulang setelah ditolak
            merchant.business_name = business_name
            merchant.address = address
            merchant.food_category = food_category
            merchant.status = "pending"
            merchant.rejection_reason = None
        if user.role == "buyer":
            user.role = "vendor"
        db.session.commit()
        session.clear()
        session["user_id"] = user.id
        session.permanent = True
        flash("Pengajuan terkirim! Masuk kapan saja dengan email dan password-mu untuk melihat statusnya.", "success")
        return redirect(url_for("vendor.pending"))

    return render()


@vendor_bp.route("/merchant/pending")
@login_required
def pending():
    merchant = g.current_user.merchant
    if merchant is None:
        return redirect(url_for("vendor.register"))
    if merchant.is_approved:
        return redirect(url_for("vendor.dashboard"))
    return render_template("vendor/merchant_pending.html", merchant=merchant)


# ------------------------------------------------------------------ dashboard
@vendor_bp.route("/vendor/dashboard")
@vendor_required
def dashboard():
    merchant = g.merchant
    products = Product.query.filter_by(merchant_id=merchant.id).order_by(Product.created_at.desc()).all()
    active_count = sum(1 for p in products if p.is_active and p.stock_qty > 0)
    expire_stale_orders()
    month_start = utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    month_kg = db.session.query(db.func.coalesce(db.func.sum(Order.total_weight_kg), 0.0)).filter(
        Order.merchant_id == merchant.id, Order.status == "completed", Order.completed_at >= month_start).scalar()
    waiting = Order.query.filter_by(merchant_id=merchant.id, status="reserved").count()
    return render_template("vendor/dashboard.html", merchant=merchant, products=products, active_count=active_count,
                           month_kg=round(month_kg or 0, 2), waiting=waiting)


@vendor_bp.route("/vendor/products/new", methods=["GET", "POST"])
@vendor_required
def add_product():
    merchant = g.merchant
    if request.method == "POST":
        form = request.form
        try:
            name = form.get("name", "").strip()[:150]
            if not name:
                raise ValidationError("Nama produk wajib diisi.")
            original_price = parse_int(form.get("original_price"), "Harga normal", 1000, 10_000_000)
            rescue_price = parse_int(form.get("rescue_price"), "Harga rescue", 500, 10_000_000)
            if rescue_price >= original_price:
                raise ValidationError("Harga rescue harus lebih murah dari harga normal.")
            stock_qty = parse_int(form.get("stock_qty"), "Stok", 1, 9999)
            weight_kg = parse_float(form.get("weight_kg"), "Berat", 0.05, 50)
            pickup_start = parse_time(form.get("pickup_start", "20:00"), "Jam mulai")
            pickup_end = parse_time(form.get("pickup_end", "21:30"), "Jam selesai")
            if pickup_end <= pickup_start:
                raise ValidationError("Jam selesai harus setelah jam mulai.")

            image_data = image_hash = None
            photo = request.files.get("photo")
            if photo and photo.filename:
                try:
                    image_data, image_hash = process_upload(photo)
                except ImageError as exc:
                    raise ValidationError(str(exc))
        except ValidationError as exc:
            flash(str(exc), "error")
            return render_template("vendor/add_product.html", merchant=merchant, form=form), 400

        product = Product(
            merchant_id=merchant.id, name=name, category=_category(form.get("category")),
            description=form.get("description", "").strip()[:1000],
            original_price=original_price, rescue_price=rescue_price, stock_qty=stock_qty,
            weight_kg=weight_kg, pickup_start=pickup_start, pickup_end=pickup_end,
            image_url="images/products/croissant.webp", image_data=image_data, image_hash=image_hash,
            is_active=True,
        )
        db.session.add(product)
        db.session.commit()
        flash(f"Published '{product.name}' successfully.", "success")
        return redirect(url_for("vendor.dashboard"))

    return render_template("vendor/add_product.html", merchant=merchant, form={})


def _own_product_or_404(product_id: int) -> Product:
    product = db.get_or_404(Product, product_id)
    if product.merchant_id != g.merchant.id:
        # 404, bukan 403, supaya ID produk toko lain tidak bisa diprobe
        abort(404)
    return product


@vendor_bp.route("/vendor/products/<int:product_id>/stock", methods=["POST"])
@vendor_required
def update_stock(product_id: int):
    product = _own_product_or_404(product_id)
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = request.form
    try:
        if "stock_qty" in data:
            new_qty = parse_int(data["stock_qty"], "Stok", 0, 9999)
        else:
            delta = parse_int(data.get("delta", 0), "Perubahan stok", -9999, 9999)
            new_qty = max(0, min(9999, product.stock_qty + delta))
    except ValidationError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    product.stock_qty = new_qty
    db.session.commit()
    return jsonify({"ok": True, "product_id": product.id, "stock_qty": product.stock_qty})


@vendor_bp.route("/vendor/products/<int:product_id>/toggle", methods=["POST"])
@vendor_required
def toggle_product(product_id: int):
    product = _own_product_or_404(product_id)
    product.is_active = not product.is_active
    db.session.commit()
    return jsonify({"ok": True, "product_id": product.id, "is_active": product.is_active})


# -------------------------------------------------------------------- scanner
@vendor_bp.route("/vendor/scanner", methods=["GET", "POST"])
@vendor_required
def scanner():
    merchant = g.merchant
    expire_stale_orders()

    if request.method == "POST":
        code = request.form.get("order_code", "").strip().upper()
        action = request.form.get("action", "complete")
        order = Order.query.filter_by(order_code=code, merchant_id=merchant.id).first()
        if order is None:
            flash(f"Order {code} not found.", "error")
            return redirect(url_for("vendor.scanner"))
        if action == "cancel":
            ok = cancel_order(order, merchant_id=merchant.id)
            flash(f"Order {code} dibatalkan, stok dikembalikan." if ok else f"Order {code} tidak bisa dibatalkan.",
                  "success" if ok else "error")
        else:
            ok = complete_order(order, merchant.id)
            flash(f"Cash received confirmed for Order #{code}!" if ok
                  else f"Order {code} sudah berstatus {order.status}.", "success" if ok else "info")
        return redirect(url_for("vendor.scanner", code=code))

    code = request.args.get("code", "").strip().upper()
    order = None
    if code:
        order = Order.query.filter_by(order_code=code, merchant_id=merchant.id).first()
        if order is None:
            flash(f"Order {code} not found.", "error")
    waiting = (
        Order.query.filter_by(merchant_id=merchant.id, status="reserved")
        .order_by(Order.created_at.asc()).limit(20).all()
    )
    return render_template("vendor/qr_scanner.html", order=order, search_code=code, waiting=waiting)
