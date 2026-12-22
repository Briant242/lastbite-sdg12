"""Sign-up, vendor flow and account settings (email, password, deactivate, delete)."""
import pytest
from models import Merchant, Order, Product, User, db
from conftest import make_merchant, make_product, make_user


# --------------------------------------------------------- email validation
@pytest.mark.parametrize("email", ["a@b", "a@b.c", "no-at.com", "x y@gmail.com", "x..y@gmail.com", "@gmail.com", "a@@gmail.com", "x@gmail"])
def test_signup_rejects_bad_email(client, email):
    c = client()
    r = c.post("/auth/sign-up", {"name": "N", "email": email, "password": "password1"})
    assert r.status_code == 400
    assert "email format" in r.get_data(as_text=True)
    assert User.query.filter_by(email=email).count() == 0


@pytest.mark.parametrize("email", ["budi@gmail.com", "siti.n@unej.ac.id", "a+tag@mail.co"])
def test_signup_accepts_good_email(client, email):
    assert client().post("/auth/sign-up", {"name": "N", "email": email, "password": "password1"}).status_code == 302


def test_signup_page_shows_email_hint(client):
    html = client().get("/auth/sign-up").get_data(as_text=True)
    assert "name@gmail.com" in html


# -------------------------------------------------------------- vendor flow
def test_partner_portal_offers_both_choices(client):
    html = client().get("/partner").get_data(as_text=True)
    assert "/merchant/register" in html and "as=partner" in html


def test_sign_in_links_to_partner_portal_not_register(client):
    html = client().get("/auth/sign-in").get_data(as_text=True)
    assert 'href="/partner"' in html and 'href="/merchant/register"' not in html


def test_guest_registers_vendor_with_password_then_can_login(client):
    c = client()
    form = {"email": "new@gmail.com", "password": "password1", "confirm_password": "password1",
            "business_name": "New Stall", "food_category": "Meals", "address": "Jl. X"}
    r = c.post("/merchant/register", form)
    assert r.status_code == 302 and r.headers["Location"].endswith("/merchant/pending")
    u = User.query.filter_by(email="new@gmail.com").one()
    assert u.role == "vendor" and u.merchant.status == "pending"
    assert "waiting for approval" in c.get("/merchant/pending").get_data(as_text=True)

    # signs in later through the vendor portal: still pending -> status page
    c2 = client()
    r = c2.post("/auth/sign-in", {"email": "new@gmail.com", "password": "password1", "as": "partner"})
    assert r.headers["Location"].endswith("/merchant/pending")

    # once approved -> dashboard
    make_user("adm@t.id", "admin"); db.session.commit()
    ac = client().login("adm@t.id")
    assert ac.post(f"/admin/verifications/{u.merchant.id}/action", {"action": "approve"}).status_code == 302
    c3 = client()
    r = c3.post("/auth/sign-in", {"email": "new@gmail.com", "password": "password1", "as": "partner"})
    assert r.headers["Location"].endswith("/vendor/dashboard")
    assert c3.get("/vendor/dashboard").status_code == 200


@pytest.mark.parametrize("patch,needle", [
    ({"email": "bad"}, "email format"),
    ({"password": "short", "confirm_password": "short"}, "at least 8"),
    ({"confirm_password": "other12345"}, "do not match"),
    ({"business_name": " "}, "store name"),
    ({"email": "va@t.id"}, "already registered"),
])
def test_guest_register_validation(world, client, patch, needle):
    form = {"email": "new@gmail.com", "password": "password1", "confirm_password": "password1",
            "business_name": "Stall", "food_category": "Meals"}
    form.update(patch)
    before = User.query.count()
    r = client().post("/merchant/register", form)
    assert r.status_code == 400 and needle in r.get_data(as_text=True)
    assert User.query.count() == before and Merchant.query.count() == 3


def test_buyer_signing_in_via_partner_portal_is_sent_to_register(world, client):
    r = client().post("/auth/sign-in", {"email": "b1@t.id", "password": "password1", "as": "partner"})
    assert r.headers["Location"].endswith("/merchant/register")


def test_pending_page_for_approved_redirects_to_dashboard(world, client):
    assert client().login("va@t.id").get("/merchant/pending").headers["Location"].endswith("/vendor/dashboard")


# --------------------------------------------------------- account settings
def test_settings_requires_login(client):
    assert client().get("/account").status_code == 302


def test_change_email_needs_correct_password(world, client):
    c = client().login("b1@t.id")
    r = c.post("/account/email", {"new_email": "new@gmail.com", "current_password": "wrong"})
    assert r.status_code == 302
    db.session.expire_all()
    assert db.session.get(User, world.b1_id).email == "b1@t.id"
    c.post("/account/email", {"new_email": "new@gmail.com", "current_password": "password1"})
    db.session.expire_all()
    assert db.session.get(User, world.b1_id).email == "new@gmail.com"
    client().login("new@gmail.com")  # the new email works


@pytest.mark.parametrize("bad", ["not-an-email", "b2@t.id"])
def test_change_email_rejects_invalid_or_taken(world, client, bad):
    c = client().login("b1@t.id")
    c.post("/account/email", {"new_email": bad, "current_password": "password1"})
    db.session.expire_all()
    assert db.session.get(User, world.b1_id).email == "b1@t.id"


def test_change_password_flow(world, client):
    c = client().login("b1@t.id")
    c.post("/account/password", {"current_password": "wrong", "new_password": "fresh12345", "confirm_password": "fresh12345"})
    assert client().post("/auth/sign-in", {"email": "b1@t.id", "password": "fresh12345"}).status_code == 401
    c.post("/account/password", {"current_password": "password1", "new_password": "short", "confirm_password": "short"})
    c.post("/account/password", {"current_password": "password1", "new_password": "fresh12345", "confirm_password": "other12345"})
    assert client().post("/auth/sign-in", {"email": "b1@t.id", "password": "fresh12345"}).status_code == 401
    c.post("/account/password", {"current_password": "password1", "new_password": "fresh12345", "confirm_password": "fresh12345"})
    assert client().post("/auth/sign-in", {"email": "b1@t.id", "password": "fresh12345"}).status_code == 302
    assert client().post("/auth/sign-in", {"email": "b1@t.id", "password": "password1"}).status_code == 401


def test_deactivate_hides_store_and_login_reactivates(world, client):
    va = client().login("va@t.id")
    assert client().get(f"/food/{world.pa_id}").status_code == 200
    assert va.post("/account/deactivate", {"current_password": "wrong"}).headers["Location"].endswith("/account")
    assert db.session.get(User, world.va_id).is_active
    va.post("/account/deactivate", {"current_password": "password1"})
    db.session.expire_all()
    assert not db.session.get(User, world.va_id).is_active
    assert va.get("/vendor/dashboard").status_code == 302          # session no longer valid
    assert Product.query.get(world.pa_id).is_available is False     # cannot be bought
    assert "Bread A" not in client().get("/explore").get_data(as_text=True)
    client().login("va@t.id")                                       # signing in reactivates
    db.session.expire_all()
    assert db.session.get(User, world.va_id).is_active
    assert "Bread A" in client().get("/explore").get_data(as_text=True)


def test_delete_requires_consent_phrase_and_password(world, client):
    c = client().login("b1@t.id")
    for data in ({"current_password": "password1"},
                 {"current_password": "password1", "confirm_text": "DELETE"},
                 {"current_password": "password1", "consent": "1", "confirm_text": "wrong"},
                 {"current_password": "wrong", "consent": "1", "confirm_text": "DELETE"}):
        c.post("/account/delete", data)
        assert db.session.get(User, world.b1_id) is not None


def test_delete_buyer_removes_everything_and_restocks(world, client):
    b1 = client().login("b1@t.id")
    b1.post(f"/cart/add/{world.pa_id}", {"quantity": "2"})
    b1.post("/orders/create")
    assert Product.query.get(world.pa_id).stock_qty == 1
    b1.post("/account/delete", {"current_password": "password1", "consent": "1", "confirm_text": "delete"})
    db.session.expire_all()
    assert db.session.get(User, world.b1_id) is None
    assert Order.query.filter_by(buyer_id=world.b1_id).count() == 0
    assert Product.query.get(world.pa_id).stock_qty == 3            # stock returned
    assert client().post("/auth/sign-in", {"email": "b1@t.id", "password": "password1"}).status_code == 401


def test_delete_vendor_with_order_history_anonymises_store(world, client):
    b1 = client().login("b1@t.id")
    b1.post(f"/cart/add/{world.pa_id}", {"quantity": "1"})
    b1.post("/orders/create")
    va = client().login("va@t.id")
    va.post("/account/delete", {"current_password": "password1", "consent": "1", "confirm_text": "DELETE"})
    db.session.expire_all()
    assert db.session.get(User, world.va_id) is None
    m = db.session.get(Merchant, world.ma_id)
    assert m.owner_id is None and m.status == "rejected"
    assert Product.query.get(world.pa_id).is_available is False
    order = Order.query.filter_by(buyer_id=world.b1_id).one()
    assert order.status == "cancelled"                              # open reservation cancelled
    assert client().login("b1@t.id").get(f"/orders/{order.order_code}").status_code in (200, 404)


def test_delete_vendor_without_orders_removes_store(world, client):
    vb = client().login("vb@t.id")
    vb.post("/account/delete", {"current_password": "password1", "consent": "1", "confirm_text": "DELETE"})
    db.session.expire_all()
    assert db.session.get(Merchant, world.mb_id) is None and db.session.get(Product, world.pb_id) is None


def test_admin_cannot_self_delete_or_deactivate(world, client):
    ad = client().login("admin@t.id")
    ad.post("/account/delete", {"current_password": "password1", "consent": "1", "confirm_text": "DELETE"})
    ad.post("/account/deactivate", {"current_password": "password1"})
    assert db.session.get(User, world.admin_id).is_active


def test_settings_pages_render_for_every_role(world, client):
    for e in ("b1@t.id", "va@t.id", "vc@t.id", "admin@t.id"):
        assert client().login(e).get("/account").status_code == 200


def test_guest_ui_and_login_message(app):
    c = app.test_client()
    html = c.get("/explore").get_data(as_text=True)
    assert "Sign in" in html and 'id="guest-sheet"' in html and "data-guest-gate" in html
    assert "guest-strip" not in html
    r = c.get("/orders/latest-pass", follow_redirects=True)
    assert "Please sign in to continue." in r.get_data(as_text=True)
    up = c.get("/auth/sign-up?next=/reservation").get_data(as_text=True)
    assert 'name="next" value="/reservation"' in up


def test_role_specific_menus(client):
    admin = make_user("adm2@t.id", "admin")
    owner = make_user("own2@t.id", "vendor")
    make_merchant(owner=owner, status="approved")
    make_user("buy2@t.id", "buyer")
    db.session.commit()
    a = client(); a.login("adm2@t.id")
    for path in ("/admin/verifications", "/explore", "/account"):
        html = a.get(path).get_data(as_text=True)
        assert 'aria-label="Admin menu"' in html and "/admin/verifications" in html
        assert "/vendor/products/new" not in html and "/nearby" not in html
    v = client(); v.login("own2@t.id")
    for path in ("/vendor/dashboard", "/vendor/products/new", "/vendor/scanner", "/explore", "/account"):
        html = v.get(path).get_data(as_text=True)
        assert 'aria-label="Vendor menu"' in html and "/vendor/products/new" in html and "/vendor/scanner" in html
        assert "/admin/verifications" not in html
    b = client(); b.login("buy2@t.id")
    html = b.get("/explore").get_data(as_text=True)
    assert 'aria-label="Main navigation"' in html and "/vendor/products/new" not in html and "/admin/verifications" not in html
    assert b.get("/admin/verifications").status_code in (302, 403)
