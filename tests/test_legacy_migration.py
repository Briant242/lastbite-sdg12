"""An old database (create_all, prices in thousands) must upgrade without losing data."""
import sqlite3

from flask import Flask
from sqlalchemy import text

import app as app_module
from models import db

LEGACY = """
CREATE TABLE users (id INTEGER PRIMARY KEY, name VARCHAR(120) NOT NULL, email VARCHAR(180) NOT NULL UNIQUE,
  password_hash VARCHAR(255) NOT NULL, role VARCHAR(20) NOT NULL, location VARCHAR(120) NOT NULL, created_at DATETIME NOT NULL);
CREATE TABLE merchants (id INTEGER PRIMARY KEY, owner_id INTEGER REFERENCES users(id), business_name VARCHAR(150) NOT NULL,
  food_category VARCHAR(50) NOT NULL, business_email VARCHAR(180) NOT NULL, address VARCHAR(255) NOT NULL,
  distance_km FLOAT NOT NULL, latitude FLOAT, longitude FLOAT, status VARCHAR(20) NOT NULL, created_at DATETIME NOT NULL);
CREATE TABLE products (id INTEGER PRIMARY KEY, merchant_id INTEGER NOT NULL REFERENCES merchants(id), name VARCHAR(150) NOT NULL,
  category VARCHAR(50) NOT NULL, description TEXT NOT NULL, original_price INTEGER NOT NULL, rescue_price INTEGER NOT NULL,
  stock_qty INTEGER NOT NULL, weight_kg FLOAT NOT NULL, pickup_start VARCHAR(10) NOT NULL, pickup_end VARCHAR(10) NOT NULL,
  image_url VARCHAR(255) NOT NULL, is_active BOOLEAN NOT NULL, created_at DATETIME NOT NULL);
CREATE TABLE orders (id INTEGER PRIMARY KEY, order_code VARCHAR(32) NOT NULL UNIQUE, buyer_id INTEGER NOT NULL REFERENCES users(id),
  merchant_id INTEGER NOT NULL REFERENCES merchants(id), total_price INTEGER NOT NULL, total_saved INTEGER NOT NULL,
  total_weight_kg FLOAT NOT NULL, status VARCHAR(20) NOT NULL, created_at DATETIME NOT NULL, completed_at DATETIME);
CREATE TABLE order_items (id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL REFERENCES orders(id), product_id INTEGER NOT NULL REFERENCES products(id),
  product_name VARCHAR(150) NOT NULL, quantity INTEGER NOT NULL, unit_price INTEGER NOT NULL, unit_original_price INTEGER NOT NULL, unit_weight_kg FLOAT NOT NULL);
INSERT INTO users VALUES (1,'A','a@a.id','x','buyer','Lumajang','2026-01-01');
INSERT INTO merchants VALUES (1,NULL,'T','Bakery','t@t.id','Lumajang',0.4,NULL,NULL,'approved','2026-01-01');
INSERT INTO products VALUES (1,1,'Bread','Bakery','',40,18,3,0.45,'20:00','21:30','images/buyer-explore-home/image_1.png',1,'2026-01-01');
INSERT INTO products VALUES (2,1,'Upload','Bakery','',30,12,3,0.45,'20:00','21:30','images/uploads/foto.jpg',1,'2026-01-01');
INSERT INTO orders VALUES (1,'LB-2048',1,1,33,39,0.85,'reserved','2026-01-01',NULL);
INSERT INTO order_items VALUES (1,1,1,'Bread',1,18,40,0.45);
"""


def test_legacy_db_upgrades_in_place(tmp_path):
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.executescript(LEGACY)
    con.commit()
    con.close()

    from config import TestConfig

    class Cfg(TestConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{path}"

    flask_app = Flask(__name__)
    flask_app.config.from_object(Cfg)
    db.init_app(flask_app)
    app_module.migrate.init_app(flask_app, db, directory=app_module.MIGRATIONS_DIR)
    with flask_app.app_context():
        app_module.init_db(flask_app)
        row = db.session.execute(text("SELECT original_price, rescue_price, image_url FROM products WHERE id=1")).one()
        assert row == (40000, 18000, "images/products/croissant.webp")
        assert db.session.execute(text("SELECT image_url FROM products WHERE id=2")).scalar() == "images/products/croissant.webp"
        assert db.session.execute(text("SELECT total_price, total_saved FROM orders")).one() == (33000, 39000)
        assert db.session.execute(text("SELECT unit_price FROM order_items")).scalar() == 18000
        assert db.session.execute(text("SELECT pickup_deadline FROM orders")).scalar().startswith("2026-01-01 14:30")  # 21:30 Asia/Jakarta in UTC
        cols = {r[1] for r in db.session.execute(text("PRAGMA table_info(merchants)"))}
        assert {"reviewed_by_id", "reviewed_at", "rejection_reason"} <= cols
        db.session.remove()
        db.engine.dispose()
