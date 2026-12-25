import pytest
from pydantic import ValidationError
from fastapi.testclient import TestClient

from app.core.config import Settings
import app.main as main_module


def _settings(**overrides) -> Settings:
    return Settings(
        database_url="sqlite+pysqlite://",
        jwt_secret="test-only-secret-that-is-at-least-thirty-two-bytes",
        **overrides,
    )


def test_cors_allows_configured_origin(monkeypatch) -> None:
    origin = "https://frontend.example.test"
    settings = main_module.settings.model_copy(
        update={"cors_origins": [origin]}
    )
    monkeypatch.setattr(main_module, "settings", settings)

    with TestClient(main_module.create_app()) as client:
        response = client.options(
            "/api/v1/test",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "GET",
            },
        )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin


@pytest.mark.parametrize(
    "origins",
    [
        ["*"],
        ["https://frontend.example.test/path"],
        ["https://frontend.example.test?query=1"],
    ],
)
def test_cors_rejects_non_origin_values(origins: list[str]) -> None:
    with pytest.raises(ValidationError, match="exact HTTP"):
        _settings(cors_origins=origins)


def test_production_cors_requires_https_non_local_origins() -> None:
    with pytest.raises(ValidationError, match="must use HTTPS"):
        _settings(
            environment="production",
            cookie_secure=True,
            cors_origins=["http://localhost:5173"],
        )


def test_production_cors_accepts_exact_https_origin() -> None:
    settings = _settings(
        environment="production",
        cookie_secure=True,
        cors_origins=["https://frontend.example.test/"],
    )

    assert settings.cors_origins == ["https://frontend.example.test"]
