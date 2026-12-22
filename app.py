import os

import click
from flask import Flask, abort, g, render_template, request, session, url_for
from flask_migrate import Migrate, stamp, upgrade
from flask_wtf.csrf import CSRFProtect
from sqlalchemy import inspect
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.routing import IntegerConverter

from clock import now_hhmm, to_local, today
from config import BASE_DIR, Config
from models import Merchant, Product, db
from routes import load_current_user
from routes.admin import admin_bp
from routes.account import account_bp
from routes.auth import auth_bp
from routes.buyer import buyer_bp
from routes.media import media_bp
from routes.vendor import vendor_bp
from seed import DEMO_STORE_EMAILS, ensure_admin, seed_database
from utils import rupiah

class BoundedIntConverter(IntegerConverter):
    """<int:id> is limited to 32 bits: huge ids are a 404, not a database overflow 500."""

    def __init__(self, map, fixed_digits=0, min=None, max=2_147_483_647, signed=False):
        super().__init__(map, fixed_digits=fixed_digits, min=min, max=max, signed=signed)


csrf = CSRFProtect()
migrate = Migrate()
MIGRATIONS_DIR = os.path.join(BASE_DIR, "migrations")
PLACEHOLDER_IMAGE = "images/placeholder.svg"


def product_image(product: Product) -> str:
    """Uploaded photo if there is one, else the seeded static file, else a neutral placeholder."""
    if product.image_data and product.image_hash:
        return url_for("media.product_image", product_id=product.id, hash=product.image_hash)
    return url_for("static", filename=product.image_url or PLACEHOLDER_IMAGE)


def init_db(app: Flask) -> None:
    """Run migrations. An old create_all() database (no alembic_version) is stamped to the baseline first."""
    tables = inspect(db.engine).get_table_names()
    if "users" in tables and "alembic_version" not in tables:
        stamp(directory=MIGRATIONS_DIR, revision="0001")
    upgrade(directory=MIGRATIONS_DIR)


def relist_demo_products() -> None:
    """Development only: keep the demo stores listed so the demo never looks empty."""
    ids = [i for (i,) in db.session.query(Merchant.id).filter(Merchant.business_email.in_(DEMO_STORE_EMAILS))]
    stale = Product.query.filter(Product.merchant_id.in_(ids), Product.deleted_at.is_(None),
                                 db.or_(Product.listed_on.is_(None), Product.listed_on != today(),
                                        Product.pickup_end < now_hhmm())).all()
    for p in stale:
        p.listed_on, p.pickup_end = today(), "23:59"
    db.session.commit()


def create_app(config_class=Config) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_class)
    os.makedirs(app.instance_path, exist_ok=True)

    app.url_map.converters["int"] = BoundedIntConverter
    db.init_app(app)
    migrate.init_app(app, db, directory=MIGRATIONS_DIR)
    csrf.init_app(app)

    app.jinja_env.filters["rp"] = rupiah
    app.jinja_env.filters["localtime"] = lambda dt, fmt="%d %b %Y, %H:%M": to_local(dt).strftime(fmt) if dt else ""
    app.jinja_env.globals["product_image"] = product_image

    if app.config.get("TRUST_PROXY"):
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    @app.before_request
    def _reject_nul_bytes():
        """PostgreSQL cannot store NUL characters, so refuse them instead of failing with a 500."""
        data = request.get_json(silent=True) if request.is_json else None
        values = [request.path, *request.args.values(), *request.form.values()]
        if isinstance(data, dict):
            values += [v for v in data.values() if isinstance(v, str)]
        if any("\x00" in v for v in values):
            abort(400)

    @app.before_request
    def _load_user():
        if app.config.get("DEMO_RELIST") and request.endpoint != "static" and app.extensions.get("relisted") != today():
            relist_demo_products()
            app.extensions["relisted"] = today()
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
        400: "The request was invalid or your session expired. Reload the page and try again.",
        403: "You do not have access to this page.",
        404: "We could not find that page.",
        405: "That action is not allowed.",
        413: "The file is too large (6 MB maximum). Choose a smaller photo.",
        500: "Something went wrong on our side. Try again in a moment.",
    }

    def _error(exc):
        code = getattr(exc, "code", 500)
        return render_template("error.html", code=code, message=ERRORS.get(code, "Something went wrong.")), code

    for _code in ERRORS:
        app.register_error_handler(_code, _error)

    @app.cli.command("seed")
    def _seed_cmd():
        """Load demo data (buyer, vendor and admin accounts plus products)."""
        seed_database(force=True)
        click.echo("Seed complete.")

    @app.cli.command("create-admin")
    @click.argument("email")
    @click.password_option()
    def _create_admin(email, password):
        """Create or reset an admin: flask create-admin admin@example.com"""
        ensure_admin(email, password)
        click.echo(f"Admin {email} is ready.")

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
