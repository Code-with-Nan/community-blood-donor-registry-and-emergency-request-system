"""Application configuration.

Values come from the environment (see .env.example). No secrets belong in
source control; the development fallback key exists only to keep local
first-run friction low and is rejected in production.
"""
import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


class BaseConfig:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-not-a-real-secret-change-me")
    DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
    DB_PORT = _int_env("DB_PORT", 3306)
    DB_USER = os.getenv("DB_USER", "root")
    DB_PASSWORD = os.getenv("DB_PASSWORD", "")
    DB_NAME = os.getenv("DB_NAME", "rakt_setu")

    SESSION_COOKIE_NAME = "rakt_setu_session"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.getenv("COOKIE_SECURE", "0") == "1"
    PERMANENT_SESSION_LIFETIME = timedelta(hours=12)

    MATCH_LIMIT = _int_env("MATCH_LIMIT", 5)
    NOTIFY_PROVIDER = os.getenv("NOTIFY_PROVIDER", "console")
    LOGIN_WINDOW_MINUTES = 15
    LOGIN_MAX_ATTEMPTS = 5

    APP_NAME = "Rakt Setu"
    TEAM_NAME = "Team COSMOS"
    ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "admin@raktsetu.in")

    MAX_CONTENT_LENGTH = 1 * 1024 * 1024


class DevelopmentConfig(BaseConfig):
    DEBUG = True
    TESTING = False


class ProductionConfig(BaseConfig):
    DEBUG = False
    TESTING = False

    def __init__(self) -> None:
        if self.SECRET_KEY == "dev-only-not-a-real-secret-change-me":
            raise RuntimeError(
                "SECRET_KEY must be set in .env before running in production."
            )


class TestingConfig(BaseConfig):
    TESTING = True
    WTF_CSRF_ENABLED = False
    SECRET_KEY = "test-only-key"


CONFIG_MAP = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
    "testing": TestingConfig,
}


def get_config(name: str | None = None):
    key = (name or os.getenv("FLASK_ENV") or "development").lower()
    cls = CONFIG_MAP.get(key, DevelopmentConfig)
    return cls() if cls is ProductionConfig else cls
