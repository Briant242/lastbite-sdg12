import os
import re
from datetime import datetime, timezone
from flask import Blueprint, current_app, flash, g, jsonify, redirect, render_template, request, url_for
from werkzeug.utils import secure_filename
from models import Merchant, Order, Product, db
from routes import login_required, role_required

vendor_bp = Blueprint("vendor", __name__)


def _parse_price_k(raw: str, default: int = 0) -> int:
    match = re.search(r"\d+", str(raw or ""))
    return int(match.group(0)) if match else default


def _parse_float(raw: str, default: float = 0.45) -> float:
    match = re.search(r"\d+(?:\.\d+)?", str(raw or ""))
    return float(match.group(0)) if match else default


@vendor_bp.route("/merchant/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        business_name = request.form.get("business_name", "").strip()
        food_category = request.form.get("food_category", "Bakery").strip().title() or "Bakery"
        business_email = request.form.get("business_email", "").strip().lower()
        address = request.form.get("address", "Lumajang").strip() or "Lumajang"

        if not business_name or not business_email:
            flash("Business name and email are required.", "error")
            return render_template("vendor/merchant_register.html"), 400

        merchant = Merchant(
            owner_id=g.current_user.id if g.current_user else None,
            business_name=business_name,
            food_category=food_category,
            business_email=business_email,
            address=address,
            status="pending",
        )
        if g.current_user and g.current_user.role == "buyer":
            g.current_user.role = "vendor"

        db.session.add(merchant)
        db.session.commit()
        flash("Application submitted! Your store is now pending verification.", "success")
        return redirect(url_for("vendor.pending", merchant_id=merchant.id))

    return render_template("vendor/merchant_register.html")


@vendor_bp.route("/merchant/pending")
def pending():
    merchant = None
    merchant_id = request.args.get("merchant_id", type=int)
    if merchant_id:
        merchant = Merchant.query.get(merchant_id)
    elif g.current_user and g.current_user.merchant:
        merchant = g.current_user.merchant
    return render_template("vendor/merchant_pending.html", merchant=merchant)


@vendor_bp.route("/vendor/dashboard")
@role_required("vendor", "admin")
def dashboard():
    merchant = g.current_user.merchant or Merchant.query.filter_by(status="approved").first()
    if not merchant:
        flash("Register your store first to access the vendor dashboard.", "info")
        return redirect(url_for("vendor.register"))
    if merchant.status != "approved" and g.current_user.role != "admin":
        return redirect(url_for("vendor.pending"))

    products = Product.query.filter_by(merchant_id=merchant.id).order_by(Product.created_at.desc()).all()
    active_count = sum(1 for p in products if p.is_active and p.stock_qty > 0)
    return render_template(
        "vendor/dashboard.html",
        merchant=merchant,
        products=products,
        active_count=active_count,
    )


@vendor_bp.route("/vendor/products/new", methods=["GET", "POST"])
@role_required("vendor", "admin")
def add_product():
    merchant = g.current_user.merchant or Merchant.query.filter_by(status="approved").first()
    if not merchant:
        flash("No approved store found for your account.", "error")
        return redirect(url_for("vendor.register"))

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        category = request.form.get("category", "Bakery").strip().title() or "Bakery"
        original_price = _parse_price_k(request.form.get("original_price"), 40)
        rescue_price = _parse_price_k(request.form.get("rescue_price"), 18)
        stock_qty = max(0, _parse_price_k(request.form.get("stock_qty"), 1))
        weight_kg = _parse_float(request.form.get("weight_kg"), 0.45)
        pickup_start = request.form.get("pickup_start", "20:00").strip() or "20:00"
        pickup_end = request.form.get("pickup_end", "21:30").strip() or "21:30"

        image_url = "images/buyer-explore-home/image_1.png"
        photo = request.files.get("photo")
        if photo and photo.filename:
            filename = secure_filename(photo.filename)
            upload_dir = current_app.config["UPLOAD_FOLDER"]
            os.makedirs(upload_dir, exist_ok=True)
            photo.save(os.path.join(upload_dir, filename))
            image_url = f"images/uploads/{filename}"

        if not name:
            flash("Product name is required.", "error")
            return render_template("vendor/add_product.html", merchant=merchant), 400

        product = Product(
            merchant_id=merchant.id,
            name=name,
            category=category,
            original_price=original_price,
            rescue_price=rescue_price,
            stock_qty=stock_qty,
            weight_kg=weight_kg,
            pickup_start=pickup_start,
            pickup_end=pickup_end,
            image_url=image_url,
            is_active=True,
        )
        db.session.add(product)
        db.session.commit()
        flash(f"Published '{product.name}' successfully.", "success")
        return redirect(url_for("vendor.dashboard"))

    return render_template("vendor/add_product.html", merchant=merchant)


@vendor_bp.route("/vendor/products/<int:product_id>/stock", methods=["POST"])
@role_required("vendor", "admin")
def update_stock(product_id: int):
    product = Product.query.get_or_404(product_id)
    data = request.get_json(silent=True) or request.form
    if "stock_qty" in data:
        product.stock_qty = max(0, int(data["stock_qty"]))
    else:
        delta = int(data.get("delta", 0))
        product.stock_qty = max(0, product.stock_qty + delta)
    db.session.commit()
    return jsonify({"ok": True, "product_id": product.id, "stock_qty": product.stock_qty})


@vendor_bp.route("/vendor/products/<int:product_id>/toggle", methods=["POST"])
@role_required("vendor", "admin")
def toggle_product(product_id: int):
    product = Product.query.get_or_404(product_id)
    product.is_active = not product.is_active
    db.session.commit()
    return jsonify({"ok": True, "product_id": product.id, "is_active": product.is_active})


@vendor_bp.route("/vendor/scanner", methods=["GET", "POST"])
@role_required("vendor", "admin")
def scanner():
    code = request.args.get("code", "").strip()
    order = None
    if code:
        order = Order.query.filter_by(order_code=code).first()
    if order is None:
        order = Order.query.filter_by(status="reserved").order_by(Order.created_at.desc()).first()
    if order is None:
        order = Order.query.order_by(Order.created_at.desc()).first()

    if request.method == "POST":
        order_code = request.form.get("order_code", "").strip()
        target = Order.query.filter_by(order_code=order_code).first()
        if not target:
            flash(f"Order {order_code} not found.", "error")
        elif target.status == "completed":
            flash(f"Order {order_code} is already completed.", "info")
        else:
            target.status = "completed"
            target.completed_at = datetime.now(timezone.utc)
            db.session.commit()
            flash(f"Cash received confirmed for Order #{target.order_code}!", "success")
            order = target

    return render_template("vendor/qr_scanner.html", order=order, search_code=code)
