from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from models import User, db
from utils import email_error, password_error, safe_next_url

auth_bp = Blueprint("auth", __name__)

MIN_PASSWORD = 8
MAX_PASSWORD = 128  # cegah DoS lewat hashing password raksasa


def _redirect_for_role(user: User):
    if user.role == "admin":
        return redirect(url_for("admin.verifications"))
    if user.role == "vendor":
        if user.merchant and user.merchant.is_approved:
            return redirect(url_for("vendor.dashboard"))
        return redirect(url_for("vendor.pending"))
    return redirect(url_for("buyer.explore"))


def _login(user: User) -> None:
    session.clear()  # cegah session fixation
    session["user_id"] = user.id
    session.permanent = True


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
            error = "Email ini sudah terdaftar. Silakan masuk."
        if error:
            flash(error, "error")
            return render_template("auth/sign_up.html", email=email, name=request.form.get("name", ""), error=error, next_url=next_url), 400

        user = User(name=name, email=email, role="buyer")
        user.set_password(password)
        db.session.add(user)
        db.session.commit()

        _login(user)
        flash("Account created! Welcome to Last Bite.", "success")
        return redirect(next_url or url_for("buyer.explore"))

    return render_template("auth/sign_up.html", next_url=next_url)


@auth_bp.route("/partner")
def partner_portal():
    """Pilihan: daftar sebagai mitra baru, atau masuk ke akun mitra yang sudah ada."""
    if g.current_user is not None and g.current_user.role == "vendor":
        return _redirect_for_role(g.current_user)
    return render_template("auth/partner_portal.html")


@auth_bp.route("/auth/sign-in", methods=["GET", "POST"])
def sign_in():
    partner = (request.args.get("as") or request.form.get("as")) == "partner"
    if g.current_user is not None:
        return _redirect_for_role(g.current_user)

    next_url = safe_next_url(request.args.get("next") or request.form.get("next") or "")

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        user = User.query.filter_by(email=email[:180]).first() if len(password) <= MAX_PASSWORD else None
        if user is None or not user.check_password(password):
            flash("Email atau password salah.", "error")
            return render_template("auth/sign_in.html", email=email, next_url=next_url, partner=partner), 401

        reactivated = not user.is_active
        if reactivated:
            user.is_active = True
            db.session.commit()
        _login(user)
        if reactivated:
            flash("Selamat datang kembali! Akunmu sudah diaktifkan lagi.", "success")

        if partner and user.role == "buyer":
            flash("Akun ini terdaftar sebagai pembeli. Ajukan tokomu di sini untuk menjadi mitra.", "info")
            return redirect(url_for("vendor.register"))
        if partner and user.role == "vendor" and user.merchant and not user.merchant.is_approved:
            return redirect(url_for("vendor.pending"))
        return redirect(next_url) if next_url else _redirect_for_role(user)

    return render_template("auth/sign_in.html", next_url=next_url, partner=partner)


@auth_bp.route("/auth/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been signed out.", "info")
    return redirect(url_for("auth.welcome"))
