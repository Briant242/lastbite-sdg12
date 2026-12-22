from datetime import datetime, timezone
from clock import deadline_utc, today
from models import Merchant, Order, OrderItem, Product, User, db

DEMO_STORE_EMAILS = ("owner@roticen.id", "hello@kopisore.id")


def ensure_admin(email: str, password: str) -> None:
    email = email.strip().lower()
    user = User.query.filter_by(email=email).first()
    if user is None:
        user = User(name="Admin Last Bite", email=email, role="admin", location="Lumajang")
        db.session.add(user)
    user.role = "admin"
    user.set_password(password)
    db.session.commit()


def seed_database(force: bool = False) -> None:
    if User.query.first() is not None and not force:
        return
    if User.query.filter_by(email="buyer@lastbite.id").first():
        return  # demo data already present

    buyer = User(name="Nadia Putri", email="buyer@lastbite.id", role="buyer", location="Lumajang")
    buyer.set_password("buyer123")

    vendor_user = User(name="Raka Wijaya", email="vendor@lastbite.id", role="vendor", location="Lumajang")
    vendor_user.set_password("vendor123")

    admin = User(name="Admin Last Bite", email="admin@lastbite.id", role="admin", location="Lumajang")
    admin.set_password("admin123")

    db.session.add_all([buyer, vendor_user, admin])
    db.session.flush()

    m_bakery = Merchant(
        owner_id=vendor_user.id,
        business_name="Roti Cen Bakery",
        food_category="Bakery",
        business_email="owner@roticen.id",
        address="Jl. Panglima Sudirman No. 42, Lumajang",
        distance_km=0.4,
        latitude=-8.1335,
        longitude=113.2248,
        status="approved",
    )
    m_drinks = Merchant(
        business_name="Kopi Sore Roastery",
        food_category="Drinks",
        business_email="hello@kopisore.id",
        address="Jl. Veteran No. 18, Lumajang",
        distance_km=0.7,
        latitude=-8.1310,
        longitude=113.2280,
        status="approved",
    )
    m_pending = Merchant(
        business_name="Dapur Nusantara",
        food_category="Meals",
        business_email="dapur@nusantara.id",
        address="Jl. Basuki Rahmat No. 9, Lumajang",
        distance_km=1.2,
        latitude=-8.1370,
        longitude=113.2215,
        status="pending",
    )
    m_rejected = Merchant(
        business_name="Pasar Segar Lumajang",
        food_category="Produce",
        business_email="info@pasarsegar.id",
        address="Jl. Gajah Mada No. 5, Lumajang",
        distance_km=1.8,
        latitude=-8.1400,
        longitude=113.2190,
        status="rejected",
    )

    db.session.add_all([m_bakery, m_drinks, m_pending, m_rejected])
    db.session.flush()

    p1 = Product(
        merchant_id=m_bakery.id,
        name="Assorted Croissant Box",
        category="Bakery",
        description="Freshly baked butter, almond, and chocolate croissants rescued before closing time.",
        original_price=40000,
        rescue_price=18000,
        stock_qty=3,
        weight_kg=0.45,
        pickup_start="20:00",
        pickup_end="23:59",
        image_url="images/products/croissant.webp",
        is_active=True,
    )
    p2 = Product(
        merchant_id=m_bakery.id,
        name="Pandan Sponge Box",
        category="Bakery",
        description="Soft aromatic pandan sponge cake slices baked earlier today.",
        original_price=32000,
        rescue_price=15000,
        stock_qty=4,
        weight_kg=0.40,
        pickup_start="19:30",
        pickup_end="23:59",
        image_url="images/products/pandan.webp",
        is_active=True,
    )
    p3 = Product(
        merchant_id=m_bakery.id,
        name="Sourdough Country Loaf",
        category="Bakery",
        description="Crusty naturally leavened sourdough loaf, great for toast or sandwiches.",
        original_price=38000,
        rescue_price=19000,
        stock_qty=2,
        weight_kg=0.55,
        pickup_start="20:00",
        pickup_end="23:59",
        image_url="images/products/sourdough.webp",
        is_active=True,
    )
    p4 = Product(
        merchant_id=m_drinks.id,
        name="Cold Brew Rescue Pack",
        category="Drinks",
        description="Two bottled small-batch cold brew coffees sealed fresh for tonight.",
        original_price=36000,
        rescue_price=16000,
        stock_qty=5,
        weight_kg=0.50,
        pickup_start="19:00",
        pickup_end="23:59",
        image_url="images/products/coldbrew.webp",
        is_active=True,
    )

    db.session.add_all([p1, p2, p3, p4])
    db.session.flush()

    sample_order = Order(
        order_code="LB-2048",
        buyer_id=buyer.id,
        merchant_id=m_bakery.id,
        total_price=33000,
        total_saved=39000,
        total_weight_kg=0.85,
        status="reserved",
        created_at=datetime.now(timezone.utc),
        pickup_deadline=deadline_utc(today(), "23:59"),
    )
    db.session.add(sample_order)
    db.session.flush()

    db.session.add_all([
        OrderItem(
            order_id=sample_order.id,
            product_id=p1.id,
            product_name=p1.name,
            quantity=1,
            unit_price=p1.rescue_price,
            unit_original_price=p1.original_price,
            unit_weight_kg=p1.weight_kg,
        ),
        OrderItem(
            order_id=sample_order.id,
            product_id=p2.id,
            product_name=p2.name,
            quantity=1,
            unit_price=p2.rescue_price,
            unit_original_price=p2.original_price,
            unit_weight_kg=p2.weight_kg,
        ),
    ])

    db.session.commit()


if __name__ == "__main__":
    from app import create_app

    app = create_app()
    with app.app_context():
        seed_database()
        print("Database initialized and seeded successfully.")
