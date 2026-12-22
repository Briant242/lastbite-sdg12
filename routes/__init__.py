from functools import wraps

from flask import flash, g, redirect, request, session, url_for

from models import Product, User, db


def load_current_user():
    user_id = session.get("user_id")
    user = db.session.get(User, user_id) if user_id is not None else None
    if user is not None and (not user.is_active or session.get("ver", 0) != user.session_version):
        user = None  # deactivated, or the password changed on another device
    g.current_user = user
    if user_id is not None and user is None:
        session.clear()


def start_session(user: User) -> None:
    """Sign in with a fresh session (prevents fixation) while keeping the guest's bag."""
    cart = session.get("cart") or {}
    session.clear()
    session["user_id"] = user.id
    session["ver"] = user.session_version
    session.permanent = True
    if user.role == "admin":
        return
    own = user.merchant.id if user.merchant else None
    kept = {}
    for pid, qty in cart.items():
        product = db.session.get(Product, int(pid)) if str(pid).isdigit() else None
        if product is not None and product.merchant_id != own:
            kept[pid] = qty
    if kept:
        session["cart"] = kept


def _to_sign_in():
    flash("Please sign in to continue.", "info")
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
    """Vendor with an APPROVED store. `g.merchant` is the user's own store, never a fallback."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.current_user is None:
            return _to_sign_in()
        if g.current_user.role != "vendor":
            flash("You do not have permission to access that page.", "error")
            return redirect(url_for("buyer.explore"))
        merchant = g.current_user.merchant
        if merchant is None:
            flash("Register your store first to use the vendor dashboard.", "info")
            return redirect(url_for("vendor.register"))
        if not merchant.is_approved:
            return redirect(url_for("vendor.pending"))
        g.merchant = merchant
        return view(*args, **kwargs)
    return wrapped
