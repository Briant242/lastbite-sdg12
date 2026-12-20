from flask import Blueprint, flash, redirect, render_template, request, url_for
from models import Merchant, db
from routes import role_required

admin_bp = Blueprint("admin", __name__)


@admin_bp.route("/admin/verifications")
@role_required("admin")
def verifications():
    status_filter = request.args.get("status", "pending").strip().lower()
    if status_filter == "all":
        merchants = Merchant.query.order_by(Merchant.created_at.desc()).all()
    else:
        merchants = (
            Merchant.query.filter_by(status=status_filter)
            .order_by(Merchant.created_at.desc())
            .all()
        )

    counts = {
        "pending": Merchant.query.filter_by(status="pending").count(),
        "approved": Merchant.query.filter_by(status="approved").count(),
        "rejected": Merchant.query.filter_by(status="rejected").count(),
    }
    return render_template(
        "admin/verifications.html",
        merchants=merchants,
        status_filter=status_filter,
        counts=counts,
    )


@admin_bp.route("/admin/verifications/<int:merchant_id>/action", methods=["POST"])
@role_required("admin")
def verify_action(merchant_id: int):
    merchant = Merchant.query.get_or_404(merchant_id)
    action = request.form.get("action", "").strip().lower()
    if action not in ("approved", "rejected", "pending"):
        flash("Invalid verification action.", "error")
        return redirect(url_for("admin.verifications"))

    merchant.status = action
    db.session.commit()
    flash(f"{merchant.business_name} marked as {action}.", "success")
    return redirect(url_for("admin.verifications", status=request.form.get("return_status", "pending")))
