from flask import Blueprint, flash, g, redirect, render_template, request, url_for
from models import Merchant
from routes import role_required
from services import ServiceError, transition_merchant

admin_bp = Blueprint("admin", __name__)

TABS = ("pending", "approved", "rejected")
# nama tombol di form -> status tujuan
ACTIONS = {"approve": "approved", "reject": "rejected", "reopen": "pending"}


@admin_bp.route("/admin/verifications")
@role_required("admin")
def verifications():
    status_filter = request.args.get("status", "pending").strip().lower()
    if status_filter not in TABS:
        status_filter = "pending"

    merchants = (
        Merchant.query.filter_by(status=status_filter).order_by(Merchant.created_at.desc()).all()
    )
    counts = {s: Merchant.query.filter_by(status=s).count() for s in TABS}
    return render_template(
        "admin/verifications.html", merchants=merchants, status_filter=status_filter, counts=counts
    )


@admin_bp.route("/admin/verifications/<int:merchant_id>/action", methods=["POST"])
@role_required("admin")
def verify_action(merchant_id: int):
    return_status = request.form.get("return_status", "pending")
    if return_status not in TABS:
        return_status = "pending"
    target = ACTIONS.get(request.form.get("action", "").strip().lower())
    if target is None:
        flash("Invalid verification action.", "error")
        return redirect(url_for("admin.verifications", status=return_status))

    try:
        merchant = transition_merchant(
            merchant_id, target, admin_id=g.current_user.id, reason=request.form.get("reason")
        )
    except ServiceError as exc:
        flash(str(exc), "error")
    else:
        flash(f"{merchant.business_name} → {merchant.status}.", "success")
    return redirect(url_for("admin.verifications", status=return_status))
