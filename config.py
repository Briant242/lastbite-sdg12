import os
from datetime import timedelta

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
APP_ENV = os.environ.get("APP_ENV", "development").lower()  # development | production | testing
IS_PROD = APP_ENV == "production"


def _database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        return f"sqlite:///{os.path.join(BASE_DIR, 'instance', 'lastbite.db')}"
    # Render/Heroku memberi "postgres://", SQLAlchemy butuh "postgresql://"
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    return url


def _secret_key() -> str:
    key = os.environ.get("SECRET_KEY")
    if key:
        return key
    if IS_PROD:
        raise RuntimeError("SECRET_KEY wajib di-set di production.")
    return "last-bite-dev-secret-key-only-for-local"


class Config:
    APP_ENV = APP_ENV
    SECRET_KEY = _secret_key()
    SQLALCHEMY_DATABASE_URI = _database_url()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}

    MAX_CONTENT_LENGTH = 6 * 1024 * 1024  # foto HP mentah boleh masuk, lalu dikecilkan server

    # Session & cookie
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = IS_PROD
    PERMANENT_SESSION_LIFETIME = timedelta(days=14)

    # Cache file statis (CSS/JS/gambar)
    SEND_FILE_MAX_AGE_DEFAULT = timedelta(hours=6)

    # Seed akun demo: default hanya di non-production
    SEED_DEMO = os.environ.get("SEED_DEMO", "0" if IS_PROD else "1") == "1"
    ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL")        # dibuat otomatis jika di-set
    ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD")

    AUTO_MIGRATE = True
    ORDER_EXPIRY_HOURS = 24


class TestConfig(Config):
    APP_ENV = "testing"
    TESTING = True
    SECRET_KEY = "test"
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    SQLALCHEMY_ENGINE_OPTIONS = {}
    SESSION_COOKIE_SECURE = False
    SEED_DEMO = False
    AUTO_MIGRATE = False
