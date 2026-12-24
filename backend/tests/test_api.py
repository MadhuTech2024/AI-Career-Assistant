from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.database.session import get_db
from app.main import app


def test_root_returns_api_information(client: TestClient) -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert response.json() == {
        "message": "AI Career Assistant API",
        "docs": "/docs",
    }


def test_health_endpoint(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_security_headers_are_applied(client: TestClient) -> None:
    response = client.get("/health")

    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]


def test_versioned_api_test_endpoint(client: TestClient) -> None:
    response = client.get("/api/v1/test")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "message": "API is working.",
    }


def test_request_body_limit_rejects_oversized_body(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/register",
        content=b"x" * (6 * 1024 * 1024 + 1),
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "request_too_large"


def test_cors_allows_vite_frontend(client: TestClient) -> None:
    response = client.options(
        "/api/v1/test",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert response.status_code == 200
    assert (
        response.headers["access-control-allow-origin"]
        == "http://localhost:5173"
    )


def test_database_endpoint_executes_query(client: TestClient) -> None:
    response = client.get("/api/v1/db-test")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "database": "connected",
        "result": 1,
    }


def test_database_errors_are_reported_as_unavailable() -> None:
    def unavailable_db():
        class UnavailableSession:
            def execute(self, statement):
                raise OperationalError(
                    "SELECT 1",
                    {},
                    OSError("connection refused"),
                )

        yield UnavailableSession()

    app.dependency_overrides[get_db] = unavailable_db
    try:
        with TestClient(app) as client:
            response = client.get("/api/v1/db-test")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 503
    assert response.json() == {
        "error": {
            "code": "database_unavailable",
            "message": "The database could not complete the request.",
            "issues": None,
        }
    }
