from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from models import User, db

auth_bp = Blueprint("auth", __name__)


def _redirect_for_role(user: User):
    if user.role == "admin":
        return redirect(url_for("admin.verifications"))
    if user.role == "vendor":
        if user.merchant and user.merchant.status == "approved":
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

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        name = request.form.get("name", "").strip() or email.split("@")[0].replace(".", " ").title()

        if not email or not password:
            flash("Email and password are required.", "error")
            return render_template("auth/sign_up.html", email=email), 400
        if len(password) < 6:
            flash("Password must be at least 6 characters.", "error")
            return render_template("auth/sign_up.html", email=email), 400
        if User.query.filter_by(email=email).first():
            flash("An account with this email already exists.", "error")
            return render_template("auth/sign_up.html", email=email), 400

        user = User(name=name, email=email, role="buyer")
        user.set_password(password)
        db.session.add(user)
        db.session.commit()

        session["user_id"] = user.id
        flash("Account created! Welcome to Last Bite.", "success")
        return redirect(url_for("buyer.explore"))

    return render_template("auth/sign_up.html")


@auth_bp.route("/auth/sign-in", methods=["GET", "POST"])
def sign_in():
    if g.current_user is not None:
        return _redirect_for_role(g.current_user)

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        next_url = request.args.get("next") or request.form.get("next") or ""

        user = User.query.filter_by(email=email).first()
        if user is None or not user.check_password(password):
            flash("Invalid email or password.", "error")
            return render_template("auth/sign_in.html", email=email, next_url=next_url), 401

        session["user_id"] = user.id
        if next_url and next_url.startswith("/"):
            return redirect(next_url)
        return _redirect_for_role(user)

    return render_template("auth/sign_in.html", next_url=request.args.get("next", ""))


@auth_bp.route("/auth/logout", methods=["GET", "POST"])
def logout():
    session.clear()
    flash("You have been signed out.", "info")
    return redirect(url_for("auth.welcome"))
