"""Sessions and access checks shared by all routes."""
from functools import wraps
from urllib.parse import urlsplit

from flask import flash, g, redirect, request, session, url_for

from models import Product, User, db
from utils import safe_next_url


def load_current_user() -> None:
    g.current_user = None
    user_id = session.get("user_id")
    if user_id is None:
        return
    user = db.session.get(User, user_id)
    if user is None or not user.is_active or session.get("ver", 0) != user.session_version:
        session.clear()
    else:
        g.current_user = user


def start_session(user: User) -> None:
    """Sign in with a new session. The bag a guest filled is kept."""
    cart = session.get("cart", {})
    session.clear()
    session.permanent = True
    session["user_id"] = user.id
    session["ver"] = user.session_version

    if cart and user.role != "admin":
        own_store = user.merchant.id if user.merchant else None
        products = Product.query.filter(Product.id.in_([int(pid) for pid in cart])).all()
        session["cart"] = {
            str(p.id): cart[str(p.id)] for p in products if p.merchant_id != own_store
        }


def _ask_to_sign_in():
    flash("Please sign in to continue.", "info")
    if request.method == "GET":
        next_url = request.full_path.rstrip("?")
    else:
        # A form address cannot be opened as a page. Go back to where the form was.
        came_from = urlsplit(request.referrer or "")
        next_url = safe_next_url(came_from.path) if came_from.netloc == request.host else ""
    return redirect(url_for("auth.sign_in", next=next_url or None))


def _refuse():
    flash("You do not have permission to access that page.", "error")
    return redirect(url_for("buyer.explore"))


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.current_user is None:
            return _ask_to_sign_in()
        return view(*args, **kwargs)

    return wrapped


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if g.current_user.role != "admin":
            return _refuse()
        return view(*args, **kwargs)

    return wrapped


def vendor_required(view):
    """For vendors with an approved store, which is put in g.merchant."""

    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if g.current_user.role != "vendor":
            return _refuse()
        merchant = g.current_user.merchant
        if merchant is None:
            flash("Register your store first to use the vendor dashboard.", "info")
            return redirect(url_for("vendor.register"))
        if not merchant.is_approved:
            return redirect(url_for("vendor.pending"))
        g.merchant = merchant
        return view(*args, **kwargs)

    return wrapped
