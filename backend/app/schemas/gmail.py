from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, HttpUrl, StringConstraints, field_validator

GmailSubject = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=998),
]
GmailBody = Annotated[str, StringConstraints(min_length=1, max_length=100_000)]


class GmailOAuthStartResponse(BaseModel):
    status: Literal["ok"] = "ok"
    authorization_url: HttpUrl


class GmailStatusResponse(BaseModel):
    connected: bool
    email: str | None = None
    connected_at: datetime | None = None


class GmailDraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recipient: EmailStr
    subject: GmailSubject
    body: GmailBody

    @field_validator("subject")
    @classmethod
    def reject_subject_line_breaks(cls, value: str) -> str:
        if "\r" in value or "\n" in value:
            raise ValueError("Subject must not contain line breaks.")
        return value


class GmailDraftResponse(BaseModel):
    success: Literal[True] = True
    draft_id: str = Field(min_length=1)
    message: str = "Draft created successfully."
