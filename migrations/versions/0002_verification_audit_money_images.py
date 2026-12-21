"""audit verifikasi merchant, harga ke Rupiah penuh, foto di DB, cancelled_at, index

Revision ID: 0002
Revises: 0001
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

# path gambar lama (PNG berat) -> gambar baru (WebP ringan)
OLD_TO_NEW_IMAGE = {
    "images/buyer-explore-home/image_1.png": "images/products/croissant.webp",
    "images/buyer-explore-home/image_2.png": "images/products/pandan.webp",
    "images/buyer-explore-home/image_3.png": "images/products/sourdough.webp",
    "images/buyer-explore-home/image_4.png": "images/products/coldbrew.webp",
}


def upgrade():
    with op.batch_alter_table("merchants") as b:
        b.add_column(sa.Column("reviewed_by_id", sa.Integer(), nullable=True))
        b.add_column(sa.Column("reviewed_at", sa.DateTime(), nullable=True))
        b.add_column(sa.Column("rejection_reason", sa.String(255), nullable=True))
        b.create_foreign_key("fk_merchants_reviewed_by", "users", ["reviewed_by_id"], ["id"])
        b.create_index("ix_merchants_status", ["status"])

    with op.batch_alter_table("products") as b:
        b.add_column(sa.Column("image_data", sa.LargeBinary(), nullable=True))
        b.add_column(sa.Column("image_hash", sa.String(32), nullable=True))
        b.create_index("ix_products_merchant_id", ["merchant_id"])

    with op.batch_alter_table("orders") as b:
        b.add_column(sa.Column("cancelled_at", sa.DateTime(), nullable=True))
        b.create_index("ix_orders_buyer_id", ["buyer_id"])
        b.create_index("ix_orders_merchant_id", ["merchant_id"])
        b.create_index("ix_orders_status", ["status"])

    # Harga lama disimpan dalam "ribuan Rupiah" (18 = 18k) -> Rupiah penuh
    op.execute("UPDATE products SET original_price = original_price * 1000, rescue_price = rescue_price * 1000")
    op.execute("UPDATE order_items SET unit_price = unit_price * 1000, unit_original_price = unit_original_price * 1000")
    op.execute("UPDATE orders SET total_price = total_price * 1000, total_saved = total_saved * 1000")

    # Gambar lama -> WebP baru; path upload lama yang file-nya tak ikut deploy -> gambar default
    for old, new in OLD_TO_NEW_IMAGE.items():
        op.execute(sa.text("UPDATE products SET image_url = :n WHERE image_url = :o").bindparams(n=new, o=old))
    op.execute(
        "UPDATE products SET image_url = 'images/products/croissant.webp' "
        "WHERE image_url NOT LIKE 'images/products/%'"
    )


def downgrade():
    op.execute("UPDATE orders SET total_price = total_price / 1000, total_saved = total_saved / 1000")
    op.execute("UPDATE order_items SET unit_price = unit_price / 1000, unit_original_price = unit_original_price / 1000")
    op.execute("UPDATE products SET original_price = original_price / 1000, rescue_price = rescue_price / 1000")
    with op.batch_alter_table("orders") as b:
        b.drop_index("ix_orders_status")
        b.drop_index("ix_orders_merchant_id")
        b.drop_index("ix_orders_buyer_id")
        b.drop_column("cancelled_at")
    with op.batch_alter_table("products") as b:
        b.drop_index("ix_products_merchant_id")
        b.drop_column("image_hash")
        b.drop_column("image_data")
    with op.batch_alter_table("merchants") as b:
        b.drop_index("ix_merchants_status")
        b.drop_constraint("fk_merchants_reviewed_by", type_="foreignkey")
        b.drop_column("rejection_reason")
        b.drop_column("reviewed_at")
        b.drop_column("reviewed_by_id")
