import secrets
from datetime import timezone

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import true
from sqlalchemy.types import DateTime, TypeDecorator
from werkzeug.security import check_password_hash, generate_password_hash

from clock import as_utc, now_hhmm, today, utcnow

db = SQLAlchemy()

CATEGORIES = ("Bakery", "Meals", "Drinks", "Produce")

# No 0/O or 1/I, because people read these codes out loud at the counter.
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def new_order_code() -> str:
    return "LB-" + "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))


class UtcDateTime(TypeDecorator):
    """Stores UTC without an offset.

    A plain DateTime column lets PostgreSQL convert the value to the server's own timezone, which
    moved pickup deadlines by hours on servers that do not run in UTC.
    """

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return None if value is None else as_utc(value).replace(tzinfo=None)

    def process_result_value(self, value, dialect):
        return None if value is None else value.replace(tzinfo=timezone.utc)


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(180), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="buyer")  # buyer, vendor or admin
    location = db.Column(db.String(120), nullable=False, default="Lumajang")
    is_active = db.Column(db.Boolean, nullable=False, default=True, server_default=true())
    # Sessions remember this number. Raising it signs the user out everywhere.
    session_version = db.Column(db.Integer, nullable=False, default=0, server_default="0")
    created_at = db.Column(UtcDateTime, default=utcnow, nullable=False)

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
    owner_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    business_name = db.Column(db.String(150), nullable=False)
    food_category = db.Column(db.String(50), nullable=False, default="Bakery")
    business_email = db.Column(db.String(180), nullable=False)
    address = db.Column(db.String(255), nullable=False, default="Lumajang")
    distance_km = db.Column(db.Float)  # empty when unknown
    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)
    status = db.Column(db.String(20), nullable=False, default="pending", index=True)
    created_at = db.Column(UtcDateTime, default=utcnow, nullable=False)

    reviewed_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    reviewed_at = db.Column(UtcDateTime)
    rejection_reason = db.Column(db.String(255))
    deleted_at = db.Column(UtcDateTime)  # the owner deleted their account

    owner = db.relationship("User", back_populates="merchant", foreign_keys=[owner_id])
    reviewed_by = db.relationship("User", foreign_keys=[reviewed_by_id])
    products = db.relationship("Product", back_populates="merchant", cascade="all, delete-orphan")
    orders = db.relationship("Order", back_populates="merchant")

    @property
    def is_approved(self) -> bool:
        return self.status == "approved"

    @property
    def is_open(self) -> bool:
        """Approved, and the owner has not deactivated their account."""
        return self.is_approved and (self.owner is None or self.owner.is_active)

    def __repr__(self) -> str:
        return f"<Merchant {self.business_name} ({self.status})>"


class Product(db.Model):
    __tablename__ = "products"

    id = db.Column(db.Integer, primary_key=True)
    merchant_id = db.Column(db.Integer, db.ForeignKey("merchants.id"), nullable=False, index=True)
    name = db.Column(db.String(150), nullable=False)
    category = db.Column(db.String(50), nullable=False, default="Bakery")
    description = db.Column(db.Text, nullable=False, default="")
    original_price = db.Column(db.Integer, nullable=False)  # whole rupiah
    rescue_price = db.Column(db.Integer, nullable=False)
    stock_qty = db.Column(db.Integer, nullable=False, default=1)
    weight_kg = db.Column(db.Float, nullable=False, default=0.45)
    pickup_start = db.Column(db.String(10), nullable=False, default="20:00")
    pickup_end = db.Column(db.String(10), nullable=False, default="21:30")
    image_url = db.Column(db.String(255), nullable=False, default="")  # demo photos in /static
    # Uploaded photo. Deferred, so listing products does not read every photo from the database.
    image_data = db.deferred(db.Column(db.LargeBinary))
    image_hash = db.Column(db.String(32))
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    listed_on = db.Column(db.Date, default=today)
    deleted_at = db.Column(UtcDateTime)
    created_at = db.Column(UtcDateTime, default=utcnow, nullable=False)

    merchant = db.relationship("Merchant", back_populates="products")

    @property
    def discount_percent(self) -> int:
        if self.original_price <= 0:
            return 0
        return max(0, round((1 - self.rescue_price / self.original_price) * 100))

    @property
    def is_listing_open(self) -> bool:
        """A listing lasts one day, until its pickup window ends."""
        return self.listed_on == today() and now_hhmm() <= self.pickup_end

    @property
    def is_available(self) -> bool:
        return (
            self.deleted_at is None
            and self.is_active
            and self.stock_qty > 0
            and self.is_listing_open
            and self.merchant.is_open
        )

    def __repr__(self) -> str:
        return f"<Product {self.name} ({self.rescue_price})>"


class Order(db.Model):
    __tablename__ = "orders"

    id = db.Column(db.Integer, primary_key=True)
    order_code = db.Column(db.String(32), unique=True, nullable=False, index=True)
    buyer_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    merchant_id = db.Column(db.Integer, db.ForeignKey("merchants.id"), nullable=False, index=True)
    total_price = db.Column(db.Integer, nullable=False)
    total_saved = db.Column(db.Integer, nullable=False)
    total_weight_kg = db.Column(db.Float, nullable=False)
    # reserved, then one of completed, cancelled or expired
    status = db.Column(db.String(20), nullable=False, default="reserved", index=True)
    created_at = db.Column(UtcDateTime, default=utcnow, nullable=False)
    completed_at = db.Column(UtcDateTime)
    cancelled_at = db.Column(UtcDateTime)
    cancel_reason = db.Column(db.String(160))
    pickup_deadline = db.Column(UtcDateTime)
    checkout_token = db.Column(db.String(64), unique=True)  # makes a double click harmless

    buyer = db.relationship("User", back_populates="orders")
    merchant = db.relationship("Merchant", back_populates="orders")
    items = db.relationship("OrderItem", back_populates="order", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<Order {self.order_code} ({self.status})>"


class OrderItem(db.Model):
    """Name, price and weight are copied, so later edits do not change old orders."""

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


class PasswordReset(db.Model):
    """A one-time link created by an admin. Only a hash of the token is stored."""

    __tablename__ = "password_resets"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    token_hash = db.Column(db.String(64), unique=True, nullable=False)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(UtcDateTime, default=utcnow, nullable=False)
    expires_at = db.Column(UtcDateTime, nullable=False)
    used_at = db.Column(UtcDateTime)

    user = db.relationship("User", foreign_keys=[user_id])
