"""one-day listings, idempotent checkout, password reset, session revocation

Revision ID: 0004
Revises: 0003
"""
from datetime import datetime

import sqlalchemy as sa
from alembic import op

from clock import deadline_utc, to_local, today

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("users") as b:
        b.add_column(sa.Column("session_version", sa.Integer(), nullable=False, server_default="0"))
    with op.batch_alter_table("merchants") as b:
        b.add_column(sa.Column("deleted_at", sa.DateTime(), nullable=True))
        b.alter_column("distance_km", existing_type=sa.Float(), nullable=True)
    with op.batch_alter_table("products") as b:
        b.add_column(sa.Column("listed_on", sa.Date(), nullable=True))
        b.add_column(sa.Column("deleted_at", sa.DateTime(), nullable=True))
    with op.batch_alter_table("orders") as b:
        b.add_column(sa.Column("cancel_reason", sa.String(160), nullable=True))
        b.add_column(sa.Column("pickup_deadline", sa.DateTime(), nullable=True))
        b.add_column(sa.Column("checkout_token", sa.String(64), nullable=True))
        b.create_unique_constraint("uq_orders_checkout_token", ["checkout_token"])
    op.create_table(
        "password_resets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("created_by_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("used_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_password_resets_user_id", "password_resets", ["user_id"])

    bind = op.get_bind()
    # Existing products stay listed until tonight.
    bind.execute(sa.text("UPDATE products SET listed_on = :d"), {"d": today().isoformat()})
    # Distances for self-registered stores were a hard-coded guess.
    bind.execute(sa.text("UPDATE merchants SET distance_km = NULL WHERE latitude IS NULL"))
    # Stores anonymised by account deletion can no longer be re-approved.
    bind.execute(sa.text(
        "UPDATE merchants SET deleted_at = CURRENT_TIMESTAMP, rejection_reason = 'Vendor account was deleted' "
        "WHERE business_email LIKE 'deleted-%@deleted.invalid'"))
    # Vendor products without a photo showed a croissant; they now get the neutral placeholder.
    bind.execute(sa.text(
        "UPDATE products SET image_url = '' WHERE image_data IS NULL AND image_url = 'images/products/croissant.webp' "
        "AND merchant_id IN (SELECT id FROM merchants WHERE owner_id IS NOT NULL AND business_email NOT IN ('owner@roticen.id','hello@kopisore.id'))"))
    # Open reservations get a deadline from their products' pickup end.
    rows = bind.execute(sa.text(
        "SELECT o.id, o.created_at, MIN(p.pickup_end) FROM orders o "
        "JOIN order_items i ON i.order_id = o.id JOIN products p ON p.id = i.product_id "
        "WHERE o.status = 'reserved' GROUP BY o.id, o.created_at")).fetchall()
    for order_id, created_at, pickup_end in rows:
        try:
            # SQLite returns text for a raw query, PostgreSQL returns a datetime
            value = datetime.fromisoformat(created_at) if isinstance(created_at, str) else created_at
            deadline = deadline_utc(to_local(value).date(), pickup_end).replace(tzinfo=None)
        except (ValueError, AttributeError, TypeError):
            continue  # malformed legacy data: falls back to the age-based expiry
        orders = sa.table("orders", sa.column("id", sa.Integer), sa.column("pickup_deadline", sa.DateTime))
        bind.execute(orders.update().where(orders.c.id == order_id).values(pickup_deadline=deadline))


def downgrade():
    op.drop_table("password_resets")
    with op.batch_alter_table("orders") as b:
        b.drop_constraint("uq_orders_checkout_token", type_="unique")
        b.drop_column("checkout_token")
        b.drop_column("pickup_deadline")
        b.drop_column("cancel_reason")
    with op.batch_alter_table("products") as b:
        b.drop_column("deleted_at")
        b.drop_column("listed_on")
    with op.batch_alter_table("merchants") as b:
        b.drop_column("deleted_at")
    with op.batch_alter_table("users") as b:
        b.drop_column("session_version")
