"""Store registration, products and pickups."""
from datetime import timezone

from flask import Blueprint, abort, flash, g, jsonify, redirect, render_template, request, url_for
from sqlalchemy.exc import IntegrityError

from clock import now_hhmm, now_local, today, utcnow
from images import ImageError, process_upload
from models import CATEGORIES, Merchant, Order, OrderItem, Product, User, db
from routes import login_required, start_session, vendor_required
from services import (
    MAX_STOCK,
    adjust_stock,
    cancel_order,
    complete_order,
    expire_stale_orders,
    lock_user,
)
from utils import (
    ValidationError,
    clean_text,
    email_error,
    new_password_error,
    parse_float,
    parse_int,
    parse_time,
)

vendor_bp = Blueprint("vendor", __name__)


def _category(raw: str | None) -> str:
    value = (raw or "").strip().title()
    return value if value in CATEGORIES else CATEGORIES[0]


# Registration


@vendor_bp.route("/merchant/register", methods=["GET", "POST"])
def register():
    """Guests create an account and apply in one step. Buyers only fill in the store.
    A rejected store can apply again."""
    user = g.current_user
    if user is not None and user.role == "admin":
        flash("Admin accounts cannot register a store.", "error")
        return redirect(url_for("admin.verifications"))

    if user is not None and request.method == "POST":
        lock_user(user.id)  # a double click must not create two stores
        db.session.refresh(user)
    merchant = user.merchant if user else None
    if merchant is not None and merchant.status != "rejected":
        return redirect(url_for("vendor.pending"))

    if request.method == "GET":
        return render_template("vendor/merchant_register.html", merchant=merchant, form={})
    try:
        user = _apply(user, merchant)
    except ValidationError as error:
        db.session.rollback()
        page = render_template(
            "vendor/merchant_register.html", merchant=merchant, form=request.form, error=error
        )
        return page, 400
    start_session(user)
    flash("Application sent. Sign in any time to check its status.", "success")
    return redirect(url_for("vendor.pending"))


def _apply(user: User | None, merchant: Merchant | None) -> User:
    business_name = clean_text(request.form.get("business_name"), 150)
    if len(business_name) < 2:
        raise ValidationError("Enter a store name of at least 2 characters.")
    if user is None:
        user = _new_vendor(business_name)
    if merchant is None:
        merchant = Merchant(owner=user, business_email=user.email)
        db.session.add(merchant)

    user.role = "vendor"
    merchant.business_name = business_name
    merchant.address = clean_text(request.form.get("address"), 255) or "Lumajang"
    merchant.food_category = _category(request.form.get("food_category"))
    merchant.status = "pending"
    merchant.rejection_reason = None
    try:
        db.session.commit()
    except IntegrityError:
        raise ValidationError(
            "That email is already registered. Sign in as a vendor, or use another email."
        ) from None
    return user


def _new_vendor(business_name: str) -> User:
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    error = email_error(email) or new_password_error(
        password, request.form.get("confirm_password", "")
    )
    if error:
        raise ValidationError(error)
    user = User(name=clean_text(request.form.get("owner_name"), 120) or business_name, email=email)
    user.set_password(password)
    db.session.add(user)
    return user


@vendor_bp.route("/merchant/pending")
@login_required
def pending():
    merchant = g.current_user.merchant
    if merchant is None:
        return redirect(url_for("vendor.register"))
    if merchant.is_approved:
        return redirect(url_for("vendor.dashboard"))
    return render_template("vendor/merchant_pending.html", merchant=merchant)


# Products


@vendor_bp.route("/vendor/dashboard")
@vendor_required
def dashboard():
    expire_stale_orders()
    products = (
        Product.query.filter_by(merchant_id=g.merchant.id, deleted_at=None)
        .order_by(Product.created_at.desc())
        .all()
    )
    month_start = now_local().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    month_kg = (
        db.session.query(db.func.sum(Order.total_weight_kg))
        .filter(
            Order.merchant_id == g.merchant.id,
            Order.status == "completed",
            Order.completed_at >= month_start.astimezone(timezone.utc),
        )
        .scalar()
    )
    return render_template(
        "vendor/dashboard.html",
        merchant=g.merchant,
        live=[p for p in products if p.is_listing_open],
        ended=[p for p in products if not p.is_listing_open],
        active_count=sum(p.is_available for p in products),
        month_kg=round(month_kg or 0, 2),
        waiting=Order.query.filter_by(merchant_id=g.merchant.id, status="reserved").count(),
    )


def _read_product_form() -> dict:
    form = request.form
    fields = {
        "name": clean_text(form.get("name"), 150),
        "category": _category(form.get("category")),
        "description": clean_text(form.get("description"), 1000, multiline=True),
        "original_price": parse_int(form.get("original_price"), "Normal price", 1000, 10_000_000),
        "rescue_price": parse_int(form.get("rescue_price"), "Rescue price", 500, 10_000_000),
        "stock_qty": parse_int(form.get("stock_qty"), "Stock", 0, MAX_STOCK),
        "weight_kg": parse_float(form.get("weight_kg"), "Weight", 0.05, 50),
        "pickup_start": parse_time(form.get("pickup_start"), "Start time"),
        "pickup_end": parse_time(form.get("pickup_end"), "End time"),
    }
    if not fields["name"]:
        raise ValidationError("Enter a product name.")
    if fields["rescue_price"] >= fields["original_price"]:
        raise ValidationError("The rescue price must be lower than the normal price.")
    if fields["pickup_end"] <= fields["pickup_start"]:
        raise ValidationError("The end time must be after the start time.")

    photo = request.files.get("photo")
    if photo and photo.filename:
        try:
            fields["image_data"], fields["image_hash"] = process_upload(photo)
        except ImageError as error:
            raise ValidationError(str(error)) from None
    return fields


def _own_product_or_404(product_id: int) -> Product:
    product = db.get_or_404(Product, product_id)
    if product.merchant_id != g.merchant.id or product.deleted_at is not None:
        abort(404)
    return product


@vendor_bp.route("/vendor/products/new", methods=["GET", "POST"])
@vendor_required
def add_product():
    if request.method == "GET":
        return render_template("vendor/product_form.html", form={})
    try:
        fields = _read_product_form()
        if fields["stock_qty"] < 1:
            raise ValidationError("Stock must be at least 1.")
        if fields["pickup_end"] < now_hhmm():
            raise ValidationError("That pickup end time has already passed today.")
    except ValidationError as error:
        flash(str(error), "error")
        return render_template("vendor/product_form.html", form=request.form), 400

    product = Product(merchant_id=g.merchant.id, **fields)
    db.session.add(product)
    db.session.commit()
    flash(f"Published '{product.name}' for today.", "success")
    return redirect(url_for("vendor.dashboard"))


@vendor_bp.route("/vendor/products/<int:product_id>/edit", methods=["GET", "POST"])
@vendor_required
def edit_product(product_id: int):
    product = _own_product_or_404(product_id)
    if request.method == "GET":
        columns = Product.__table__.columns.keys()
        form = {name: getattr(product, name) for name in columns if name != "image_data"}
        return render_template("vendor/product_form.html", product=product, form=form)
    try:
        fields = _read_product_form()
        # Buyers may have reserved some while the form was open, so apply the difference the
        # vendor typed instead of overwriting the stock.
        stock = fields.pop("stock_qty")
        before = parse_int(
            request.form.get("stock_before", product.stock_qty), "Stock", 0, MAX_STOCK
        )
    except ValidationError as error:
        flash(str(error), "error")
        return render_template("vendor/product_form.html", product=product, form=request.form), 400

    for name, value in fields.items():
        setattr(product, name, value)
    adjust_stock(product.id, stock - before)
    db.session.commit()
    flash(f"Saved '{product.name}'.", "success")
    return redirect(url_for("vendor.dashboard"))


@vendor_bp.route("/vendor/products/<int:product_id>/relist", methods=["POST"])
@vendor_required
def relist_product(product_id: int):
    product = _own_product_or_404(product_id)
    problem = None
    if product.pickup_end < now_hhmm():
        problem = "Today's pickup window has already ended. Change the pickup time first."
    elif product.stock_qty < 1:
        problem = "Set the stock for today before relisting."
    if problem:
        flash(problem, "error")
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
    if OrderItem.query.filter_by(product_id=product.id).first():
        # Old orders still point to it, so only hide it.
        product.deleted_at = utcnow()
        product.is_active = False
    else:
        db.session.delete(product)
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
            product.stock_qty = parse_int(data["stock_qty"], "Stock", 0, MAX_STOCK)
        else:
            delta = parse_int(data.get("delta", 0), "Stock change", -MAX_STOCK, MAX_STOCK)
            adjust_stock(product.id, delta)
    except ValidationError as error:
        return jsonify({"ok": False, "error": str(error)}), 400
    db.session.commit()
    return jsonify({"ok": True, "product_id": product.id, "stock_qty": product.stock_qty})


@vendor_bp.route("/vendor/products/<int:product_id>/toggle", methods=["POST"])
@vendor_required
def toggle_product(product_id: int):
    product = _own_product_or_404(product_id)
    product.is_active = not product.is_active
    db.session.commit()
    return jsonify({"ok": True, "product_id": product.id, "is_active": product.is_active})


# Pickups


def _own_order(code: str) -> Order | None:
    return Order.query.filter_by(order_code=code, merchant_id=g.merchant.id).first()


@vendor_bp.route("/vendor/scanner")
@vendor_required
def scanner():
    expire_stale_orders()
    code = request.args.get("code", "").strip().upper()
    waiting = (
        Order.query.filter_by(merchant_id=g.merchant.id, status="reserved")
        .order_by(Order.created_at)
        .limit(20)
        .all()
    )
    return render_template(
        "vendor/qr_scanner.html",
        order=_own_order(code) if code else None,
        search_code=code,
        waiting=waiting,
    )


@vendor_bp.route("/vendor/scanner", methods=["POST"])
@vendor_required
def close_order():
    expire_stale_orders()
    code = request.form.get("order_code", "").strip().upper()[:32]
    action = request.form.get("action")
    order = _own_order(code)
    if order is None:
        flash(f"Order {code} was not found.", "error")
        return redirect(url_for("vendor.scanner"))

    if action == "complete":
        if complete_order(order, g.merchant.id):
            flash(f"Cash received for order {code}.", "success")
        else:
            flash(f"Order {code} is already {order.status}.", "info")
    elif action == "cancel":
        if cancel_order(order, "Cancelled by the store.", merchant_id=g.merchant.id):
            flash(f"Order {code} cancelled. Stock returned.", "success")
        else:
            flash(f"Order {code} cannot be cancelled.", "error")
    else:
        flash("Choose whether to confirm or cancel the order.", "error")
    return redirect(url_for("vendor.scanner", code=code))
