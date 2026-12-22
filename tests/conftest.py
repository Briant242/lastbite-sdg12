import os
import re
import sys

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite://")  # importing app.py must not touch the real database
os.environ["APP_ENV"] = "development"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app  # noqa: E402
from config import TestConfig  # noqa: E402
from models import Merchant, Product, User, db  # noqa: E402


@pytest.fixture()
def app():
    app = create_app(TestConfig)
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


class Client:
    """Test client that handles the CSRF token like a real browser."""

    def __init__(self, app):
        self.c = app.test_client()

    def token(self):
        from flask import g
        g.pop("csrf_token", None)  # the fixture holds the app context and Flask-WTF caches the token on g
        html = self.c.get("/").get_data(as_text=True)
        m = re.search(r'name="csrf-token" content="([^"]+)"', html)
        return m.group(1)

    def post(self, url, data=None, csrf=True, **kw):
        data = dict(data or {})
        if csrf:
            data["csrf_token"] = self.token()
        r = self.c.post(url, data=data, **kw)
        return r

    def post_json(self, url, payload=None, csrf=True):
        headers = {"X-CSRFToken": self.token()} if csrf else {}
        return self.c.post(url, json=payload or {}, headers=headers)

    def get(self, url, **kw):
        return self.c.get(url, **kw)

    def login(self, email, password="password1"):
        r = self.post("/auth/sign-in", {"email": email, "password": password})
        assert r.status_code == 302, r.get_data(as_text=True)[:300]
        return self


def make_user(email, role="buyer", password="password1"):
    u = User(name=email.split("@")[0], email=email, role=role)
    u.set_password(password)
    db.session.add(u)
    db.session.flush()
    return u


def make_merchant(owner=None, status="approved", name="Store"):
    m = Merchant(owner_id=owner.id if owner else None, business_name=name, business_email="m@x.id",
                 status=status, food_category="Bakery")
    db.session.add(m)
    db.session.flush()
    return m


def make_product(merchant, name="Roti", stock=5, original=40000, rescue=18000, **kw):
    kw.setdefault("pickup_start", "00:00")
    kw.setdefault("pickup_end", "23:59")
    p = Product(merchant_id=merchant.id, name=name, original_price=original, rescue_price=rescue,
                stock_qty=stock, image_url="images/products/croissant.webp", **kw)
    db.session.add(p)
    db.session.flush()
    return p


@pytest.fixture()
def world(app):
    """Approved stores A and B, pending store C, an admin and two buyers."""
    w = type("W", (), {})()
    w.admin = make_user("admin@t.id", "admin")
    w.va = make_user("va@t.id", "vendor")
    w.vb = make_user("vb@t.id", "vendor")
    w.vc = make_user("vc@t.id", "vendor")
    w.b1 = make_user("b1@t.id")
    w.b2 = make_user("b2@t.id")
    w.ma = make_merchant(w.va, "approved", "Store A")
    w.mb = make_merchant(w.vb, "approved", "Store B")
    w.mc = make_merchant(w.vc, "pending", "Store C")
    w.pa = make_product(w.ma, "Bread A", stock=3)
    w.pb = make_product(w.mb, "Coffee B", stock=5)
    w.pc = make_product(w.mc, "Cake C", stock=5)
    db.session.commit()
    for name in ("admin", "va", "vb", "vc", "b1", "b2"):
        setattr(w, name + "_id", getattr(w, name).id)
    for name in ("ma", "mb", "mc", "pa", "pb", "pc"):
        setattr(w, name + "_id", getattr(w, name).id)
    return w


@pytest.fixture()
def client(app):
    return lambda: Client(app)
