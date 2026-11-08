from fastapi.testclient import TestClient

import app.main as main_module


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
