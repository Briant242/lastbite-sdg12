import os

import click
from flask import Flask, g, render_template, session, url_for
from flask_migrate import Migrate, stamp, upgrade
from flask_wtf.csrf import CSRFProtect
from sqlalchemy import inspect
from werkzeug.routing import IntegerConverter

from config import BASE_DIR, Config
from models import Product, db
from routes import load_current_user
from routes.admin import admin_bp
from routes.account import account_bp
from routes.auth import auth_bp
from routes.buyer import buyer_bp
from routes.media import media_bp
from routes.vendor import vendor_bp
from seed import ensure_admin, seed_database
from utils import rupiah

class BoundedIntConverter(IntegerConverter):
    """<int:id> dibatasi 32-bit: ID raksasa di URL = 404, bukan 500 (overflow di database)."""

    def __init__(self, map, fixed_digits=0, min=None, max=2_147_483_647, signed=False):
        super().__init__(map, fixed_digits=fixed_digits, min=min, max=max, signed=signed)


csrf = CSRFProtect()
migrate = Migrate()
MIGRATIONS_DIR = os.path.join(BASE_DIR, "migrations")
DEFAULT_PRODUCT_IMAGE = "images/products/croissant.webp"


def product_image(product: Product) -> str:
    """URL gambar produk: foto upload (di DB) bila ada, kalau tidak gambar static."""
    if product.image_data and product.image_hash:
        return url_for("media.product_image", product_id=product.id, hash=product.image_hash)
    return url_for("static", filename=product.image_url or DEFAULT_PRODUCT_IMAGE)


def init_db(app: Flask) -> None:
    """Jalankan migrasi. DB lama buatan create_all() (tanpa alembic_version) di-stamp ke baseline dulu."""
    tables = inspect(db.engine).get_table_names()
    if "users" in tables and "alembic_version" not in tables:
        stamp(directory=MIGRATIONS_DIR, revision="0001")
    upgrade(directory=MIGRATIONS_DIR)


def create_app(config_class=Config) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_class)
    os.makedirs(app.instance_path, exist_ok=True)

    app.url_map.converters["int"] = BoundedIntConverter
    db.init_app(app)
    migrate.init_app(app, db, directory=MIGRATIONS_DIR)
    csrf.init_app(app)

    app.jinja_env.filters["rp"] = rupiah
    app.jinja_env.filters["shortrp"] = lambda n: (f"{int(n)/1000:g}k" if int(n) >= 1000 else str(int(n)))
    app.jinja_env.globals["product_image"] = product_image

    @app.before_request
    def _load_user():
        load_current_user()

    @app.after_request
    def _security_headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        if g.get("current_user") is not None:
            resp.headers.setdefault("Cache-Control", "private, no-store")
        return resp

    @app.context_processor
    def _inject_globals():
        cart = session.get("cart", {})
        return {
            "current_user": getattr(g, "current_user", None),
            "cart_count": sum(int(v) for v in cart.values()) if cart else 0,
        }

    app.register_blueprint(auth_bp)
    app.register_blueprint(account_bp)
    app.register_blueprint(buyer_bp)
    app.register_blueprint(vendor_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(media_bp)

    ERRORS = {
        400: "Permintaan tidak valid atau sesi kedaluwarsa. Muat ulang halaman lalu coba lagi.",
        403: "Kamu tidak punya akses ke halaman ini.",
        404: "Halaman yang kamu cari tidak ditemukan.",
        405: "Metode tidak diizinkan.",
        413: "File terlalu besar (maksimal 6 MB). Pilih foto yang lebih kecil.",
        500: "Terjadi kesalahan di server. Coba lagi sebentar lagi.",
    }

    def _error(exc):
        code = getattr(exc, "code", 500)
        return render_template("error.html", code=code, message=ERRORS.get(code, "Terjadi kesalahan.")), code

    for _code in ERRORS:
        app.register_error_handler(_code, _error)

    @app.cli.command("seed")
    def _seed_cmd():
        """Isi data demo (akun buyer/vendor/admin + produk)."""
        seed_database(force=True)
        click.echo("Seed selesai.")

    @app.cli.command("create-admin")
    @click.argument("email")
    @click.password_option()
    def _create_admin(email, password):
        """Buat akun admin: flask create-admin admin@contoh.id"""
        ensure_admin(email, password)
        click.echo(f"Admin {email} siap.")

    if app.config.get("AUTO_MIGRATE"):
        with app.app_context():
            init_db(app)
            if app.config.get("SEED_DEMO"):
                seed_database()
            if app.config.get("ADMIN_EMAIL") and app.config.get("ADMIN_PASSWORD"):
                ensure_admin(app.config["ADMIN_EMAIL"], app.config["ADMIN_PASSWORD"])

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=os.environ.get("APP_ENV", "development") != "production", port=5000)
