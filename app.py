import os

import click
from flask import Flask, abort, g, render_template, request, session, url_for
from flask_migrate import Migrate, stamp, upgrade
from flask_wtf.csrf import CSRFProtect
from sqlalchemy import inspect
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.routing import IntegerConverter

from clock import to_local, today
from config import BASE_DIR, Config
from models import CATEGORIES, Product, User, db
from routes import load_current_user
from routes.account import account_bp
from routes.admin import admin_bp
from routes.auth import auth_bp
from routes.buyer import buyer_bp
from routes.media import media_bp
from routes.vendor import vendor_bp
from seed import ensure_admin, relist_demo_products, seed_database
from utils import rupiah

MIGRATIONS_DIR = os.path.join(BASE_DIR, "migrations")

ERROR_MESSAGES = {
    400: "The request was invalid or your session expired. Reload the page and try again.",
    403: "You do not have access to this page.",
    404: "We could not find that page.",
    405: "That action is not allowed.",
    413: "The file is too large (6 MB maximum). Choose a smaller photo.",
    500: "Something went wrong on our side. Try again in a moment.",
}

csrf = CSRFProtect()
migrate = Migrate()


class IdConverter(IntegerConverter):
    """Ids larger than the database column are a 404 instead of a database error."""

    def __init__(self, map, fixed_digits=0, min=None, max=2**31 - 1, signed=False):
        super().__init__(map, fixed_digits, min, max, signed)


def create_app(config_class=Config) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_class)
    os.makedirs(app.instance_path, exist_ok=True)
    app.url_map.converters["int"] = IdConverter
    if app.config["TRUST_PROXY"]:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    db.init_app(app)
    migrate.init_app(app, db, directory=MIGRATIONS_DIR)
    csrf.init_app(app)

    register_request_hooks(app)
    register_template_helpers(app)
    for blueprint in (auth_bp, account_bp, buyer_bp, vendor_bp, admin_bp, media_bp):
        app.register_blueprint(blueprint)
    for code in ERROR_MESSAGES:
        app.register_error_handler(code, show_error)
    register_commands(app)

    if app.config["AUTO_MIGRATE"]:
        with app.app_context():
            init_db(app)
            add_first_accounts(app)
    return app


def register_request_hooks(app: Flask) -> None:
    @app.before_request
    def refuse_nul_bytes():
        # PostgreSQL cannot store them and would answer with an error.
        values = [request.path, *request.args.values(), *request.form.values()]
        if any("\x00" in value for value in values):
            abort(400)

    @app.before_request
    def keep_demo_listed():
        if app.config["DEMO_RELIST"] and app.extensions.get("demo_listed_on") != today():
            relist_demo_products()
            app.extensions["demo_listed_on"] = today()

    app.before_request(load_current_user)

    @app.after_request
    def add_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        if g.get("current_user") is not None:
            response.headers.setdefault("Cache-Control", "private, no-store")
        return response

    @app.url_defaults
    def version_static_files(endpoint, values):
        # Browsers cache these for hours. A new file gets a new URL, so an update shows at once.
        if endpoint == "static" and "filename" in values:
            path = os.path.join(app.static_folder, values["filename"])
            if os.path.exists(path):
                values["v"] = int(os.path.getmtime(path))


def register_template_helpers(app: Flask) -> None:
    @app.template_filter("localtime")
    def localtime(value, fmt="%d %b %Y, %H:%M"):
        return to_local(value).strftime(fmt) if value else ""

    @app.template_global()
    def product_image(product: Product) -> str:
        if product.image_hash:
            return url_for("media.product_image", product_id=product.id, digest=product.image_hash)
        return url_for("static", filename=product.image_url or "images/placeholder.svg")

    @app.context_processor
    def page_context():
        return {
            "current_user": g.get("current_user"),
            "cart_count": sum(session.get("cart", {}).values()),
            "CATEGORIES": CATEGORIES,
        }

    app.add_template_filter(rupiah, "rp")


def show_error(error):
    code = getattr(error, "code", 500)
    if code == 500:
        db.session.rollback()  # the page below reads the signed-in user from the database
    return render_template("error.html", code=code, message=ERROR_MESSAGES[code]), code


def register_commands(app: Flask) -> None:
    @app.cli.command("seed")
    def seed():
        """Add the demo accounts, stores and products."""
        seed_database(force=True)
        click.echo("Seed complete.")

    @app.cli.command("create-admin")
    @click.argument("email")
    @click.password_option()
    def create_admin(email, password):
        """Create an admin, or reset an admin's password."""
        ensure_admin(email, password)
        click.echo(f"Admin {email} is ready.")


def init_db(app: Flask) -> None:
    # Databases from before migrations existed have tables but no version. They match revision 0001.
    tables = inspect(db.engine).get_table_names()
    if "users" in tables and "alembic_version" not in tables:
        stamp(directory=MIGRATIONS_DIR, revision="0001")
    upgrade(directory=MIGRATIONS_DIR)


def add_first_accounts(app: Flask) -> None:
    if app.config["SEED_DEMO"]:
        seed_database()

    email, password = app.config["ADMIN_EMAIL"], app.config["ADMIN_PASSWORD"]
    if email and password:
        # Only the first time. Otherwise every restart would undo a password change.
        email = email.strip().lower()
        if not User.query.filter_by(email=email, role="admin").first():
            ensure_admin(email, password)


app = create_app()

if __name__ == "__main__":
    app.run(debug=app.config["APP_ENV"] != "production", port=5000)
