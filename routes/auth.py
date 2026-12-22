import hashlib

from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for

import ratelimit
from clock import as_utc, utcnow
from models import PasswordReset, User, db
from routes import start_session
from utils import email_error, password_error, safe_next_url

auth_bp = Blueprint("auth", __name__)

MIN_PASSWORD = 8
MAX_PASSWORD = 128  # avoid denial of service through huge password hashing


def _redirect_for_role(user: User):
    if user.role == "admin":
        return redirect(url_for("admin.verifications"))
    if user.role == "vendor":
        if user.merchant and user.merchant.is_approved:
            return redirect(url_for("vendor.dashboard"))
        return redirect(url_for("vendor.pending"))
    return redirect(url_for("buyer.explore"))


@auth_bp.route("/")
def welcome():
    return render_template("welcome.html")


@auth_bp.route("/auth/sign-up", methods=["GET", "POST"])
def sign_up():
    if g.current_user is not None:
        return _redirect_for_role(g.current_user)

    next_url = safe_next_url(request.args.get("next") or request.form.get("next") or "")
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        name = request.form.get("name", "").strip()[:120] or email.split("@")[0].replace(".", " ").title()

        error = email_error(email) or password_error(password, MIN_PASSWORD, MAX_PASSWORD)
        if not error and User.query.filter_by(email=email).first():
            error = "That email is already registered. Please sign in."
        if error:
            return render_template("auth/sign_up.html", email=email, name=request.form.get("name", ""),
                                   error=error, next_url=next_url), 400

        user = User(name=name, email=email, role="buyer")
        user.set_password(password)
        db.session.add(user)
        db.session.commit()

        start_session(user)
        flash("Account created. Welcome to Last Bite.", "success")
        return redirect(next_url or url_for("buyer.explore"))

    return render_template("auth/sign_up.html", next_url=next_url)


@auth_bp.route("/partner")
def partner_portal():
    """Choose between registering a new store and signing in to an existing vendor account."""
    if g.current_user is not None and g.current_user.role == "vendor":
        return _redirect_for_role(g.current_user)
    return render_template("auth/partner_portal.html")


@auth_bp.route("/auth/sign-in", methods=["GET", "POST"])
def sign_in():
    partner = (request.args.get("as") or request.form.get("as")) == "partner"
    if g.current_user is not None:
        return _redirect_for_role(g.current_user)

    next_url = safe_next_url(request.args.get("next") or request.form.get("next") or "")

    def page(email, error, status):
        return render_template("auth/sign_in.html", email=email, next_url=next_url, partner=partner,
                               error=error), status

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()[:180]
        password = request.form.get("password", "")

        if ratelimit.is_blocked(email):
            return page(email, "Too many failed attempts. Wait 15 minutes, then try again.", 429)
        user = User.query.filter_by(email=email).first() if len(password) <= MAX_PASSWORD else None
        if user is None or not user.check_password(password):
            ratelimit.record_failure(email)
            return page(email, "Incorrect email or password.", 401)
        ratelimit.clear(email)

        reactivated = not user.is_active
        if reactivated:
            user.is_active = True
            db.session.commit()
        start_session(user)
        if reactivated:
            flash("Welcome back. Your account is active again.", "success")

        if partner and user.role == "buyer":
            flash("This is a buyer account. Apply with your store here to become a vendor.", "info")
            return redirect(url_for("vendor.register"))
        if partner and user.role == "vendor" and user.merchant and not user.merchant.is_approved:
            return redirect(url_for("vendor.pending"))
        return redirect(next_url) if next_url else _redirect_for_role(user)

    return render_template("auth/sign_in.html", next_url=next_url, partner=partner)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@auth_bp.route("/auth/reset/<token>", methods=["GET", "POST"])
def reset_password(token: str):
    """Target of the one-time link an admin creates."""
    reset = PasswordReset.query.filter_by(token_hash=token_hash(token)).first()
    if reset is None or reset.used_at is not None or as_utc(reset.expires_at) < utcnow():
        return render_template("auth/reset_password.html", invalid=True), 410

    error = None
    if request.method == "POST":
        password = request.form.get("new_password", "")
        error = password_error(password, MIN_PASSWORD, MAX_PASSWORD) or (
            None if password == request.form.get("confirm_password", "") else "The passwords do not match.")
        if not error:
            user = reset.user
            user.set_password(password)
            user.session_version += 1  # sign out every device
            PasswordReset.query.filter_by(user_id=user.id, used_at=None).update({"used_at": utcnow()})
            db.session.commit()
            ratelimit.clear(user.email)
            session.clear()
            flash("Password changed. Sign in with your new password.", "success")
            return redirect(url_for("auth.sign_in"))

    return render_template("auth/reset_password.html", error=error, token=token), 400 if error else 200


@auth_bp.route("/auth/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been signed out.", "info")
    return redirect(url_for("auth.welcome"))
