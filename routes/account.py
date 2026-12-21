"""Pengaturan akun: ubah nama / email / password, nonaktifkan, dan hapus permanen."""
from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from models import User, db
from routes import login_required
from services import delete_account
from utils import email_error, password_error

account_bp = Blueprint("account", __name__)

DELETE_PHRASE = "HAPUS"


def _verify_password() -> bool:
    """Konfirmasi identitas: password saat ini wajib benar untuk aksi sensitif."""
    pw = request.form.get("current_password", "")
    if len(pw) > 128 or not g.current_user.check_password(pw):
        flash("Password saat ini salah.", "error")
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
        flash("Nama minimal 2 karakter.", "error")
        return _back()
    g.current_user.name = name
    db.session.commit()
    flash("Nama diperbarui.", "success")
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
        flash("Itu sudah menjadi email akunmu.", "info")
        return _back()
    if User.query.filter(User.email == new_email, User.id != g.current_user.id).first():
        flash("Email itu sudah dipakai akun lain.", "error")
        return _back()
    g.current_user.email = new_email
    db.session.commit()
    flash("Email berhasil diganti. Gunakan email baru saat masuk.", "success")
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
        flash("Konfirmasi password tidak sama.", "error")
    elif g.current_user.check_password(new_pw):
        flash("Password baru harus berbeda dari yang lama.", "error")
    else:
        g.current_user.set_password(new_pw)
        db.session.commit()
        flash("Password berhasil diganti.", "success")
    return _back()


@account_bp.route("/account/deactivate", methods=["POST"])
@login_required
def deactivate():
    if g.current_user.role == "admin":
        flash("Akun admin tidak bisa dinonaktifkan.", "error")
        return _back()
    if not _verify_password():
        return _back()
    g.current_user.is_active = False
    db.session.commit()
    session.clear()
    flash("Akunmu dinonaktifkan. Masuk lagi kapan saja untuk mengaktifkannya kembali.", "info")
    return redirect(url_for("auth.welcome"))


@account_bp.route("/account/delete", methods=["POST"])
@login_required
def delete():
    user = g.current_user
    if user.role == "admin":
        flash("Akun admin tidak bisa dihapus lewat halaman ini.", "error")
        return _back()
    if request.form.get("confirm_text", "").strip().upper() != DELETE_PHRASE or not request.form.get("consent"):
        flash(f"Centang persetujuan dan ketik {DELETE_PHRASE} untuk menghapus akun.", "error")
        return _back()
    if not _verify_password():
        return _back()
    delete_account(user)
    session.clear()
    flash("Akunmu telah dihapus permanen.", "success")
    return redirect(url_for("auth.welcome"))
