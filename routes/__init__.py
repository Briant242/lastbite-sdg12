from functools import wraps
from flask import flash, g, redirect, request, session, url_for
from models import User, db


def load_current_user():
    user_id = session.get("user_id")
    g.current_user = db.session.get(User, user_id) if user_id is not None else None
    if g.current_user is not None and not g.current_user.is_active:
        g.current_user = None  # akun dinonaktifkan: sesi tidak berlaku
    if user_id is not None and g.current_user is None:
        session.clear()  # akun sudah dihapus / dinonaktifkan


def _to_sign_in():
    flash("Silakan masuk terlebih dahulu untuk melanjutkan.", "info")
    return redirect(url_for("auth.sign_in", next=request.full_path.rstrip("?")))


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.current_user is None:
            return _to_sign_in()
        return view(*args, **kwargs)
    return wrapped


def role_required(*roles):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if g.current_user is None:
                return _to_sign_in()
            if g.current_user.role not in roles:
                flash("You do not have permission to access that page.", "error")
                return redirect(url_for("buyer.explore"))
            return view(*args, **kwargs)
        return wrapped
    return decorator


def vendor_required(view):
    """Vendor dengan toko berstatus APPROVED. `g.merchant` = toko milik user (tidak ada fallback ke toko lain)."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.current_user is None:
            return _to_sign_in()
        if g.current_user.role != "vendor":
            flash("You do not have permission to access that page.", "error")
            return redirect(url_for("buyer.explore"))
        merchant = g.current_user.merchant
        if merchant is None:
            flash("Register your store first to access the vendor dashboard.", "info")
            return redirect(url_for("vendor.register"))
        if not merchant.is_approved:
            return redirect(url_for("vendor.pending"))
        g.merchant = merchant
        return view(*args, **kwargs)
    return wrapped
