from flask import Blueprint, Response, abort

from models import Product, db

media_bp = Blueprint("media", __name__)


@media_bp.route("/media/product/<int:product_id>/<digest>.webp")
def product_image(product_id: int, digest: str):
    """A photo uploaded by a vendor.

    Photos live in the database because Render's disk is wiped on every deploy. A new photo gets a
    new address, so browsers can keep the old one forever.
    """
    product = db.session.get(Product, product_id)
    if product is None or product.image_hash != digest or not product.image_data:
        abort(404)
    return Response(
        product.image_data,
        mimetype="image/webp",
        headers={"Cache-Control": "public, max-age=31536000, immutable"},
    )
