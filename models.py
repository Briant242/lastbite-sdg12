import secrets

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import true as sa_true
from werkzeug.security import check_password_hash, generate_password_hash

from clock import now_hhmm, today, utcnow

db = SQLAlchemy()

MERCHANT_STATUSES = ("pending", "approved", "rejected")
ORDER_STATUSES = ("reserved", "completed", "cancelled", "expired")

# alphabet without easily confused characters (0/O, 1/I)
_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def new_order_code() -> str:
    """Kode order acak kriptografis, mis. LB-7K3QX9 (~1 miliar kemungkinan)."""
    return "LB-" + "".join(secrets.choice(_CODE_ALPHABET) for _ in range(6))


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(180), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="buyer")  # buyer | vendor | admin
    location = db.Column(db.String(120), nullable=False, default="Lumajang")
    is_active = db.Column(db.Boolean, nullable=False, default=True, server_default=sa_true())  # False = deactivated by the owner
    session_version = db.Column(db.Integer, nullable=False, default=0, server_default="0")  # bump = sign out everywhere
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    merchant = db.relationship(
        "Merchant", back_populates="owner", uselist=False, foreign_keys="Merchant.owner_id"
    )
    orders = db.relationship("Order", back_populates="buyer", lazy="dynamic")

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    def __repr__(self) -> str:
        return f"<User {self.email} ({self.role})>"


class Merchant(db.Model):
    __tablename__ = "merchants"

    id = db.Column(db.Integer, primary_key=True)
    owner_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    business_name = db.Column(db.String(150), nullable=False)
    food_category = db.Column(db.String(50), nullable=False, default="Bakery")
    business_email = db.Column(db.String(180), nullable=False)
    address = db.Column(db.String(255), nullable=False, default="Lumajang")
    distance_km = db.Column(db.Float, nullable=True)  # None = unknown, never guessed
    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)
    status = db.Column(db.String(20), nullable=False, default="pending", index=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    # Jejak audit verifikasi
    reviewed_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    reviewed_at = db.Column(db.DateTime, nullable=True)
    rejection_reason = db.Column(db.String(255), nullable=True)
    deleted_at = db.Column(db.DateTime, nullable=True)  # account deleted: can never be approved again

    owner = db.relationship("User", back_populates="merchant", foreign_keys=[owner_id])
    reviewed_by = db.relationship("User", foreign_keys=[reviewed_by_id])
    products = db.relationship("Product", back_populates="merchant", cascade="all, delete-orphan")
    orders = db.relationship("Order", back_populates="merchant")

    @property
    def is_approved(self) -> bool:
        return self.status == "approved"

    def __repr__(self) -> str:
        return f"<Merchant {self.business_name} ({self.status})>"


class Product(db.Model):
    __tablename__ = "products"

    id = db.Column(db.Integer, primary_key=True)
    merchant_id = db.Column(db.Integer, db.ForeignKey("merchants.id"), nullable=False, index=True)
    name = db.Column(db.String(150), nullable=False)
    category = db.Column(db.String(50), nullable=False, default="Bakery")
    description = db.Column(db.Text, nullable=False, default="")
    original_price = db.Column(db.Integer, nullable=False)  # Rupiah penuh, mis. 40000
    rescue_price = db.Column(db.Integer, nullable=False)    # Rupiah penuh, mis. 18000
    stock_qty = db.Column(db.Integer, nullable=False, default=1)
    weight_kg = db.Column(db.Float, nullable=False, default=0.45)
    pickup_start = db.Column(db.String(10), nullable=False, default="20:00")
    pickup_end = db.Column(db.String(10), nullable=False, default="21:30")
    image_url = db.Column(db.String(255), nullable=False, default="")  # path static (seed/fallback)
    image_data = db.Column(db.LargeBinary, nullable=True)               # uploaded photo (WebP, already downscaled)
    image_hash = db.Column(db.String(32), nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    listed_on = db.Column(db.Date, nullable=True, default=today)  # a listing is valid for one local day
    deleted_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    merchant = db.relationship("Merchant", back_populates="products")

    @property
    def discount_percent(self) -> int:
        if self.original_price <= 0:
            return 0
        return max(0, round((1 - self.rescue_price / self.original_price) * 100))

    @property
    def is_listing_open(self) -> bool:
        """Listed today and the pickup window has not ended yet."""
        return self.listed_on == today() and now_hhmm() <= self.pickup_end

    @property
    def is_available(self) -> bool:
        """Can be reserved: live listing, stock left, approved store, active owner."""
        owner = self.merchant.owner if self.merchant else None
        return bool(self.deleted_at is None and self.is_active and self.stock_qty > 0 and self.is_listing_open
                    and self.merchant and self.merchant.is_approved and (owner is None or owner.is_active))

    def __repr__(self) -> str:
        return f"<Product {self.name} ({self.rescue_price})>"


class Order(db.Model):
    __tablename__ = "orders"

    id = db.Column(db.Integer, primary_key=True)
    order_code = db.Column(db.String(32), unique=True, nullable=False, index=True)
    buyer_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    merchant_id = db.Column(db.Integer, db.ForeignKey("merchants.id"), nullable=False, index=True)
    total_price = db.Column(db.Integer, nullable=False)      # Rupiah penuh
    total_saved = db.Column(db.Integer, nullable=False)      # Rupiah penuh
    total_weight_kg = db.Column(db.Float, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="reserved", index=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    completed_at = db.Column(db.DateTime, nullable=True)
    cancelled_at = db.Column(db.DateTime, nullable=True)
    cancel_reason = db.Column(db.String(160), nullable=True)
    pickup_deadline = db.Column(db.DateTime, nullable=True)
    checkout_token = db.Column(db.String(64), unique=True, nullable=True)  # one token = one order

    buyer = db.relationship("User", back_populates="orders")
    merchant = db.relationship("Merchant", back_populates="orders")
    items = db.relationship("OrderItem", back_populates="order", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<Order {self.order_code} ({self.status})>"


class OrderItem(db.Model):
    __tablename__ = "order_items"

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.id"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), nullable=False)
    product_name = db.Column(db.String(150), nullable=False)
    quantity = db.Column(db.Integer, nullable=False, default=1)
    unit_price = db.Column(db.Integer, nullable=False)
    unit_original_price = db.Column(db.Integer, nullable=False)
    unit_weight_kg = db.Column(db.Float, nullable=False)

    order = db.relationship("Order", back_populates="items")
    product = db.relationship("Product")

    @property
    def subtotal(self) -> int:
        return self.unit_price * self.quantity

    @property
    def subtotal_weight_kg(self) -> float:
        return round(self.unit_weight_kg * self.quantity, 2)


class PasswordReset(db.Model):
    """One-time reset link issued by an admin. Only the SHA-256 of the token is stored."""
    __tablename__ = "password_resets"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    token_hash = db.Column(db.String(64), unique=True, nullable=False)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)
    used_at = db.Column(db.DateTime, nullable=True)

    user = db.relationship("User", foreign_keys=[user_id])
