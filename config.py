import os
from datetime import timedelta

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
APP_ENV = os.environ.get("APP_ENV", "development").lower()  # development | production | testing
IS_PROD = APP_ENV == "production"


def _database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        return f"sqlite:///{os.path.join(BASE_DIR, 'instance', 'lastbite.db')}"
    # Name the driver we install. SQLAlchemy 2.1 defaults to psycopg 3 for plain postgresql:// URLs.
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg2://" + url[len(prefix):]
    return url


def _secret_key() -> str:
    key = os.environ.get("SECRET_KEY")
    if key:
        return key
    if IS_PROD:
        raise RuntimeError("SECRET_KEY must be set in production.")
    return "last-bite-dev-secret-key-only-for-local"


class Config:
    APP_ENV = APP_ENV
    SECRET_KEY = _secret_key()
    SQLALCHEMY_DATABASE_URI = _database_url()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}

    MAX_CONTENT_LENGTH = 6 * 1024 * 1024

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = IS_PROD
    PERMANENT_SESSION_LIFETIME = timedelta(days=14)

    SEND_FILE_MAX_AGE_DEFAULT = timedelta(hours=6)

    # The demo passwords are public, so this is off in production unless asked for.
    SEED_DEMO = os.environ.get("SEED_DEMO", "0" if IS_PROD else "1") == "1"
    DEMO_RELIST = SEED_DEMO and not IS_PROD
    ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL")
    ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD")

    AUTO_MIGRATE = True
    ORDER_EXPIRY_HOURS = 24  # for old orders without a pickup deadline
    TRUST_PROXY = IS_PROD  # Render's proxy passes on the visitor's address


class TestConfig(Config):
    APP_ENV = "testing"
    TESTING = True
    SECRET_KEY = "test"
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    SQLALCHEMY_ENGINE_OPTIONS = {}
    SESSION_COOKIE_SECURE = False
    SEED_DEMO = False
    AUTO_MIGRATE = False
    DEMO_RELIST = False
