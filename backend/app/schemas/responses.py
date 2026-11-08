from typing import Literal

from pydantic import BaseModel


class RootResponse(BaseModel):
    message: str
    docs: str


class HealthResponse(BaseModel):
    status: Literal["ok"]


class TestResponse(BaseModel):
    status: Literal["ok"]
    message: str


class DatabaseTestResponse(BaseModel):
    status: Literal["ok"]
    database: Literal["connected"]
    result: int


class ValidationIssue(BaseModel):
    location: list[str]
    message: str
    type: str


class ErrorDetail(BaseModel):
    code: str
    message: str
    issues: list[ValidationIssue] | None = None


class ErrorResponse(BaseModel):
    error: ErrorDetail
