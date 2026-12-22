from models import Merchant, db


def status(mid):
    db.session.expire_all()
    return db.session.get(Merchant, mid).status


def act(admin, mid, action, **extra):
    return admin.post(f"/admin/verifications/{mid}/action", {"action": action, **extra})


def test_rejected_cannot_be_approved_directly(world, client):
    admin = client().login("admin@t.id")
    assert act(admin, world.mc_id, "reject", reason="Missing documents").status_code == 302
    assert status(world.mc_id) == "rejected"

    r = act(admin, world.mc_id, "approve")  # the originally reported bug
    assert r.status_code == 302
    assert status(world.mc_id) == "rejected"


def test_approved_cannot_be_rejected_directly(world, client):
    admin = client().login("admin@t.id")
    act(admin, world.mc_id, "approve")
    act(admin, world.mc_id, "reject", reason="x")
    assert status(world.mc_id) == "approved"


def test_reopen_then_decide(world, client):
    admin = client().login("admin@t.id")
    act(admin, world.mc_id, "reject", reason="Foto buram")
    act(admin, world.mc_id, "reopen")
    assert status(world.mc_id) == "pending"
    act(admin, world.mc_id, "approve")
    assert status(world.mc_id) == "approved"


def test_reject_requires_reason_and_audit_trail(world, client):
    admin = client().login("admin@t.id")
    act(admin, world.mc_id, "reject")
    assert status(world.mc_id) == "pending"
    act(admin, world.mc_id, "reject", reason="Alamat palsu")
    m = db.session.get(Merchant, world.mc_id)
    db.session.refresh(m)
    assert m.status == "rejected" and m.rejection_reason == "Alamat palsu"
    assert m.reviewed_by_id == world.admin_id and m.reviewed_at is not None


def test_unknown_action_and_non_admin(world, client):
    admin = client().login("admin@t.id")
    act(admin, world.mc_id, "deleted")
    assert status(world.mc_id) == "pending"
    buyer = client().login("b1@t.id")
    act(buyer, world.mc_id, "approve")
    assert status(world.mc_id) == "pending"


def test_csrf_required(world, client):
    admin = client().login("admin@t.id")
    r = admin.post(f"/admin/verifications/{world.mc_id}/action", {"action": "approve"}, csrf=False)
    assert r.status_code == 400
    assert status(world.mc_id) == "pending"


def test_ui_shows_buttons_only_for_valid_actions(world, client):
    admin = client().login("admin@t.id")
    act(admin, world.mc_id, "reject", reason="x")
    html = admin.get("/admin/verifications?status=rejected").get_data(as_text=True)
    assert 'value="approve"' not in html and 'value="reopen"' in html
    html = admin.get("/admin/verifications?status=pending").get_data(as_text=True)
    assert 'value="approve"' not in html or "Store C" not in html  # C is already rejected


def test_reject_revokes_everything_for_that_merchant(world, client):
    admin = client().login("admin@t.id")
    act(admin, world.ma_id, "reopen")  # approved -> pending (revoke)
    act(admin, world.ma_id, "reject", reason="Pelanggaran")
    buyer = client().login("b1@t.id")
    assert buyer.get(f"/food/{world.pa_id}").status_code == 404
    buyer.post(f"/cart/add/{world.pa_id}", {"quantity": 1})
    assert buyer.post("/orders/create").status_code == 302
    vendor = client().login("va@t.id")
    assert vendor.get("/vendor/products/new").status_code == 302
    assert vendor.get("/vendor/dashboard").status_code == 302
    assert vendor.post_json(f"/vendor/products/{world.pa_id}/stock", {"delta": 1}).status_code == 302
