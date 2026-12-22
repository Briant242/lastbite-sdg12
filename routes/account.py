"""Account settings. Anything sensitive asks for the current password."""
from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from sqlalchemy.exc import IntegrityError

import ratelimit
from models import db
from routes import login_required, start_session
from services import deactivate_account, delete_account
from utils import MAX_PASSWORD, clean_text, email_error, new_password_error

account_bp = Blueprint("account", __name__)

DELETE_PHRASE = "DELETE"


def _settings_with(message: str, category: str = "error"):
    flash(message, category)
    return redirect(url_for("account.settings"))


def _password_problem() -> str | None:
    user = g.current_user
    password = request.form.get("current_password", "")
    if ratelimit.is_blocked(user.email):
        return "Too many failed attempts. Wait 15 minutes, then try again."
    if len(password) > MAX_PASSWORD or not user.check_password(password):
        ratelimit.record_failure(user.email)
        return "Your current password is incorrect."
    ratelimit.clear(user.email)
    return None


@account_bp.route("/account")
@login_required
def settings():
    return render_template(
        "account/settings.html", user=g.current_user, delete_phrase=DELETE_PHRASE
    )


@account_bp.route("/account/name", methods=["POST"])
@login_required
def change_name():
    name = clean_text(request.form.get("name"), 120)
    if len(name) < 2:
        return _settings_with("Enter a name of at least 2 characters.")
    g.current_user.name = name
    db.session.commit()
    return _settings_with("Name updated.", "success")


@account_bp.route("/account/email", methods=["POST"])
@login_required
def change_email():
    user = g.current_user
    email = request.form.get("new_email", "").strip().lower()
    error = email_error(email) or _password_problem()
    if error:
        return _settings_with(error)
    if email == user.email:
        return _settings_with("That is already your email.", "info")

    if user.merchant is not None:
        user.merchant.business_email = email
    user.email = email
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return _settings_with("Another account already uses that email.")
    return _settings_with("Email changed. Use the new one to sign in.", "success")


@account_bp.route("/account/password", methods=["POST"])
@login_required
def change_password():
    user = g.current_user
    password = request.form.get("new_password", "")
    error = _password_problem() or new_password_error(
        password, request.form.get("confirm_password", "")
    )
    if error:
        return _settings_with(error)
    if user.check_password(password):
        return _settings_with("Choose a password that differs from the current one.")

    user.set_password(password)
    user.session_version += 1
    db.session.commit()
    start_session(user)  # keep this device signed in
    return _settings_with("Password changed. Other devices were signed out.", "success")


@account_bp.route("/account/deactivate", methods=["POST"])
@login_required
def deactivate():
    if g.current_user.role == "admin":
        return _settings_with("Admin accounts cannot be deactivated.")
    error = _password_problem()
    if error:
        return _settings_with(error)
    deactivate_account(g.current_user)
    session.clear()
    flash("Account deactivated. Sign in any time to reactivate it.", "info")
    return redirect(url_for("auth.welcome"))


@account_bp.route("/account/delete", methods=["POST"])
@login_required
def delete():
    if g.current_user.role == "admin":
        return _settings_with("Admin accounts cannot be deleted here.")
    typed = request.form.get("confirm_text", "").strip().upper()
    if typed != DELETE_PHRASE or not request.form.get("consent"):
        return _settings_with(
            f"Tick the consent box and type {DELETE_PHRASE} to delete your account."
        )
    error = _password_problem()
    if error:
        return _settings_with(error)
    delete_account(g.current_user)
    session.clear()
    flash("Your account was permanently deleted.", "success")
    return redirect(url_for("auth.welcome"))
