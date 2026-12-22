"""One or more tests for each logic problem found in the audit."""
import re
import threading
from datetime import timedelta

import pytest
from conftest import make_merchant, make_product, make_user

import clock
from models import Merchant, Order, PasswordReset, Product, User, db, utcnow
from services import expire_stale_orders


def reserve(c, pid, qty=1, token=""):
    c.post(f"/cart/add/{pid}", {"quantity": qty})
    return c.post("/orders/create", {"checkout_token": token})


def refresh():
    db.session.expire_all()


# -- 2: the bag survives signing in --------------------------------------------
def test_guest_bag_survives_sign_in_and_sign_up(world, client):
    for after in (lambda c: c.login("b1@t.id"),
                  lambda c: c.post("/auth/sign-up", {"email": "new@gmail.com", "password": "password1"})):
        c = client()
        c.post(f"/cart/add/{world.pa_id}", {"quantity": 2})
        after(c)
        assert "Bread A" in c.get("/reservation").get_data(as_text=True)


def test_own_store_items_are_dropped_from_the_bag_at_sign_in(world, client):
    c = client()
    c.post(f"/cart/add/{world.pa_id}", {"quantity": 1})
    c.login("va@t.id")
    with c.c.session_transaction() as s:
        assert not s.get("cart")


# -- 3: no double order ----------------------------------------------------------
def test_same_checkout_token_creates_one_order(world, client):
    c = client().login("b1@t.id")
    c.post(f"/cart/add/{world.pa_id}", {"quantity": 1})
    html = c.get("/reservation").get_data(as_text=True)
    token = re.search(r'name="checkout_token" value="([^"]+)"', html).group(1)
    with c.c.session_transaction() as s:
        saved = dict(s["cart"])
    first = c.post("/orders/create", {"checkout_token": token})
    with c.c.session_transaction() as s:  # the second request left the browser before the first answered
        s["cart"] = saved
    second = c.post("/orders/create", {"checkout_token": token})
    assert first.headers["Location"] == second.headers["Location"]
    assert Order.query.count() == 1
    refresh()
    assert db.session.get(Product, world.pa_id).stock_qty == 2


def test_concurrent_checkout_creates_one_order(tmp_path):
    from app import create_app
    from config import TestConfig

    class Cfg(TestConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path}/race.db"

    app = create_app(Cfg)
    with app.app_context():
        db.create_all()
        buyer = make_user("r@t.id")
        store = make_merchant(make_user("v@t.id", "vendor"))
        pid = make_product(store, stock=5).id
        uid = buyer.id
        db.session.commit()

    from services import ServiceError, place_order
    results = []

    def run():
        with app.app_context():
            try:
                results.append(place_order(uid, {str(pid): 1}, "same-token").id)
            except Exception as exc:  # recorded so the assertion can show it
                results.append(repr(exc))

    threads = [threading.Thread(target=run) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    with app.app_context():
        assert Order.query.count() == 1, results
        assert db.session.get(Product, pid).stock_qty == 4, results
        db.session.remove()
        db.engine.dispose()


# -- 4: closing time --------------------------------------------------------------
@pytest.mark.parametrize("change", ["ended", "yesterday"])
def test_closed_listings_are_hidden_and_cannot_be_ordered(world, client, monkeypatch, change):
    product = db.session.get(Product, world.pa_id)
    if change == "ended":
        product.pickup_end = "00:00"
        monkeypatch.setattr("models.now_hhmm", lambda: "12:00")
        monkeypatch.setattr("routes.buyer.now_hhmm", lambda: "12:00")
    else:
        product.listed_on = clock.today() - timedelta(days=1)
    db.session.commit()
    c = client().login("b1@t.id")
    assert "Bread A" not in c.get("/explore").get_data(as_text=True)
    reserve(c, world.pa_id)
    assert Order.query.count() == 0


def test_vendor_can_relist(world, client):
    db.session.get(Product, world.pa_id).listed_on = clock.today() - timedelta(days=1)
    db.session.commit()
    va = client().login("va@t.id")
    assert "Relist today" in va.get("/vendor/dashboard").get_data(as_text=True)
    va.post(f"/vendor/products/{world.pa_id}/relist")
    refresh()
    assert db.session.get(Product, world.pa_id).is_available
    assert "Bread A" in client().get("/explore").get_data(as_text=True)


def test_order_expires_after_the_pickup_deadline(world, client):
    reserve(client().login("b1@t.id"), world.pa_id)
    order = Order.query.one()
    assert order.pickup_deadline is not None
    assert expire_stale_orders() == 0
    order.pickup_deadline = utcnow() - timedelta(seconds=1)
    db.session.commit()
    assert expire_stale_orders() == 1


# -- 5 and 6 ------------------------------------------------------------------------
def test_at_most_two_open_reservations(world, client):
    c = client().login("b1@t.id")
    reserve(c, world.pa_id)
    reserve(c, world.pa_id)
    r = reserve(c, world.pa_id)
    assert Order.query.count() == 2 and r.headers["Location"].endswith("/reservation")


def test_impact_counts_collected_orders_only(world, client):
    c = client().login("b1@t.id")
    reserve(c, world.pa_id)
    assert "0.00 kg" in c.get("/profile/impact").get_data(as_text=True)
    code = Order.query.one().order_code
    client().login("va@t.id").post("/vendor/scanner", {"order_code": code, "action": "complete"})
    assert "0.00 kg" not in c.get("/profile/impact").get_data(as_text=True)


# -- 7, 8, 9 ------------------------------------------------------------------------
def test_sending_a_store_back_to_pending_cancels_its_reservations(world, client):
    buyer = client().login("b1@t.id")
    reserve(buyer, world.pa_id, 2)
    client().login("admin@t.id").post(f"/admin/verifications/{world.ma_id}/action", {"action": "reopen"})
    refresh()
    order = Order.query.one()
    assert order.status == "cancelled" and order.cancel_reason
    assert db.session.get(Product, world.pa_id).stock_qty == 3
    assert order.cancel_reason in buyer.get(f"/orders/{order.order_code}/pass").get_data(as_text=True)


def test_deactivating_a_vendor_cancels_open_reservations(world, client):
    reserve(client().login("b1@t.id"), world.pa_id)
    client().login("va@t.id").post("/account/deactivate", {"current_password": "password1"})
    refresh()
    assert Order.query.one().status == "cancelled"


def test_deleted_store_cannot_be_reviewed_again(world, client):
    reserve(client().login("b1@t.id"), world.pa_id)
    client().login("va@t.id").post("/account/delete",
                                   {"current_password": "password1", "consent": "1", "confirm_text": "DELETE"})
    admin = client().login("admin@t.id")
    admin.post(f"/admin/verifications/{world.ma_id}/action", {"action": "reopen"})
    refresh()
    assert db.session.get(Merchant, world.ma_id).status == "rejected"


# -- 10, 11 ---------------------------------------------------------------------------
def test_password_change_signs_out_other_devices(world, client):
    phone, laptop = client().login("b1@t.id"), client().login("b1@t.id")
    laptop.post("/account/password", {"current_password": "password1", "new_password": "fresh12345",
                                      "confirm_password": "fresh12345"})
    assert laptop.get("/account").status_code == 200
    assert phone.get("/account").status_code == 302


def test_sign_in_is_rate_limited(world, client):
    c = client()
    for _ in range(5):
        assert c.post("/auth/sign-in", {"email": "b1@t.id", "password": "nope"}).status_code == 401
    assert c.post("/auth/sign-in", {"email": "b1@t.id", "password": "password1"}).status_code == 429
    client().login("b2@t.id")  # other accounts are not affected


def test_admin_reset_link_works_once(world, client):
    admin = client().login("admin@t.id")
    html = admin.post(f"/admin/users/{world.b1_id}/reset-link").get_data(as_text=True)
    path = re.search(r'value="http://[^/]+(/auth/reset/[^"]+)"', html).group(1)
    assert path.split("/")[-1] not in {r.token_hash for r in PasswordReset.query}  # only the hash is stored
    old_session = client().login("b1@t.id")
    user = client()
    data = {"new_password": "fresh12345", "confirm_password": "fresh12345"}
    assert user.post(path, data).status_code == 302
    assert user.post(path, data).status_code == 410
    assert old_session.get("/account").status_code == 302
    client().login("b1@t.id", "fresh12345")


def test_expired_reset_link_and_non_admin_are_refused(world, client):
    admin = client().login("admin@t.id")
    html = admin.post(f"/admin/users/{world.b1_id}/reset-link").get_data(as_text=True)
    path = re.search(r'value="http://[^/]+(/auth/reset/[^"]+)"', html).group(1)
    PasswordReset.query.one().expires_at = utcnow() - timedelta(minutes=1)
    db.session.commit()
    assert client().get(path).status_code == 410
    assert client().login("b2@t.id").post(f"/admin/users/{world.b1_id}/reset-link").status_code == 302
    assert client().login("admin@t.id").post(f"/admin/users/{world.admin_id}/reset-link").status_code == 404
    assert PasswordReset.query.count() == 1


# -- 12, 13, 14 -------------------------------------------------------------------------
def test_pass_tab_skips_cancelled_orders(world, client):
    c = client().login("b1@t.id")
    reserve(c, world.pa_id)
    active = Order.query.one().order_code
    reserve(c, world.pa_id)
    newest = Order.query.order_by(Order.id.desc()).first().order_code
    c.post(f"/orders/{newest}/cancel")
    assert active in c.get("/orders/latest-pass").headers["Location"]
    c.post(f"/orders/{active}/cancel")
    assert c.get("/orders/latest-pass").headers["Location"].endswith("/profile/impact")


def test_times_are_shown_in_local_time(app):
    from datetime import datetime
    assert app.jinja_env.filters["localtime"](datetime(2026, 1, 1, 20, 0), "%d %H:%M") == "02 03:00"


def test_vendor_can_edit_and_delete_products(world, client):
    va = client().login("va@t.id")
    form = {"name": "Renamed", "category": "Meals", "original_price": "30000", "rescue_price": "10000",
            "stock_qty": "4", "weight_kg": "0.5", "pickup_start": "00:00", "pickup_end": "23:59"}
    assert va.post(f"/vendor/products/{world.pa_id}/edit", form).status_code == 302
    refresh()
    assert db.session.get(Product, world.pa_id).name == "Renamed"
    assert va.post(f"/vendor/products/{world.pb_id}/edit", form).status_code == 404
    assert va.post(f"/vendor/products/{world.pb_id}/delete").status_code == 404

    reserve(client().login("b1@t.id"), world.pa_id)
    va.post(f"/vendor/products/{world.pa_id}/delete")
    refresh()
    assert db.session.get(Product, world.pa_id).deleted_at is not None  # kept for the order history
    assert client().get(f"/food/{world.pa_id}").status_code == 404
    assert "Renamed" not in va.get("/vendor/dashboard").get_data(as_text=True).split('id="today"')[1]


def test_vendor_email_change_updates_the_store(world, client):
    client().login("va@t.id").post("/account/email", {"new_email": "store@gmail.com", "current_password": "password1"})
    refresh()
    assert db.session.get(Merchant, world.ma_id).business_email == "store@gmail.com"


# -- 23 and 24 -----------------------------------------------------------------------------
INDONESIAN = re.compile(
    r"\b(yang|dan|untuk|kamu|dengan|tidak|belum|sudah|masuk|daftar|keluar|simpan|hapus|batal\w*|pesanan|toko|"
    r"makanan|ambil|harga|pilih|akun|mitra|tambah|kurangi|tutup|kembali|radius|sampai|porsi|bayar|tamu)\b", re.I)


def _visible_text(html):
    html = re.sub(r"<(script|style|svg)\b.*?</\1>", " ", html, flags=re.S)
    attrs = " ".join(re.findall(r'(?:aria-label|placeholder|title|alt|onsubmit)="([^"]*)"', html))
    return re.sub(r"<[^>]+>", " ", html) + " " + attrs


def test_every_page_is_in_english(world, client):
    buyer = client().login("b1@t.id")
    reserve(buyer, world.pa_id)
    code = Order.query.one().order_code
    buyer.post(f"/cart/add/{world.pa_id}", {"quantity": 1})
    pages = [(client(), p) for p in ("/", "/explore", "/nearby", f"/food/{world.pa_id}", "/reservation", "/auth/sign-in",
                                     "/auth/sign-up", "/partner", "/merchant/register", "/auth/reset/x", "/nope")]
    pages += [(buyer, p) for p in ("/reservation", f"/orders/{code}/pass", "/profile/impact", "/account")]
    va, admin, vc = client().login("va@t.id"), client().login("admin@t.id"), client().login("vc@t.id")
    pages += [(va, p) for p in ("/vendor/dashboard", "/vendor/products/new", f"/vendor/products/{world.pa_id}/edit",
                                "/vendor/scanner", f"/vendor/scanner?code={code}", "/account")]
    pages += [(admin, p) for p in ("/admin/verifications", "/admin/verifications?status=approved", "/admin/users")]
    pages += [(vc, "/merchant/pending")]
    for c, path in pages:
        html = c.get(path).get_data(as_text=True)
        assert 'lang="en"' in html, path
        found = INDONESIAN.findall(_visible_text(html))
        assert not found, (path, found)


def test_missing_photo_uses_a_placeholder_and_unknown_distance_is_hidden(world, client):
    p = db.session.get(Product, world.pa_id)
    p.image_url = ""
    db.session.commit()
    html = client().get(f"/food/{world.pa_id}").get_data(as_text=True)
    assert "placeholder.svg" in html and ">Distance<" not in html


@pytest.mark.parametrize("scheme", ["postgres://", "postgresql://"])
def test_hosted_database_urls_use_the_installed_driver(monkeypatch, scheme):
    import config
    monkeypatch.setenv("DATABASE_URL", scheme + "u:p@host/db")
    assert config._database_url() == "postgresql+psycopg2://u:p@host/db"


def test_nul_bytes_are_refused(world, client):
    assert client().post("/auth/sign-in", {"email": "a\x00@b.id", "password": "password1"}).status_code == 400
    assert client().get("/explore", query_string={"q": "\x00"}).status_code == 400
