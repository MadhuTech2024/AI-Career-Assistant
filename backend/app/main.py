import logging
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.responses import Response

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.schemas.responses import (
    ErrorDetail,
    ErrorResponse,
    HealthResponse,
    RootResponse,
    ValidationIssue,
)

logger = logging.getLogger(__name__)
settings = get_settings()


def create_app() -> FastAPI:
    application = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        description="Backend API for the AI Career Assistant.",
    )
    application.add_middleware(
        CORSMiddleware,
            allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.middleware("http")
    async def redact_gmail_oauth_callback_query(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        try:
            return await call_next(request)
        finally:
            if request.url.path == "/api/v1/gmail/oauth/callback":
                # Uvicorn formats access logs from the ASGI scope after return.
                request.scope["query_string"] = b""

    application.include_router(api_router, prefix="/api/v1")

    @application.exception_handler(HTTPException)
    async def handle_http_exception(
        request: Request, exc: HTTPException
    ) -> JSONResponse:
        del request
        if isinstance(exc.detail, str):
            code = "http_error"
            message = exc.detail
        elif (
            isinstance(exc.detail, dict)
            and isinstance(exc.detail.get("code"), str)
            and isinstance(exc.detail.get("message"), str)
        ):
            code = exc.detail["code"]
            message = exc.detail["message"]
        else:
            code = "http_error"
            message = "Request failed."
        body = ErrorResponse(
            error=ErrorDetail(code=code, message=message)
        )
        return JSONResponse(
            status_code=exc.status_code,
            content=body.model_dump(mode="json"),
            headers=exc.headers,
        )

    @application.exception_handler(RequestValidationError)
    async def handle_validation_exception(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        del request
        issues = [
            ValidationIssue(
                location=[str(part) for part in error["loc"]],
                message=error["msg"],
                type=error["type"],
            )
            for error in exc.errors()
        ]
        body = ErrorResponse(
            error=ErrorDetail(
                code="validation_error",
                message="Request validation failed.",
                issues=issues,
            )
        )
        return JSONResponse(
            status_code=422,
            content=body.model_dump(mode="json"),
        )

    @application.exception_handler(SQLAlchemyError)
    async def handle_database_exception(
        request: Request, exc: SQLAlchemyError
    ) -> JSONResponse:
        del request
        logger.exception("Database operation failed.", exc_info=exc)
        body = ErrorResponse(
            error=ErrorDetail(
                code="database_unavailable",
                message="The database could not complete the request.",
            )
        )
        return JSONResponse(
            status_code=503,
            content=body.model_dump(mode="json"),
        )

    @application.exception_handler(Exception)
    async def handle_unexpected_exception(
        request: Request, exc: Exception
    ) -> JSONResponse:
        del request
        logger.exception("Unhandled application error.", exc_info=exc)
        body = ErrorResponse(
            error=ErrorDetail(
                code="internal_server_error",
                message="An unexpected server error occurred.",
            )
        )
        return JSONResponse(
            status_code=500,
            content=body.model_dump(mode="json"),
        )

    @application.get("/", response_model=RootResponse, tags=["system"])
    def read_root() -> RootResponse:
        return RootResponse(
            message="AI Career Assistant API",
            docs="/docs",
        )

    @application.get(
        "/health",
        response_model=HealthResponse,
        tags=["system"],
    )
    def read_health() -> HealthResponse:
        return HealthResponse(status="ok")

    return application


app = create_app()
