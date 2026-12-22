"""Store approvals and password reset links."""
import secrets
from datetime import timedelta

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from clock import utcnow
from models import Merchant, PasswordReset, User, db
from routes import admin_required
from routes.auth import hash_token
from services import ServiceError, transition_merchant

admin_bp = Blueprint("admin", __name__)

STATUSES = ("pending", "approved", "rejected")
STATUS_AFTER = {"approve": "approved", "reject": "rejected", "reopen": "pending"}
RESET_LINK_MINUTES = 60


def _known_status(raw: str | None) -> str:
    status = (raw or "").strip().lower()
    return status if status in STATUSES else "pending"


@admin_bp.route("/admin/verifications")
@admin_required
def verifications():
    status = _known_status(request.args.get("status"))
    merchants = Merchant.query.filter_by(status=status).order_by(Merchant.created_at.desc()).all()
    return render_template(
        "admin/verifications.html",
        merchants=merchants,
        status_filter=status,
        counts={s: Merchant.query.filter_by(status=s).count() for s in STATUSES},
    )


@admin_bp.route("/admin/verifications/<int:merchant_id>/action", methods=["POST"])
@admin_required
def verify_action(merchant_id: int):
    back = redirect(
        url_for("admin.verifications", status=_known_status(request.form.get("return_status")))
    )
    new_status = STATUS_AFTER.get(request.form.get("action", "").strip().lower())
    if new_status is None:
        flash("Invalid verification action.", "error")
        return back
    try:
        merchant = transition_merchant(
            merchant_id, new_status, g.current_user.id, request.form.get("reason")
        )
    except ServiceError as error:
        flash(str(error), "error")
    else:
        flash(f"{merchant.business_name} is now {merchant.status}.", "success")
    return back


def _users_page(**extra):
    search = request.args.get("q", "").strip().lower()[:180]
    users = User.query.filter(User.role != "admin")
    if search:
        users = users.filter(
            db.or_(
                User.email.contains(search, autoescape=True),
                db.func.lower(User.name).contains(search, autoescape=True),
            )
        )
    return render_template(
        "admin/users.html",
        users=users.order_by(User.created_at.desc()).limit(50).all(),
        search_query=search,
        minutes=RESET_LINK_MINUTES,
        **extra,
    )


@admin_bp.route("/admin/users")
@admin_required
def users():
    return _users_page()


@admin_bp.route("/admin/users/<int:user_id>/reset-link", methods=["POST"])
@admin_required
def reset_link(user_id: int):
    user = db.get_or_404(User, user_id)
    if user.role == "admin":
        abort(404)  # admins use `flask create-admin`

    now = utcnow()
    token = secrets.token_urlsafe(32)
    PasswordReset.query.filter_by(user_id=user.id, used_at=None).update({"used_at": now})
    db.session.add(
        PasswordReset(
            user_id=user.id,
            token_hash=hash_token(token),
            created_by_id=g.current_user.id,
            expires_at=now + timedelta(minutes=RESET_LINK_MINUTES),
        )
    )
    db.session.commit()
    # The link cannot be shown again later, because only the hash is saved.
    link = url_for("auth.reset_password", token=token, _external=True)
    return _users_page(link=link, link_user=user)
