import secrets
from datetime import timedelta

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from clock import utcnow
from models import Merchant, PasswordReset, User, db
from routes import role_required
from routes.auth import token_hash
from services import ServiceError, transition_merchant

admin_bp = Blueprint("admin", __name__)

TABS = ("pending", "approved", "rejected")
ACTIONS = {"approve": "approved", "reject": "rejected", "reopen": "pending"}  # form action -> new status
RESET_LINK_MINUTES = 60


@admin_bp.route("/admin/verifications")
@role_required("admin")
def verifications():
    status_filter = request.args.get("status", "pending").strip().lower()
    if status_filter not in TABS:
        status_filter = "pending"
    merchants = Merchant.query.filter_by(status=status_filter).order_by(Merchant.created_at.desc()).all()
    counts = {s: Merchant.query.filter_by(status=s).count() for s in TABS}
    return render_template("admin/verifications.html", merchants=merchants, status_filter=status_filter,
                           counts=counts)


@admin_bp.route("/admin/verifications/<int:merchant_id>/action", methods=["POST"])
@role_required("admin")
def verify_action(merchant_id: int):
    return_status = request.form.get("return_status", "pending")
    if return_status not in TABS:
        return_status = "pending"
    target = ACTIONS.get(request.form.get("action", "").strip().lower())
    if target is None:
        flash("Invalid verification action.", "error")
        return redirect(url_for("admin.verifications", status=return_status))
    try:
        merchant = transition_merchant(merchant_id, target, admin_id=g.current_user.id,
                                       reason=request.form.get("reason"))
    except ServiceError as exc:
        flash(str(exc), "error")
    else:
        flash(f"{merchant.business_name} is now {merchant.status}.", "success")
    return redirect(url_for("admin.verifications", status=return_status))


def _users_page(**extra):
    query_text = request.args.get("q", "").strip().lower()[:180]
    q = User.query.filter(User.role != "admin")
    if query_text:
        q = q.filter(db.or_(User.email.contains(query_text, autoescape=True),
                            db.func.lower(User.name).contains(query_text, autoescape=True)))
    return render_template("admin/users.html", users=q.order_by(User.created_at.desc()).limit(50).all(),
                           search_query=query_text, minutes=RESET_LINK_MINUTES, **extra)


@admin_bp.route("/admin/users")
@role_required("admin")
def users():
    return _users_page()


@admin_bp.route("/admin/users/<int:user_id>/reset-link", methods=["POST"])
@role_required("admin")
def reset_link(user_id: int):
    user = db.get_or_404(User, user_id)
    if user.role == "admin":
        abort(404)  # admins reset passwords with `flask create-admin`
    token = secrets.token_urlsafe(32)
    PasswordReset.query.filter_by(user_id=user.id, used_at=None).update({"used_at": utcnow()})
    db.session.add(PasswordReset(user_id=user.id, token_hash=token_hash(token), created_by_id=g.current_user.id,
                                 expires_at=utcnow() + timedelta(minutes=RESET_LINK_MINUTES)))
    db.session.commit()
    link = url_for("auth.reset_password", token=token, _external=True)
    return _users_page(link=link, link_user=user)  # shown once; only the hash is stored
