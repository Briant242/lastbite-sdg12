"""Chaos / abuse testing: input di luar nalar, double-submit, balapan (race), dan data rusak.
Tujuannya satu: app tidak boleh 500, data tidak boleh rusak, dan aturan bisnis tidak boleh jebol."""
import io
import threading

import pytest
from PIL import Image

from conftest import Client, make_merchant, make_product, make_user
from models import Merchant, Order, Product, User, db

WEIRD = [
    "", " ", "A" * 20000, "\x00", "null\x00byte", "💥🍕" * 500, "'; DROP TABLE users;--", "\" OR 1=1 --",
    "<script>alert(1)</script>", "{{7*7}}", "${7*7}", "../../etc/passwd", "%s%s%s%n", "\u202e\u0000\ufeff",
    "-1", "0", "NaN", "inf", "1e999", "9" * 400, "0x10", "١٢٣",
]


def no_500(r):
    assert r.status_code < 500, r.get_data(as_text=True)[:300]
    return r


def stock(pid):
    db.session.expire_all()
    return db.session.get(Product, pid).stock_qty


# ------------------------------------------------------------- input aneh
@pytest.mark.parametrize("val", WEIRD)
def test_weird_values_never_crash_forms(world, client, val):
    va = client().login("va@t.id")
    form = {"name": val, "category": val, "original_price": val, "rescue_price": val, "stock_qty": val,
            "weight_kg": val, "pickup_start": val, "pickup_end": val, "description": val}
    no_500(va.post("/vendor/products/new", form))
    no_500(va.post_json(f"/vendor/products/{world.pa_id}/stock", {"delta": val}))
    no_500(va.post_json(f"/vendor/products/{world.pa_id}/stock", {"stock_qty": val}))
    no_500(va.get("/vendor/scanner", query_string={"code": val}))
    no_500(va.post("/vendor/scanner", {"order_code": val, "action": val}))
    b = client().login("b1@t.id")
    no_500(b.post(f"/cart/add/{world.pa_id}", {"quantity": val}))
    no_500(b.post(f"/cart/update/{world.pa_id}", {"quantity": val}))
    no_500(b.get("/explore", query_string={"q": val, "category": val}))
    no_500(b.get(f"/orders/{val[:50] or 'x'}/pass"))
    no_500(client().post("/auth/sign-up", {"email": val, "password": val, "name": val}))
    no_500(client().post("/auth/sign-in", {"email": val, "password": val, "next": val}))
    admin = client().login("admin@t.id")
    no_500(admin.post(f"/admin/verifications/{world.mc_id}/action", {"action": val, "reason": val, "return_status": val}))
    no_500(admin.get("/admin/verifications", query_string={"status": val}))
    # tidak ada data rusak yang lolos
    for p in Product.query.all():
        assert p.stock_qty >= 0 and 0 < p.rescue_price < p.original_price <= 10_000_000


def test_huge_path_ids_are_404_not_500(world, client):
    b = client().login("b1@t.id")
    for url in ("/food/99999999999999999999999", "/food/-1", "/food/0", f"/cart/add/{10**30}"):
        r = b.post(url) if url.startswith("/cart") else b.get(url)
        assert r.status_code in (404, 405), (url, r.status_code)
    va = client().login("va@t.id")
    assert va.post_json(f"/vendor/products/{10**30}/stock", {"delta": 1}).status_code == 404


def test_xss_is_escaped_in_every_page(world, client):
    va = client().login("va@t.id")
    xss = '<script>alert("x")</script>'
    va.post("/vendor/products/new", {"name": xss, "original_price": "40000", "rescue_price": "18000",
                                     "stock_qty": "2", "weight_kg": "0.5", "pickup_start": "10:00", "pickup_end": "11:00"})
    for url in ("/explore", "/vendor/dashboard", "/nearby"):
        assert xss not in va.get(url).get_data(as_text=True)
    admin = client().login("admin@t.id")
    admin.post(f"/admin/verifications/{world.mc_id}/action", {"action": "reject", "reason": xss})
    assert xss not in admin.get("/admin/verifications?status=rejected").get_data(as_text=True)
    assert xss not in client().login("vc@t.id").get("/merchant/pending").get_data(as_text=True)


def test_ssti_not_evaluated(world, client):
    va = client().login("va@t.id")
    va.post("/vendor/products/new", {"name": "{{7*7}}", "original_price": "40000", "rescue_price": "18000",
                                     "stock_qty": "2", "weight_kg": "0.5", "pickup_start": "10:00", "pickup_end": "11:00"})
    html = client().get("/explore").get_data(as_text=True)
    assert "{{7*7}}" in html and ">49<" not in html


def test_extremely_long_inputs_are_truncated_or_rejected(world, client):
    c = client()
    r = c.post("/auth/sign-up", {"email": "a" * 300 + "@x.id", "password": "password1"})
    assert r.status_code == 400
    r = c.post("/auth/sign-up", {"email": "ok@x.id", "password": "p" * 5000})
    assert r.status_code == 400  # cegah DoS hashing password raksasa
    va = client().login("va@t.id")
    va.post("/vendor/products/new", {"name": "N" * 5000, "description": "D" * 50000, "original_price": "40000",
                                     "rescue_price": "18000", "stock_qty": "2", "weight_kg": "0.5",
                                     "pickup_start": "10:00", "pickup_end": "11:00"})
    p = Product.query.filter(Product.name.like("NNN%")).one()
    assert len(p.name) <= 150 and len(p.description) <= 1000


def test_numbers_out_of_reason_rejected(world, client):
    va = client().login("va@t.id")
    base = {"name": "X", "original_price": "40000", "rescue_price": "18000", "stock_qty": "2", "weight_kg": "0.5",
            "pickup_start": "10:00", "pickup_end": "11:00"}
    for k, v in [("stock_qty", "-5"), ("stock_qty", "100000"), ("weight_kg", "-1"), ("weight_kg", "nan"),
                 ("weight_kg", "inf"), ("weight_kg", "9999"), ("original_price", "-1"), ("original_price", "99999999999"),
                 ("rescue_price", "0")]:
        assert va.post("/vendor/products/new", {**base, k: v}).status_code == 400, (k, v)
    assert Product.query.filter_by(name="X").count() == 0
    # stok tidak bisa dibuat negatif / meledak
    assert va.post_json(f"/vendor/products/{world.pa_id}/stock", {"delta": -10**6}).status_code == 400
    assert va.post_json(f"/vendor/products/{world.pa_id}/stock", {"delta": 10**30}).status_code == 400
    assert stock(world.pa_id) == 3


def test_malformed_json_bodies(world, client):
    va = client().login("va@t.id")
    tok = va.token()
    for body in ("[1,2,3]", "null", '"str"', "{bad json", "", "123"):
        r = va.c.post(f"/vendor/products/{world.pa_id}/stock", data=body,
                      headers={"Content-Type": "application/json", "X-CSRFToken": tok})
        assert r.status_code < 500, body


# ------------------------------------------------------- aturan bisnis dibobol
def test_price_and_total_tampering_has_no_effect(world, client):
    b = client().login("b1@t.id")
    b.post(f"/cart/add/{world.pa_id}", {"quantity": 1, "rescue_price": "1", "price": "1", "total_price": "1"})
    b.post("/orders/create", {"total_price": "1", "total_saved": "999999"})
    o = Order.query.one()
    assert o.total_price == 18000 and o.total_saved == 22000


def test_cart_quantity_abuse_is_clamped(world, client):
    b = client().login("b1@t.id")
    for q in ("999999", "-5", "0", "abc", "1.5", ""):
        b.post(f"/cart/add/{world.pa_id}", {"quantity": q})
    b.post(f"/cart/update/{world.pa_id}", {"quantity": "1000000"})
    html = b.get("/reservation").get_data(as_text=True)
    b.post("/orders/create")
    o = Order.query.one()
    assert 1 <= o.items[0].quantity <= 3 and stock(world.pa_id) >= 0
    # update item yang tidak ada di tas tidak boleh menyelundupkan item
    b2 = client().login("b2@t.id")
    b2.post(f"/cart/update/{world.pb_id}", {"quantity": "2"})
    assert b2.post("/orders/create").status_code == 302 and Order.query.count() == 1


def test_double_click_creates_one_order(world, client):
    b = client().login("b1@t.id")
    b.post(f"/cart/add/{world.pa_id}", {"quantity": 1})
    r1, r2 = b.post("/orders/create"), b.post("/orders/create")
    assert Order.query.count() == 1 and stock(world.pa_id) == 2


def test_item_deactivated_or_sold_out_after_adding_to_cart(world, client):
    b = client().login("b1@t.id")
    b.post(f"/cart/add/{world.pa_id}", {"quantity": 2})
    client().login("va@t.id").post_json(f"/vendor/products/{world.pa_id}/toggle")
    r = b.post("/orders/create", follow_redirects=True)
    assert Order.query.count() == 0 and stock(world.pa_id) == 3
    assert r.status_code == 200


def test_price_change_after_cart_uses_current_price_snapshot(world, client):
    b = client().login("b1@t.id")
    b.post(f"/cart/add/{world.pa_id}", {"quantity": 1})
    p = db.session.get(Product, world.pa_id)
    p.rescue_price = 20000
    db.session.commit()
    b.post("/orders/create")
    assert Order.query.one().total_price == 20000
    p.rescue_price = 1000
    db.session.commit()
    assert Order.query.one().items[0].unit_price == 20000  # snapshot, tidak ikut berubah


def test_vendor_cannot_order_from_own_store(world, client):
    va = client().login("va@t.id")
    va.post(f"/cart/add/{world.pa_id}", {"quantity": 1})
    va.post("/orders/create")
    assert Order.query.count() == 0 and stock(world.pa_id) == 3


def test_admin_actions_on_missing_things(world, client):
    admin = client().login("admin@t.id")
    assert no_500(admin.post("/admin/verifications/999999/action", {"action": "approve"})).status_code == 302
    assert no_500(admin.post("/admin/verifications/99999999999999999999/action", {"action": "approve"})).status_code in (302, 404)


def test_reason_is_truncated(world, client):
    admin = client().login("admin@t.id")
    admin.post(f"/admin/verifications/{world.mc_id}/action", {"action": "reject", "reason": "R" * 5000})
    db.session.expire_all()
    assert len(db.session.get(Merchant, world.mc_id).rejection_reason) <= 255


def test_wrong_http_verbs(world, client):
    b = client().login("b1@t.id")
    for url in ("/orders/create", f"/cart/add/{world.pa_id}", "/cart/clear", "/auth/logout"):
        assert b.get(url).status_code == 405
    assert b.c.delete("/explore").status_code == 405


def test_tampered_or_stale_session(world, client, app):
    c = app.test_client()
    c.set_cookie("session", "garbage.value.here")
    assert no_500(c.get("/profile/impact")).status_code == 302
    c2 = client().login("b1@t.id")
    User.query.filter_by(email="b1@t.id").delete()  # akun dihapus saat sesi masih hidup
    db.session.commit()
    assert no_500(c2.get("/profile/impact")).status_code == 302


# ---------------------------------------------------------------- file upload
def _upload(va, payload, filename="x.png", name="U"):
    data = {"name": name, "original_price": "40000", "rescue_price": "18000", "stock_qty": "2", "weight_kg": "0.5",
            "pickup_start": "10:00", "pickup_end": "11:00", "photo": (io.BytesIO(payload), filename)}
    return va.post("/vendor/products/new", data, content_type="multipart/form-data")


def _img(fmt, size=(50, 50), mode="RGB"):
    b = io.BytesIO()
    Image.new(mode, size, "red").save(b, fmt)
    return b.getvalue()


def test_hostile_uploads(world, client):
    va = client().login("va@t.id")
    good = _img("PNG")
    cases = {
        "empty": b"",
        "text": b"hello",
        "php": b"<?php system($_GET['c']); ?>",
        "svg_xss": b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"/>',
        "gif": _img("GIF"),
        "bmp": _img("BMP"),
        "truncated": good[: len(good) // 2],
        "png_header_only": good[:8],
        "pixel_bomb": _img("PNG", (12000, 12000), "1"),   # file kecil, 144 juta piksel
        "polyglot": good + b"<?php evil(); ?>",
    }
    for label, payload in cases.items():
        r = _upload(va, payload, name=f"U-{label}")
        assert r.status_code in (400, 302), label
        if label != "polyglot":
            assert r.status_code == 400, label
    # polyglot boleh lolos, tapi hasilnya di-encode ulang jadi WebP murni (payload php hilang)
    p = Product.query.filter_by(name="U-polyglot").first()
    assert p is None or b"<?php" not in p.image_data


def test_upload_with_alpha_and_exif_rotation(world, client):
    va = client().login("va@t.id")
    assert _upload(va, _img("PNG", (100, 60), "RGBA"), name="Alpha").status_code == 302
    assert _upload(va, _img("WEBP"), "a.jpg", name="Webp").status_code == 302
    for n in ("Alpha", "Webp"):
        assert Image.open(io.BytesIO(Product.query.filter_by(name=n).one().image_data)).format == "WEBP"


# --------------------------------------------------------------- balapan nyata
def test_race_many_buyers_one_scarce_item(tmp_path):
    """25 pembeli serentak berebut stok 3 -> terjual persis 3, tidak ada oversell."""
    from app import create_app
    from config import TestConfig

    class Cfg(TestConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path/'race.db'}"
        SQLALCHEMY_ENGINE_OPTIONS = {"connect_args": {"timeout": 30, "check_same_thread": False}}

    app = create_app(Cfg)
    with app.app_context():
        db.create_all()
        owner = make_user("o@t.id", "vendor")
        m = make_merchant(owner)
        p = make_product(m, stock=3)
        buyers = [make_user(f"r{i}@t.id") for i in range(25)]
        db.session.commit()
        pid = p.id
        emails = [b.email for b in buyers]

    results, errors, barrier = [], [], threading.Barrier(25)

    def run(email):
        try:
            c = Client(app)
            with app.app_context():
                c.login(email)
                c.post(f"/cart/add/{pid}", {"quantity": 1})
                db.session.remove()  # lepas koneksi sebelum balapan dimulai
                barrier.wait(timeout=60)
                results.append(c.post("/orders/create").status_code)
        except Exception as exc:  # noqa
            barrier.abort()
            errors.append(repr(exc)[:300])

    threads = [threading.Thread(target=run, args=(e,)) for e in emails]
    [t.start() for t in threads]
    [t.join(60) for t in threads]
    assert not errors, errors[:3]
    with app.app_context():
        assert db.session.get(Product, pid).stock_qty == 0
        assert Order.query.count() == 3
        assert all(c < 500 for c in results)
        db.session.remove()


def test_race_cancel_and_complete_same_order(world, client):
    """Pembeli membatalkan sementara vendor menyelesaikan: hanya satu yang menang, stok konsisten."""
    b = client().login("b1@t.id")
    b.post(f"/cart/add/{world.pa_id}", {"quantity": 2})
    b.post("/orders/create")
    code = Order.query.one().order_code
    va = client().login("va@t.id")
    va.post("/vendor/scanner", {"order_code": code, "action": "complete"})
    b.post(f"/orders/{code}/cancel")
    db.session.expire_all()
    assert Order.query.one().status == "completed" and stock(world.pa_id) == 1
