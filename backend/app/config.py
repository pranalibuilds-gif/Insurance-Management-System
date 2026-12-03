import os
from datetime import timedelta
from pathlib import Path
from typing import Type

from dotenv import load_dotenv


class BaseConfig:
    DEBUG = False
    TESTING = False
    SQLALCHEMY_DATABASE_URI = "postgresql+psycopg://localhost/insurance_management"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}
    SECRET_KEY = None
    JWT_SECRET_KEY = None
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(minutes=30)
    JWT_REFRESH_TOKEN_EXPIRES = timedelta(days=14)
    JWT_TOKEN_LOCATION = ["headers"]
    BCRYPT_LOG_ROUNDS = 12
    BCRYPT_HANDLE_LONG_PASSWORDS = True
    MAX_CONTENT_LENGTH = 11 * 1024 * 1024
    UPLOAD_DIR = Path(__file__).resolve().parents[2] / "backend" / "storage"
    CORS_ALLOWED_ORIGINS = ["http://localhost:5173"]

    @classmethod
    def apply_environment(cls, app):
        database_url = os.getenv("DATABASE_URL")
        if database_url and not app.config["TESTING"]:
            if database_url.startswith("postgres://"):
                database_url = database_url.replace(
                    "postgres://", "postgresql+psycopg://", 1
                )
            elif database_url.startswith("postgresql://"):
                database_url = database_url.replace(
                    "postgresql://", "postgresql+psycopg://", 1
                )
            app.config["SQLALCHEMY_DATABASE_URI"] = database_url

        if not app.config["TESTING"]:
            app.config["SECRET_KEY"] = (
                os.getenv("SECRET_KEY") or app.config["SECRET_KEY"]
            )
            app.config["JWT_SECRET_KEY"] = (
                os.getenv("JWT_SECRET_KEY") or app.config["JWT_SECRET_KEY"]
            )
        upload_dir = Path(os.getenv("UPLOAD_DIR", str(app.config["UPLOAD_DIR"])))
        if not upload_dir.is_absolute():
            upload_dir = Path(__file__).resolve().parents[2] / upload_dir
        app.config["UPLOAD_DIR"] = upload_dir.resolve()
        origins = os.getenv("CORS_ALLOWED_ORIGINS")
        if origins:
            app.config["CORS_ALLOWED_ORIGINS"] = [
                origin.strip() for origin in origins.split(",") if origin.strip()
            ]


class DevelopmentConfig(BaseConfig):
    DEBUG = True


class TestingConfig(BaseConfig):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite+pysqlite:///:memory:"
    SECRET_KEY = "test-only-secret-key-at-least-32-bytes"
    JWT_SECRET_KEY = "test-only-jwt-secret-key-at-least-32-bytes"
    CORS_ALLOWED_ORIGINS = ["http://localhost:5173"]


class ProductionConfig(BaseConfig):
    SESSION_COOKIE_SECURE = True
    REMEMBER_COOKIE_SECURE = True


CONFIGS: dict[str, Type[BaseConfig]] = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}


def load_config(app, config_name: str | Type[BaseConfig] | None = None) -> None:
    load_dotenv()
    selected = config_name or os.getenv("FLASK_CONFIG", "development")
    config_class = CONFIGS.get(selected) if isinstance(selected, str) else selected
    if config_class is None:
        raise ValueError(f"Unknown Flask configuration: {selected}")

    app.config.from_object(config_class)
    config_class.apply_environment(app)

    if not app.config["TESTING"]:
        missing = [
            key
            for key in ("SECRET_KEY", "JWT_SECRET_KEY")
            if not app.config.get(key)
        ]
        if missing:
            names = ", ".join(missing)
            raise RuntimeError(f"Missing required environment secret(s): {names}")
