import pytest

from app import create_app
from app.utils.errors import ConflictError


def test_health_endpoint_returns_ok(client):
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json == {"status": "ok"}


def test_app_error_uses_standard_json_envelope(app):
    @app.get("/test-conflict")
    def conflict():
        raise ConflictError("Duplicate payment.")

    response = app.test_client().get("/test-conflict")

    assert response.status_code == 409
    assert response.json == {
        "error": {
            "code": "conflict",
            "message": "Duplicate payment.",
        }
    }


def test_non_testing_config_requires_secrets(monkeypatch):
    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)

    with pytest.raises(RuntimeError, match="Missing required environment secret"):
        create_app("development")


def test_testing_config_ignores_database_url(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://invalid/unused")

    app = create_app("testing")

    assert app.config["SQLALCHEMY_DATABASE_URI"] == "sqlite+pysqlite:///:memory:"
