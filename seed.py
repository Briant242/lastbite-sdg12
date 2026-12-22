"""Demo data and the first admin account."""
from clock import deadline_utc, now_hhmm, today
from models import Merchant, Order, OrderItem, Product, User, db

DEMO_STORE_EMAILS = ("owner@roticen.id", "hello@kopisore.id")


def ensure_admin(email: str, password: str) -> None:
    """Create an admin, or make this account an admin with this password."""
    email = email.strip().lower()
    user = User.query.filter_by(email=email).first()
    if user is None:
        user = User(name="Admin Last Bite", email=email, session_version=0)
        db.session.add(user)
    user.role = "admin"
    user.is_active = True
    user.set_password(password)
    user.session_version += 1  # whoever was signed in with the old password is out
    db.session.commit()


def relist_demo_products() -> None:
    """Keep the demo stores listed during development, so the app never looks empty."""
    stale = (
        Product.query.join(Merchant)
        .filter(
            Merchant.business_email.in_(DEMO_STORE_EMAILS),
            Product.deleted_at.is_(None),
            db.or_(
                Product.listed_on.is_(None),
                Product.listed_on != today(),
                Product.pickup_end < now_hhmm(),
            ),
        )
        .all()
    )
    for product in stale:
        product.listed_on = today()
        product.pickup_end = "23:59"
    db.session.commit()


def seed_database(force: bool = False) -> None:
    if User.query.first() is not None and not force:
        return
    if User.query.filter_by(email="buyer@lastbite.id").first():
        return

    buyer = _user("Nadia Putri", "buyer@lastbite.id", "buyer", "buyer123")
    vendor = _user("Raka Wijaya", "vendor@lastbite.id", "vendor", "vendor123")
    _user("Admin Last Bite", "admin@lastbite.id", "admin", "admin123")

    bakery = Merchant(
        owner=vendor,
        business_name="Roti Cen Bakery",
        food_category="Bakery",
        business_email="owner@roticen.id",
        address="Jl. Panglima Sudirman No. 42, Lumajang",
        distance_km=0.4,
        latitude=-8.1335,
        longitude=113.2248,
        status="approved",
    )
    roastery = Merchant(
        business_name="Kopi Sore Roastery",
        food_category="Drinks",
        business_email="hello@kopisore.id",
        address="Jl. Veteran No. 18, Lumajang",
        distance_km=0.7,
        latitude=-8.1310,
        longitude=113.2280,
        status="approved",
    )
    kitchen = Merchant(
        business_name="Dapur Nusantara",
        food_category="Meals",
        business_email="dapur@nusantara.id",
        address="Jl. Basuki Rahmat No. 9, Lumajang",
        distance_km=1.2,
        latitude=-8.1370,
        longitude=113.2215,
        status="pending",
    )
    market = Merchant(
        business_name="Pasar Segar Lumajang",
        food_category="Produce",
        business_email="info@pasarsegar.id",
        address="Jl. Gajah Mada No. 5, Lumajang",
        distance_km=1.8,
        latitude=-8.1400,
        longitude=113.2190,
        status="rejected",
    )

    croissants = Product(
        merchant=bakery,
        name="Assorted Croissant Box",
        category="Bakery",
        description=(
            "Freshly baked butter, almond, and chocolate croissants rescued before closing time."
        ),
        original_price=40000,
        rescue_price=18000,
        stock_qty=3,
        weight_kg=0.45,
        pickup_start="20:00",
        pickup_end="23:59",
        image_url="images/products/croissant.webp",
    )
    chicken_rice = Product(
        merchant=bakery,
        name="Grilled Chicken Rice",
        category="Meals",
        description="Grilled chicken with rice, sambal and fresh vegetables, cooked today.",
        original_price=32000,
        rescue_price=15000,
        stock_qty=4,
        weight_kg=0.40,
        pickup_start="19:30",
        pickup_end="23:59",
        image_url="images/products/pandan.webp",
    )
    chicken_bowl = Product(
        merchant=bakery,
        name="Sesame Chicken Bowl",
        category="Meals",
        description="Glazed chicken over rice with sesame seeds and spring onion.",
        original_price=38000,
        rescue_price=19000,
        stock_qty=2,
        weight_kg=0.55,
        pickup_start="20:00",
        pickup_end="23:59",
        image_url="images/products/sourdough.webp",
    )
    iced_coffee = Product(
        merchant=roastery,
        name="Iced Milk Coffee",
        category="Drinks",
        description="Iced coffee with fresh milk, made to order.",
        original_price=36000,
        rescue_price=16000,
        stock_qty=5,
        weight_kg=0.50,
        pickup_start="19:00",
        pickup_end="23:59",
        image_url="images/products/coldbrew.webp",
    )
    db.session.add_all([bakery, roastery, kitchen, market])
    db.session.add_all([croissants, chicken_rice, chicken_bowl, iced_coffee])
    db.session.flush()  # the order items below need the product ids

    order = Order(
        order_code="LB-2048",
        buyer=buyer,
        merchant=bakery,
        total_price=33000,
        total_saved=39000,
        total_weight_kg=0.85,
        pickup_deadline=deadline_utc(today(), "23:59"),
    )
    for product in (croissants, chicken_rice):
        order.items.append(
            OrderItem(
                product_id=product.id,
                product_name=product.name,
                unit_price=product.rescue_price,
                unit_original_price=product.original_price,
                unit_weight_kg=product.weight_kg,
            )
        )
    db.session.add(order)
    db.session.commit()


def _user(name: str, email: str, role: str, password: str) -> User:
    user = User(name=name, email=email, role=role)
    user.set_password(password)
    db.session.add(user)
    return user
