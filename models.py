from datetime import datetime, timezone
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import check_password_hash, generate_password_hash

db = SQLAlchemy()


def utcnow():
    return datetime.now(timezone.utc)


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(180), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="buyer")  # buyer | vendor | admin
    location = db.Column(db.String(120), nullable=False, default="Lumajang")
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    merchant = db.relationship("Merchant", back_populates="owner", uselist=False)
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
    distance_km = db.Column(db.Float, nullable=False, default=0.8)
    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)
    status = db.Column(db.String(20), nullable=False, default="pending")  # pending | approved | rejected
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    owner = db.relationship("User", back_populates="merchant")
    products = db.relationship("Product", back_populates="merchant", cascade="all, delete-orphan")
    orders = db.relationship("Order", back_populates="merchant")

    def __repr__(self) -> str:
        return f"<Merchant {self.business_name} ({self.status})>"


class Product(db.Model):
    __tablename__ = "products"

    id = db.Column(db.Integer, primary_key=True)
    merchant_id = db.Column(db.Integer, db.ForeignKey("merchants.id"), nullable=False)
    name = db.Column(db.String(150), nullable=False)
    category = db.Column(db.String(50), nullable=False, default="Bakery")
    description = db.Column(db.Text, nullable=False, default="")
    original_price = db.Column(db.Integer, nullable=False)  # in thousands IDR, e.g. 40 => 40k
    rescue_price = db.Column(db.Integer, nullable=False)    # in thousands IDR, e.g. 18 => 18k
    stock_qty = db.Column(db.Integer, nullable=False, default=1)
    weight_kg = db.Column(db.Float, nullable=False, default=0.45)
    pickup_start = db.Column(db.String(10), nullable=False, default="20:00")
    pickup_end = db.Column(db.String(10), nullable=False, default="21:30")
    image_url = db.Column(db.String(255), nullable=False, default="")
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    merchant = db.relationship("Merchant", back_populates="products")

    @property
    def discount_percent(self) -> int:
        if self.original_price <= 0:
            return 0
        return max(0, round((1 - self.rescue_price / self.original_price) * 100))

    @property
    def is_available(self) -> bool:
        return self.is_active and self.stock_qty > 0

    def __repr__(self) -> str:
        return f"<Product {self.name} ({self.rescue_price}k)>"


class Order(db.Model):
    __tablename__ = "orders"

    id = db.Column(db.Integer, primary_key=True)
    order_code = db.Column(db.String(32), unique=True, nullable=False, index=True)
    buyer_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    merchant_id = db.Column(db.Integer, db.ForeignKey("merchants.id"), nullable=False)
    total_price = db.Column(db.Integer, nullable=False)      # in thousands IDR
    total_saved = db.Column(db.Integer, nullable=False)      # in thousands IDR
    total_weight_kg = db.Column(db.Float, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="reserved")  # reserved | completed | cancelled
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    completed_at = db.Column(db.DateTime, nullable=True)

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
