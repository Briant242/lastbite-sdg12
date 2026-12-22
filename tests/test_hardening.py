"""Final audit: every test here failed on the code before its fix."""
import io
import logging
import random
import re
import threading

import pytest
from conftest import Client, make_merchant, make_product, make_user
from PIL import Image

from app import create_app
from config import TestConfig
from models import Merchant, Order, Product, User, db


@pytest.fixture()
def file_app(tmp_path):
    """An app on a real database file, so threads get separate connections."""
    class FileConfig(TestConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'race.db'}"

    app = create_app(FileConfig)
    with app.app_context():
        db.create_all()
    yield app
    with app.app_context():
        db.session.remove()
        db.engine.dispose()


def run_together(jobs):
    """Start every job at the same moment and return what each one returned (or raised)."""
    barrier, results = threading.Barrier(len(jobs)), []

    def run(job):
        barrier.wait()
        try:
            results.append(job())
        except Exception as exc:
            results.append(exc)

    threads = [threading.Thread(target=run, args=(job,)) for job in jobs]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return results


def reload(model, pk):
    db.session.expire_all()
    return db.session.get(model, pk)


def edit_form(product, **changes):
    form = {"name": product.name, "category": "Bakery", "description": "", "original_price": 40000,
            "rescue_price": 18000, "stock_qty": product.stock_qty, "stock_before": product.stock_qty,
            "weight_kg": 0.45, "pickup_start": "00:00", "pickup_end": "23:59"}
    return {**form, **changes}


# ------------------------------------------------------------------- the bag
def test_bag_follows_the_stock_so_checkout_still_works(world, client):
    c = client().login("b1@t.id")
    c.post(f"/cart/add/{world.pa_id}", {"quantity": 3})
    db.session.get(Product, world.pa_id).stock_qty = 2  # someone else took one
    db.session.commit()
    page = c.get("/reservation").get_data(as_text=True)
    assert "Only 2" in page  # the buyer is told about it
    c.post("/orders/create")
    order = Order.query.one()
    assert order.items[0].quantity == 2


def test_buyer_must_see_a_new_price_before_reserving(world, client):
    c = client().login("b1@t.id")
    c.post(f"/cart/add/{world.pa_id}", {"quantity": 1})
    shown = re.search(r'name="expected_total" value="(\d+)"', c.get("/reservation").get_data(as_text=True))
    assert shown and shown.group(1) == "18000"
    db.session.get(Product, world.pa_id).rescue_price = 39000
    db.session.commit()
    c.post("/orders/create", {"expected_total": 18000})
    assert Order.query.count() == 0
    c.post("/orders/create", {"expected_total": 39000})
    assert Order.query.one().total_price == 39000


@pytest.mark.parametrize("body", ['{"quantity": 1e999}', '{"quantity": -Infinity}'])
def test_infinite_quantity_does_not_crash(world, client, body):
    c = client()
    r = c.c.post(f"/cart/update/{world.pa_id}", data=body, content_type="application/json",
                 headers={"X-CSRFToken": c.token()})
    assert r.status_code < 500


def test_order_total_must_fit_the_database(world, client):
    """32-bit integer columns: PostgreSQL would answer with an error page."""
    ids = [make_product(world.ma, f"Gold {i}", stock=20, original=10_000_000, rescue=9_999_999).id for i in range(12)]
    db.session.commit()
    c = client().login("b1@t.id")
    for pid in ids:
        c.post(f"/cart/add/{pid}", {"quantity": 20})
    c.post("/orders/create")
    assert Order.query.count() == 0


def test_expired_session_on_reserve_returns_to_the_bag(world, client):
    c = client()
    r = c.post("/orders/create", headers={"Referer": "http://localhost/reservation"})
    assert "next=/reservation" in r.headers["Location"].replace("%2F", "/")


# --------------------------------------------------------------------- stock
def test_editing_a_product_does_not_bring_sold_stock_back(world, client):
    c = client().login("va@t.id")
    form = edit_form(db.session.get(Product, world.pa_id), name="Better name")  # page opened with 3 in stock
    buyer = client().login("b1@t.id")
    buyer.post(f"/cart/add/{world.pa_id}", {"quantity": 2})
    buyer.post("/orders/create")
    c.post(f"/vendor/products/{world.pa_id}/edit", form)
    product = reload(Product, world.pa_id)
    assert (product.name, product.stock_qty) == ("Better name", 1)


def test_parallel_stock_clicks_are_all_counted(file_app):
    with file_app.app_context():
        vendor = make_user("v@t.id", "vendor")
        pid = make_product(make_merchant(vendor), stock=100).id
        db.session.commit()
        clients = [Client(file_app).login("v@t.id") for _ in range(6)]
        tokens = [c.token() for c in clients]

    def click(c, token):
        return [c.c.post(f"/vendor/products/{pid}/stock", json={"delta": -1},
                         headers={"X-CSRFToken": token}).status_code for _ in range(5)]

    results = run_together([lambda c=c, t=t: click(c, t) for c, t in zip(clients, tokens)])
    with file_app.app_context():
        assert db.session.get(Product, pid).stock_qty == 70, results


# ----------------------------------------------------------- double submits
def test_same_email_registered_twice_at_once(file_app):
    clients = [Client(file_app) for _ in range(5)]
    with file_app.app_context():
        tokens = [c.token() for c in clients]
    form = {"email": "same@gmail.com", "password": "password1"}
    results = run_together([lambda c=c, t=t: c.c.post("/auth/sign-up", data={**form, "csrf_token": t}).status_code
                            for c, t in zip(clients, tokens)])
    assert sorted(results) == [302, 400, 400, 400, 400]


def test_double_store_application_creates_one_store(file_app):
    with file_app.app_context():
        make_user("b@t.id")
        db.session.commit()
        clients = [Client(file_app).login("b@t.id") for _ in range(5)]
        tokens = [c.token() for c in clients]
    form = {"business_name": "Twice", "address": "Jl. A", "food_category": "Bakery"}
    results = run_together([lambda c=c, t=t: c.c.post("/merchant/register", data={**form, "csrf_token": t}).status_code
                            for c, t in zip(clients, tokens)])
    with file_app.app_context():
        assert Merchant.query.count() == 1, results


# ---------------------------------------------------------------- odd values
def test_time_must_use_plain_digits(world, client):
    c = client().login("va@t.id")
    product = db.session.get(Product, world.pa_id)
    r = c.post(f"/vendor/products/{world.pa_id}/edit", edit_form(product, pickup_end="1٣:00"))
    assert r.status_code == 400


@pytest.mark.parametrize("raw", ["2.5", "1,5", "1.2.3"])
def test_decimal_stock_is_refused_not_multiplied(world, client, raw):
    c = client().login("va@t.id")
    product = db.session.get(Product, world.pa_id)
    assert c.post(f"/vendor/products/{world.pa_id}/edit", edit_form(product, stock_qty=raw)).status_code == 400
    assert reload(Product, world.pa_id).stock_qty == 3


@pytest.mark.parametrize("name", ["\u200b\u200b\u200b", "\u202e\u2066", "\u2060 \u00ad"])
def test_invisible_names_are_refused(world, client, name):
    c = client().login("va@t.id")
    product = db.session.get(Product, world.pa_id)
    assert c.post(f"/vendor/products/{world.pa_id}/edit", edit_form(product, name=name)).status_code == 400
    c.post("/account/name", {"name": name})
    assert reload(User, world.va_id).name == "va"


def test_unknown_scanner_action_does_not_complete_the_order(world, client):
    buyer = client().login("b1@t.id")
    buyer.post(f"/cart/add/{world.pa_id}")
    buyer.post("/orders/create")
    order = Order.query.one()
    client().login("va@t.id").post("/vendor/scanner", {"order_code": order.order_code, "action": "cancle"})
    assert reload(Order, order.id).status == "reserved"


def test_damaged_photos_never_crash(world, client):
    rng = random.Random(12)
    c = client().login("va@t.id")
    form = edit_form(db.session.get(Product, world.pa_id))
    for fmt in ("PNG", "JPEG", "WEBP"):
        buf = io.BytesIO()
        Image.effect_noise((60, 60), 80).convert("RGB").save(buf, fmt)
        for _ in range(60):
            data = bytearray(buf.getvalue())
            for _ in range(rng.randint(1, 12)):
                data[rng.randrange(8, len(data))] = rng.randrange(256)
            r = c.post(f"/vendor/products/{world.pa_id}/edit",
                       {**form, "photo": (io.BytesIO(bytes(data)), f"x.{fmt.lower()}")},
                       content_type="multipart/form-data")
            assert r.status_code in (302, 400)


# ------------------------------------------------------------------ operation
def _with_admin(tmp_path, password):
    class Hosted(TestConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'hosted.db'}"
        AUTO_MIGRATE = True
        ADMIN_EMAIL, ADMIN_PASSWORD = "boss@t.id", password
    return create_app(Hosted)


def test_restart_keeps_the_password_the_admin_chose(tmp_path):
    first = _with_admin(tmp_path, "from-render-1")
    with first.app_context():
        Client(first).login("boss@t.id", "from-render-1").post("/account/password", {
            "current_password": "from-render-1", "new_password": "my-own-secret", "confirm_password": "my-own-secret"})
    second = _with_admin(tmp_path, "from-render-1")
    with second.app_context():
        assert User.query.one().check_password("my-own-secret")


def test_promoting_an_account_to_admin_signs_out_its_old_sessions(world, client):
    from seed import ensure_admin
    squatter = client().login("b1@t.id")
    ensure_admin("b1@t.id", "new-admin-password")
    assert squatter.get("/admin/users").status_code == 302


def test_errors_are_still_logged_after_migrations(tmp_path):
    logger = logging.getLogger("gunicorn.error")
    logger.disabled = False
    _with_admin(tmp_path, "from-render-1")
    assert not logger.disabled


def test_lists_do_not_load_photo_bytes(world, client):
    from sqlalchemy import event
    seen = []
    event.listen(db.engine, "before_cursor_execute", lambda *a: seen.append(a[2]))
    client().get("/explore")
    client().get("/nearby")
    assert seen and not [q for q in seen if "image_data" in q]


def test_explore_query_count_does_not_grow_with_products(world, client):
    from sqlalchemy import event
    seen = []
    event.listen(db.engine, "before_cursor_execute", lambda *a: seen.append(a[2]))
    client().get("/explore")
    before = len(seen)
    for i in range(8):
        make_product(make_merchant(make_user(f"n{i}@t.id", "vendor"), name=f"N{i}"), f"P{i}")
    db.session.commit()
    db.session.expunge_all()
    seen.clear()
    client().get("/explore")
    assert len(seen) <= before
