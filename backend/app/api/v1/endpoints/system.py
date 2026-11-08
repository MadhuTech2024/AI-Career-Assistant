from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.responses import (
    DatabaseTestResponse,
    ErrorResponse,
    TestResponse,
)

router = APIRouter()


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
    result = db.execute(text("SELECT 1")).scalar_one()
    return DatabaseTestResponse(
        status="ok",
        database="connected",
        result=result,
    )
