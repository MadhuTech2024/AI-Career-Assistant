from fastapi import APIRouter, Depends
from sqlalchemy import inspect, text
from sqlalchemy.exc import DBAPIError, OperationalError
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.core.config import get_settings
from app.services.password_reset import get_password_reset_email_provider
from app.schemas.responses import (
    DatabaseTestResponse,
    ErrorResponse,
    TestResponse,
)

router = APIRouter()


@router.get("/password-reset-email/status", tags=["system"])
def password_reset_email_status() -> dict:
    settings = get_settings()
    provider = get_password_reset_email_provider(settings)
    status = provider.status(settings)
    return {
        "provider": status.provider,
        "configured": status.configured,
        "message": status.message,
        "missing_configuration": list(status.missing_configuration),
    }


@router.get("/test", response_model=TestResponse, tags=["system"])
def test_api() -> TestResponse:
    return TestResponse(
        status="ok",
        message="API is working.",
    )


@router.get(
    "/db-test",
    response_model=DatabaseTestResponse,
    responses={
        503: {
            "model": ErrorResponse,
            "description": "Database is unavailable",
        }
    },
    tags=["system"],
)
def test_database(
    db: Session = Depends(get_db),
) -> DatabaseTestResponse:
    try:
        result = db.execute(text("SELECT 1")).scalar_one()
        bind = getattr(db, "get_bind", lambda: None)()
        if bind is not None:
            table_names = set(inspect(bind).get_table_names())
            required_tables = {
                "users",
                "auth_rate_limit_windows",
                "auth_sessions",
                "password_reset_tokens",
                "automation_runs",
                "resumes",
                "resume_analyses",
            }
            missing = sorted(required_tables - table_names)
            if missing:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail={
                        "code": "database_schema_error",
                        "message": "The database schema is missing required application tables.",
                    },
                )
    except OperationalError as exc:
        rollback = getattr(db, "rollback", None)
        if callable(rollback):
            rollback()
        message = str(exc).lower()
        if "password authentication" in message or "authentication failed" in message:
            code = "database_authentication_failed"
            detail = "Database authentication failed."
        elif "timeout" in message or "could not translate" in message or "connection refused" in message:
            code = "database_unavailable"
            detail = "The database could not complete the request."
        elif "does not exist" in message or "undefined table" in message:
            code = "database_schema_error"
            detail = "The database schema is unavailable."
        else:
            code = "database_connection_failed"
            detail = "The database connection failed."
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": code, "message": detail},
        ) from exc
    except DBAPIError as exc:
        rollback = getattr(db, "rollback", None)
        if callable(rollback):
            rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "database_query_failed",
                "message": "The database query failed.",
            },
        ) from exc
    return DatabaseTestResponse(
        status="ok",
        database="connected",
        result=result,
    )
