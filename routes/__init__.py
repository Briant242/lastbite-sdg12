from functools import wraps
from flask import flash, g, redirect, request, session, url_for
from models import User


def load_current_user():
    user_id = session.get("user_id")
    if user_id is None:
        g.current_user = None
    else:
        g.current_user = User.query.get(user_id)


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.current_user is None:
            flash("Please sign in to continue.", "info")
            return redirect(url_for("auth.sign_in", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def role_required(*roles):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if g.current_user is None:
                flash("Please sign in to continue.", "info")
                return redirect(url_for("auth.sign_in", next=request.path))
            if g.current_user.role not in roles:
                flash("You do not have permission to access that page.", "error")
                return redirect(url_for("buyer.explore"))
            return view(*args, **kwargs)
        return wrapped
    return decorator
