from flask import Blueprint, abort, make_response, request
from models import Product, db

media_bp = Blueprint("media", __name__)


@media_bp.route("/media/product/<int:product_id>/<hash>.webp")
def product_image(product_id: int, hash: str):
    """Vendor uploads (stored in the database so they survive redeploys). The hash in the URL allows long caching."""
    product = db.session.get(Product, product_id)
    if product is None or not product.image_data or product.image_hash != hash:
        abort(404)
    resp = make_response(product.image_data)
    resp.headers["Content-Type"] = "image/webp"
    resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp
