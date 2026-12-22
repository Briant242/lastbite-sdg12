from flask import Blueprint, abort, flash, g, jsonify, redirect, render_template, request, url_for

from clock import now_hhmm, now_local, today, utcnow
from images import ImageError, process_upload
from models import Merchant, Order, OrderItem, Product, User, db
from routes import login_required, start_session, vendor_required
from services import cancel_order, complete_order, expire_stale_orders
from utils import ValidationError, email_error, parse_float, parse_int, parse_time, password_error

vendor_bp = Blueprint("vendor", __name__)

CATEGORIES = ("Bakery", "Meals", "Drinks", "Produce")


def _category(raw: str, default: str = "Bakery") -> str:
    value = (raw or "").strip().title()
    return value if value in CATEGORIES else default


# ---------------------------------------------------------------- registration
@vendor_bp.route("/merchant/register", methods=["GET", "POST"])
def register():
    """Store registration. Guests create the account and apply in one step, so they can sign in
    later to check the status. Signed-in buyers only fill in the store details."""
    user = g.current_user
    merchant = user.merchant if user else None
    if user and user.role == "admin":
        flash("Admin accounts cannot register a store.", "error")
        return redirect(url_for("admin.verifications"))
    # pending or approved stores do not re-register; rejected ones may re-apply
    if merchant is not None and merchant.status != "rejected":
        return redirect(url_for("vendor.pending"))

    def render(error=None, status=200):
        return render_template("vendor/merchant_register.html", merchant=merchant, error=error,
                               form=request.form), status

    if request.method == "POST":
        business_name = " ".join(request.form.get("business_name", "").split())[:150]
        address = request.form.get("address", "").strip()[:255] or "Lumajang"
        food_category = _category(request.form.get("food_category"))

        error = None
        if len(business_name) < 2:
            error = "Enter a store name of at least 2 characters."

        if user is None and not error:
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            error = (email_error(email) or password_error(password)
                     or (None if password == request.form.get("confirm_password", "")
                         else "The passwords do not match."))
            if not error and User.query.filter_by(email=email).first():
                error = "That email is already registered. Sign in as a vendor, or use another email."
            if not error:
                user = User(name=request.form.get("owner_name", "").strip()[:120] or business_name,
                            email=email, role="vendor")
                user.set_password(password)
                db.session.add(user)
                db.session.flush()
        if error:
            db.session.rollback()
            return render(error, 400)

        if merchant is None:
            merchant = Merchant(owner_id=user.id, business_name=business_name, business_email=user.email,
                                address=address, food_category=food_category, status="pending")
            db.session.add(merchant)
        else:  # re-apply after a rejection
            merchant.business_name = business_name
            merchant.address = address
            merchant.food_category = food_category
            merchant.status = "pending"
            merchant.rejection_reason = None
        if user.role == "buyer":
            user.role = "vendor"
        db.session.commit()
        start_session(user)
        flash("Application sent. Sign in any time to check its status.", "success")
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
    expire_stale_orders()
    products = (Product.query.filter_by(merchant_id=merchant.id).filter(Product.deleted_at.is_(None))
                .order_by(Product.created_at.desc()).all())
    month_start = now_local().replace(day=1, hour=0, minute=0, second=0, microsecond=0).astimezone(utcnow().tzinfo)
    month_kg = db.session.query(db.func.coalesce(db.func.sum(Order.total_weight_kg), 0.0)).filter(
        Order.merchant_id == merchant.id, Order.status == "completed", Order.completed_at >= month_start).scalar()
    waiting = Order.query.filter_by(merchant_id=merchant.id, status="reserved").count()
    return render_template(
        "vendor/dashboard.html", merchant=merchant,
        live=[p for p in products if p.is_listing_open], ended=[p for p in products if not p.is_listing_open],
        active_count=sum(1 for p in products if p.is_available), month_kg=round(month_kg or 0, 2), waiting=waiting,
    )


def _product_fields(form) -> dict:
    """Validate the add/edit form. Raises ValidationError."""
    name = form.get("name", "").strip()[:150]
    if not name:
        raise ValidationError("Enter a product name.")
    original_price = parse_int(form.get("original_price"), "Normal price", 1000, 10_000_000)
    rescue_price = parse_int(form.get("rescue_price"), "Rescue price", 500, 10_000_000)
    if rescue_price >= original_price:
        raise ValidationError("The rescue price must be lower than the normal price.")
    fields = dict(
        name=name, category=_category(form.get("category")),
        description=form.get("description", "").strip()[:1000],
        original_price=original_price, rescue_price=rescue_price,
        stock_qty=parse_int(form.get("stock_qty"), "Stock", 0, 9999),
        weight_kg=parse_float(form.get("weight_kg"), "Weight", 0.05, 50),
        pickup_start=parse_time(form.get("pickup_start", "20:00"), "Start time"),
        pickup_end=parse_time(form.get("pickup_end", "21:30"), "End time"),
    )
    if fields["pickup_end"] <= fields["pickup_start"]:
        raise ValidationError("The end time must be after the start time.")
    photo = request.files.get("photo")
    if photo and photo.filename:
        try:
            fields["image_data"], fields["image_hash"] = process_upload(photo)
        except ImageError as exc:
            raise ValidationError(str(exc))
    return fields


def _product_form(product=None, form=None, status=200):
    if form is None:
        form = {} if product is None else {
            "name": product.name, "category": product.category, "description": product.description,
            "original_price": product.original_price, "rescue_price": product.rescue_price,
            "stock_qty": product.stock_qty, "weight_kg": product.weight_kg,
            "pickup_start": product.pickup_start, "pickup_end": product.pickup_end,
        }
    return render_template("vendor/product_form.html", product=product, form=form), status


@vendor_bp.route("/vendor/products/new", methods=["GET", "POST"])
@vendor_required
def add_product():
    if request.method != "POST":
        return _product_form()
    try:
        fields = _product_fields(request.form)
        if fields["stock_qty"] < 1:
            raise ValidationError("Stock must be at least 1.")
        if fields["pickup_end"] < now_hhmm():
            raise ValidationError("That pickup end time has already passed today.")
    except ValidationError as exc:
        flash(str(exc), "error")
        return _product_form(form=request.form, status=400)

    product = Product(merchant_id=g.merchant.id, is_active=True, listed_on=today(), **fields)
    db.session.add(product)
    db.session.commit()
    flash(f"Published '{product.name}' for today.", "success")
    return redirect(url_for("vendor.dashboard"))


def _own_product_or_404(product_id: int) -> Product:
    product = db.get_or_404(Product, product_id)
    if product.merchant_id != g.merchant.id or product.deleted_at is not None:
        abort(404)  # 404, not 403, so other stores' ids cannot be probed
    return product


@vendor_bp.route("/vendor/products/<int:product_id>/edit", methods=["GET", "POST"])
@vendor_required
def edit_product(product_id: int):
    product = _own_product_or_404(product_id)
    if request.method != "POST":
        return _product_form(product)
    try:
        fields = _product_fields(request.form)
    except ValidationError as exc:
        flash(str(exc), "error")
        return _product_form(product, request.form, 400)
    for key, value in fields.items():
        setattr(product, key, value)
    db.session.commit()
    flash(f"Saved '{product.name}'.", "success")
    return redirect(url_for("vendor.dashboard"))


@vendor_bp.route("/vendor/products/<int:product_id>/relist", methods=["POST"])
@vendor_required
def relist_product(product_id: int):
    product = _own_product_or_404(product_id)
    if product.pickup_end < now_hhmm():
        flash("Today's pickup window has already ended. Change the pickup time first.", "error")
        return redirect(url_for("vendor.edit_product", product_id=product.id))
    if product.stock_qty < 1:
        flash("Set the stock for today before relisting.", "error")
        return redirect(url_for("vendor.edit_product", product_id=product.id))
    product.listed_on = today()
    product.is_active = True
    db.session.commit()
    flash(f"'{product.name}' is listed for today.", "success")
    return redirect(url_for("vendor.dashboard"))


@vendor_bp.route("/vendor/products/<int:product_id>/delete", methods=["POST"])
@vendor_required
def delete_product(product_id: int):
    product = _own_product_or_404(product_id)
    name = product.name
    if OrderItem.query.filter_by(product_id=product.id).first() is None:
        db.session.delete(product)
    else:  # keep the row for order history
        product.deleted_at = utcnow()
        product.is_active = False
    db.session.commit()
    flash(f"Deleted '{name}'.", "success")
    return redirect(url_for("vendor.dashboard"))


@vendor_bp.route("/vendor/products/<int:product_id>/stock", methods=["POST"])
@vendor_required
def update_stock(product_id: int):
    product = _own_product_or_404(product_id)
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = request.form
    try:
        if "stock_qty" in data:
            new_qty = parse_int(data["stock_qty"], "Stock", 0, 9999)
        else:
            delta = parse_int(data.get("delta", 0), "Stock change", -9999, 9999)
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
            flash(f"Order {code} was not found.", "error")
            return redirect(url_for("vendor.scanner"))
        if action == "cancel":
            ok = cancel_order(order, merchant_id=merchant.id, reason="Cancelled by the store.")
            flash(f"Order {code} cancelled. Stock returned." if ok else f"Order {code} cannot be cancelled.",
                  "success" if ok else "error")
        else:
            ok = complete_order(order, merchant.id)
            flash(f"Cash received for order {code}." if ok
                  else f"Order {code} is already {order.status}.", "success" if ok else "info")
        return redirect(url_for("vendor.scanner", code=code))

    code = request.args.get("code", "").strip().upper()
    order = None
    if code:
        order = Order.query.filter_by(order_code=code, merchant_id=merchant.id).first()
    waiting = (Order.query.filter_by(merchant_id=merchant.id, status="reserved")
               .order_by(Order.created_at.asc()).limit(20).all())
    return render_template("vendor/qr_scanner.html", order=order, search_code=code, waiting=waiting)
