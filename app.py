import os
from flask import Flask
from config import Config
from models import db
from routes import load_current_user
from routes.admin import admin_bp
from routes.auth import auth_bp
from routes.buyer import buyer_bp
from routes.vendor import vendor_bp
from seed import seed_database


def create_app(config_class=Config) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_class)

    os.makedirs(app.instance_path, exist_ok=True)
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    db.init_app(app)

    @app.before_request
    def _load_user():
        load_current_user()

    @app.context_processor
    def _inject_globals():
        from flask import g, session
        cart = session.get("cart", {})
        return {
            "current_user": getattr(g, "current_user", None),
            "cart_count": sum(int(v) for v in cart.values()) if cart else 0,
        }

    app.register_blueprint(auth_bp)
    app.register_blueprint(buyer_bp)
    app.register_blueprint(vendor_bp)
    app.register_blueprint(admin_bp)

    with app.app_context():
        db.create_all()
        seed_database()

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=True, port=5000)
