"""Account settings: name, email, password, deactivate and permanent delete."""
from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from models import User, db
from routes import login_required, start_session
from services import deactivate_account, delete_account
from utils import email_error, password_error

account_bp = Blueprint("account", __name__)

DELETE_PHRASE = "DELETE"


def _verify_password() -> bool:
    """Sensitive actions require the current password."""
    pw = request.form.get("current_password", "")
    if len(pw) > 128 or not g.current_user.check_password(pw):
        flash("Your current password is incorrect.", "error")
        return False
    return True


def _back():
    return redirect(url_for("account.settings"))


@account_bp.route("/account")
@login_required
def settings():
    return render_template("account/settings.html", user=g.current_user, delete_phrase=DELETE_PHRASE)


@account_bp.route("/account/name", methods=["POST"])
@login_required
def change_name():
    name = " ".join(request.form.get("name", "").split())[:120]
    if len(name) < 2:
        flash("Enter a name of at least 2 characters.", "error")
        return _back()
    g.current_user.name = name
    db.session.commit()
    flash("Name updated.", "success")
    return _back()


@account_bp.route("/account/email", methods=["POST"])
@login_required
def change_email():
    new_email = request.form.get("new_email", "").strip().lower()
    err = email_error(new_email)
    if err:
        flash(err, "error")
        return _back()
    if not _verify_password():
        return _back()
    if new_email == g.current_user.email:
        flash("That is already your email.", "info")
        return _back()
    if User.query.filter(User.email == new_email, User.id != g.current_user.id).first():
        flash("Another account already uses that email.", "error")
        return _back()
    g.current_user.email = new_email
    if g.current_user.merchant is not None:
        g.current_user.merchant.business_email = new_email
    db.session.commit()
    flash("Email changed. Use the new one to sign in.", "success")
    return _back()


@account_bp.route("/account/password", methods=["POST"])
@login_required
def change_password():
    new_pw = request.form.get("new_password", "")
    confirm = request.form.get("confirm_password", "")
    if not _verify_password():
        return _back()
    err = password_error(new_pw)
    if err:
        flash(err, "error")
    elif new_pw != confirm:
        flash("The passwords do not match.", "error")
    elif g.current_user.check_password(new_pw):
        flash("Choose a password that differs from the current one.", "error")
    else:
        user = g.current_user
        user.set_password(new_pw)
        user.session_version += 1  # sign out other devices
        db.session.commit()
        start_session(user)
        flash("Password changed. Other devices were signed out.", "success")
    return _back()


@account_bp.route("/account/deactivate", methods=["POST"])
@login_required
def deactivate():
    if g.current_user.role == "admin":
        flash("Admin accounts cannot be deactivated.", "error")
        return _back()
    if not _verify_password():
        return _back()
    deactivate_account(g.current_user)
    session.clear()
    flash("Account deactivated. Sign in any time to reactivate it.", "info")
    return redirect(url_for("auth.welcome"))


@account_bp.route("/account/delete", methods=["POST"])
@login_required
def delete():
    user = g.current_user
    if user.role == "admin":
        flash("Admin accounts cannot be deleted here.", "error")
        return _back()
    if request.form.get("confirm_text", "").strip().upper() != DELETE_PHRASE or not request.form.get("consent"):
        flash(f"Tick the consent box and type {DELETE_PHRASE} to delete your account.", "error")
        return _back()
    if not _verify_password():
        return _back()
    delete_account(user)
    session.clear()
    flash("Your account was permanently deleted.", "success")
    return redirect(url_for("auth.welcome"))
