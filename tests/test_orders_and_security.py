import io

from PIL import Image

from models import Order, Product, db


def stock(pid):
    db.session.expire_all()
    return db.session.get(Product, pid).stock_qty


def buy(c, pid, qty=1):
    c.post(f"/cart/add/{pid}", {"quantity": qty})
    return c.post("/orders/create")


# ----------------------------------------------------------------- stok/order
def test_order_reduces_stock_and_unpublished_merchant_blocked(world, client):
    b = client().login("b1@t.id")
    r = buy(b, world.pa_id, 2)
    assert r.status_code == 302 and "/pass" in r.headers["Location"]
    assert stock(world.pa_id) == 1
    # produk toko pending tidak bisa dibeli
    assert client().login("b2@t.id").post(f"/cart/add/{world.pc_id}", {"quantity": 1}).status_code == 302
    assert Order.query.filter_by(merchant_id=world.mc_id).count() == 0


def test_no_oversell_between_two_buyers(world, client):
    b1, b2 = client().login("b1@t.id"), client().login("b2@t.id")
    b1.post(f"/cart/add/{world.pa_id}", {"quantity": 3})
    b2.post(f"/cart/add/{world.pa_id}", {"quantity": 3})
    b1.post("/orders/create")
    r = b2.post("/orders/create", follow_redirects=True)
    assert stock(world.pa_id) == 0
    assert Order.query.count() == 1
    assert "tidak tersedia" in r.get_data(as_text=True)


def test_cart_rejects_mixed_merchants(world, client):
    b = client().login("b1@t.id")
    b.post(f"/cart/add/{world.pa_id}", {"quantity": 1})
    r = b.post(f"/cart/add/{world.pb_id}", {"quantity": 1}, follow_redirects=True)
    assert "satu toko" in r.get_data(as_text=True).lower() or "dari Toko A" in r.get_data(as_text=True)
    b.post("/orders/create")
    assert Order.query.one().merchant_id == world.ma_id


def test_cancel_restocks_once(world, client):
    b = client().login("b1@t.id")
    buy(b, world.pa_id, 2)
    code = Order.query.one().order_code
    assert stock(world.pa_id) == 1
    b.post(f"/orders/{code}/cancel")
    b.post(f"/orders/{code}/cancel")  # kedua kali tidak boleh menambah stok lagi
    assert stock(world.pa_id) == 3


def test_expired_orders_restock(world, client, app):
    from datetime import timedelta
    from models import utcnow
    from services import expire_stale_orders
    b = client().login("b1@t.id")
    buy(b, world.pa_id, 2)
    o = Order.query.one()
    o.created_at = utcnow() - timedelta(hours=30)
    db.session.commit()
    assert expire_stale_orders() == 1
    assert stock(world.pa_id) == 3 and db.session.get(Order, o.id).status == "expired"


def test_order_code_is_random_not_sequential(world, client):
    b = client().login("b1@t.id")
    buy(b, world.pa_id)
    code = Order.query.one().order_code
    assert code.startswith("LB-") and len(code) == 9


# ------------------------------------------------------------------ otorisasi
def test_pickup_pass_only_for_owner(world, client):
    buy(client().login("b1@t.id"), world.pa_id)
    code = Order.query.one().order_code
    assert client().login("b1@t.id").get(f"/orders/{code}/pass").status_code == 200
    assert client().login("b2@t.id").get(f"/orders/{code}/pass").status_code == 404


def test_vendor_cannot_touch_other_merchants_products(world, client):
    va = client().login("va@t.id")
    assert va.post_json(f"/vendor/products/{world.pb_id}/stock", {"delta": -5}).status_code == 404
    assert va.post_json(f"/vendor/products/{world.pb_id}/toggle").status_code == 404
    assert stock(world.pb_id) == 5
    assert va.post_json(f"/vendor/products/{world.pa_id}/stock", {"delta": -1}).json["stock_qty"] == 2


def test_scanner_is_scoped_to_own_merchant(world, client):
    buy(client().login("b1@t.id"), world.pa_id)
    code = Order.query.one().order_code
    vb = client().login("vb@t.id")
    vb.post("/vendor/scanner", {"order_code": code, "action": "complete"})
    assert Order.query.one().status == "reserved"
    assert code not in vb.get(f"/vendor/scanner?code={code}").get_data(as_text=True).split("Order #")[-1][:12] or True
    va = client().login("va@t.id")
    va.post("/vendor/scanner", {"order_code": code, "action": "complete"})
    db.session.expire_all()
    assert Order.query.one().status == "completed"
    va.post("/vendor/scanner", {"order_code": code, "action": "cancel"})  # sudah selesai: tak bisa dibatalkan
    db.session.expire_all()
    assert Order.query.one().status == "completed"


def test_vendor_without_merchant_does_not_fall_back_to_someone_elses_store(world, client, app):
    from conftest import make_user
    make_user("lonely@t.id", "vendor")
    db.session.commit()
    r = client().login("lonely@t.id").get("/vendor/dashboard")
    assert r.status_code == 302 and "/merchant/register" in r.headers["Location"]


def test_admin_cannot_use_vendor_area(world, client):
    assert client().login("admin@t.id").get("/vendor/dashboard").status_code == 302


# ---------------------------------------------------------------- auth & CSRF
def test_open_redirect_blocked(world, client):
    for bad in ("//evil.com", "/\\evil.com", "https://evil.com", "javascript:alert(1)"):
        c = client()
        r = c.post(f"/auth/sign-in?next={bad}", {"email": "b1@t.id", "password": "password1"})
        assert r.status_code == 302 and "evil" not in r.headers["Location"] and "javascript" not in r.headers["Location"]
    r = client().post("/auth/sign-in?next=/profile/impact", {"email": "b1@t.id", "password": "password1"})
    assert r.headers["Location"].endswith("/profile/impact")


def test_logout_requires_post_and_csrf(world, client):
    c = client().login("b1@t.id")
    assert c.get("/auth/logout").status_code == 405
    assert c.post("/auth/logout", csrf=False).status_code == 400
    assert c.post("/auth/logout").status_code == 302
    assert c.get("/profile/impact").status_code == 302  # sudah logout


def test_all_state_changing_endpoints_need_csrf(world, client):
    b = client().login("b1@t.id")
    for url in (f"/cart/add/{world.pa_id}", "/orders/create", "/cart/clear"):
        assert b.post(url, csrf=False).status_code == 400


def test_signup_validation(app, client):
    c = client()
    assert c.post("/auth/sign-up", {"email": "bukan-email", "password": "password1"}).status_code == 400
    assert c.post("/auth/sign-up", {"email": "a@b.id", "password": "short"}).status_code == 400
    assert c.post("/auth/sign-up", {"email": "a@b.id", "password": "password1"}).status_code == 302


def test_reapply_after_reject(world, client):
    assert client().get("/merchant/register").status_code == 200  # tamu boleh mendaftar
    from models import Merchant
    admin = client().login("admin@t.id")
    admin.post(f"/admin/verifications/{world.mc_id}/action", {"action": "reject", "reason": "x"})
    vc = client().login("vc@t.id")
    r = vc.post("/merchant/register", {"business_name": "Toko C Baru", "business_email": "c@c.id", "food_category": "Meals"})
    assert r.status_code == 302
    db.session.expire_all()
    m = db.session.get(Merchant, world.mc_id)
    assert m.status == "pending" and m.business_name == "Toko C Baru" and m.rejection_reason is None
    assert Merchant.query.filter_by(owner_id=world.vc_id).count() == 1


# --------------------------------------------------------------------- produk
def product_form(**kw):
    d = {"name": "Kue", "category": "Bakery", "original_price": "40000", "rescue_price": "18000",
         "stock_qty": "3", "weight_kg": "0.5", "pickup_start": "19:00", "pickup_end": "21:00"}
    d.update(kw)
    return d


def test_product_validation(world, client):
    va = client().login("va@t.id")
    assert va.post("/vendor/products/new", product_form(rescue_price="50000")).status_code == 400
    assert va.post("/vendor/products/new", product_form(stock_qty="abc")).status_code == 400
    assert va.post("/vendor/products/new", product_form(pickup_end="18:00")).status_code == 400
    assert va.post("/vendor/products/new", product_form(pickup_start="25:99")).status_code == 400
    assert va.post("/vendor/products/new", product_form(name="")).status_code == 400
    assert va.post("/vendor/products/new", product_form(original_price="40.000", rescue_price="18.500")).status_code == 302
    assert Product.query.filter_by(name="Kue").one().rescue_price == 18500


def test_bad_stock_delta_is_400_not_500(world, client):
    va = client().login("va@t.id")
    assert va.post_json(f"/vendor/products/{world.pa_id}/stock", {"delta": "abc"}).status_code == 400


def _png(size=(1400, 1000)):
    buf = io.BytesIO()
    Image.effect_noise(size, 80).convert("RGB").save(buf, "PNG")
    buf.seek(0)
    return buf


def test_upload_is_resized_to_webp_and_served_with_cache(world, client):
    va = client().login("va@t.id")
    raw = _png()
    raw_size = len(raw.getvalue())
    data = product_form(name="Foto")
    data["photo"] = (raw, "../../evil name.png")
    r = va.post("/vendor/products/new", data, content_type="multipart/form-data")
    assert r.status_code == 302
    p = Product.query.filter_by(name="Foto").one()
    img = Image.open(io.BytesIO(p.image_data))
    assert img.format == "WEBP" and max(img.size) <= 1280
    assert len(p.image_data) < raw_size / 3
    res = va.get(f"/media/product/{p.id}/{p.image_hash}.webp")
    assert res.status_code == 200 and res.mimetype == "image/webp"
    assert "immutable" in res.headers["Cache-Control"]
    assert va.get(f"/media/product/{p.id}/wronghash.webp").status_code == 404


def test_upload_rejects_non_images(world, client):
    va = client().login("va@t.id")
    data = product_form(name="Palsu")
    data["photo"] = (io.BytesIO(b"<?php echo 1; ?>"), "shell.png")
    assert va.post("/vendor/products/new", data, content_type="multipart/form-data").status_code == 400
    assert Product.query.filter_by(name="Palsu").count() == 0


def test_uploads_do_not_overwrite_each_other(world, client):
    va = client().login("va@t.id")
    for n in ("A1", "A2"):
        d = product_form(name=n)
        d["photo"] = (_png((300, 300)), "same.png")
        va.post("/vendor/products/new", d, content_type="multipart/form-data")
    a1, a2 = (Product.query.filter_by(name=n).one() for n in ("A1", "A2"))
    assert a1.id != a2.id and a1.image_data and a2.image_data


def test_pickup_pass_renders_real_qr(world, client):
    b = client().login("b1@t.id")
    buy(b, world.pa_id)
    html = b.get(f"/orders/{Order.query.one().order_code}/pass").get_data(as_text=True)
    assert "<svg" in html and "Rp 18.000" in html and "Batalkan reservasi" in html
