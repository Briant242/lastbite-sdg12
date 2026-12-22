"""Welcome page, sign-up, sign-in and password reset."""
import hashlib

from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from sqlalchemy.exc import IntegrityError

import ratelimit
from clock import utcnow
from models import PasswordReset, User, db
from routes import start_session
from utils import (
    MAX_PASSWORD,
    clean_text,
    email_error,
    new_password_error,
    password_error,
    safe_next_url,
)

auth_bp = Blueprint("auth", __name__)


def _home_for(user: User) -> str:
    if user.role == "admin":
        return url_for("admin.verifications")
    if user.role == "vendor":
        approved = user.merchant is not None and user.merchant.is_approved
        return url_for("vendor.dashboard" if approved else "vendor.pending")
    return url_for("buyer.explore")


def _next_url() -> str:
    return safe_next_url(request.args.get("next") or request.form.get("next"))


@auth_bp.route("/")
def welcome():
    return render_template("welcome.html")


@auth_bp.route("/auth/sign-up", methods=["GET", "POST"])
def sign_up():
    if g.current_user is not None:
        return redirect(_home_for(g.current_user))
    if request.method == "GET":
        return render_template("auth/sign_up.html", next_url=_next_url())

    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    name = clean_text(request.form.get("name"), 120)

    error = email_error(email) or password_error(password)
    if error is None:
        user = User(name=name or email.split("@")[0].replace(".", " ").title(), email=email)
        user.set_password(password)
        db.session.add(user)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            error = "That email is already registered. Please sign in."
    if error:
        page = render_template(
            "auth/sign_up.html", email=email, name=name, error=error, next_url=_next_url()
        )
        return page, 400

    start_session(user)
    flash("Account created. Welcome to Last Bite.", "success")
    return redirect(_next_url() or url_for("buyer.explore"))


@auth_bp.route("/partner")
def partner_portal():
    if g.current_user is not None and g.current_user.role == "vendor":
        return redirect(_home_for(g.current_user))
    return render_template("auth/partner_portal.html")


@auth_bp.route("/auth/sign-in", methods=["GET", "POST"])
def sign_in():
    if g.current_user is not None:
        return redirect(_home_for(g.current_user))

    partner = (request.args.get("as") or request.form.get("as")) == "partner"
    email = request.form.get("email", "").strip().lower()[:180]
    error, status = None, 200

    if request.method == "POST":
        password = request.form.get("password", "")
        if ratelimit.is_blocked(email):
            error, status = "Too many failed attempts. Wait 15 minutes, then try again.", 429
        else:
            user = User.query.filter_by(email=email).first()
            if user and len(password) <= MAX_PASSWORD and user.check_password(password):
                return _signed_in(user, partner)
            ratelimit.record_failure(email)
            error, status = "Incorrect email or password.", 401

    page = render_template(
        "auth/sign_in.html", email=email, next_url=_next_url(), partner=partner, error=error
    )
    return page, status


def _signed_in(user: User, partner: bool):
    ratelimit.clear(user.email)
    welcome_back = not user.is_active
    if welcome_back:
        user.is_active = True
        db.session.commit()
    start_session(user)
    if welcome_back:
        flash("Welcome back. Your account is active again.", "success")

    if partner and user.role == "buyer":
        flash("This is a buyer account. Apply with your store here to become a vendor.", "info")
        return redirect(url_for("vendor.register"))
    if partner and user.role == "vendor":
        return redirect(_home_for(user))
    return redirect(_next_url() or _home_for(user))


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@auth_bp.route("/auth/reset/<token>", methods=["GET", "POST"])
def reset_password(token: str):
    """Opened from the one-time link an admin sends."""
    reset = PasswordReset.query.filter_by(token_hash=hash_token(token), used_at=None).first()
    if reset is None or reset.expires_at < utcnow():
        return render_template("auth/reset_password.html", invalid=True), 410
    if request.method == "GET":
        return render_template("auth/reset_password.html", token=token)

    password = request.form.get("new_password", "")
    error = new_password_error(password, request.form.get("confirm_password", ""))
    if error:
        return render_template("auth/reset_password.html", token=token, error=error), 400

    user = reset.user
    user.set_password(password)
    user.session_version += 1
    PasswordReset.query.filter_by(user_id=user.id, used_at=None).update({"used_at": utcnow()})
    db.session.commit()
    ratelimit.clear(user.email)
    session.clear()
    flash("Password changed. Sign in with your new password.", "success")
    return redirect(url_for("auth.sign_in"))


@auth_bp.route("/auth/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been signed out.", "info")
    return redirect(url_for("auth.welcome"))
