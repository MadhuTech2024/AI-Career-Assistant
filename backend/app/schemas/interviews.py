from datetime import UTC, datetime
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    AliasPath,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    HttpUrl,
    StringConstraints,
    field_validator,
    model_validator,
)

InterviewType = Literal[
    "screening",
    "assessment",
    "technical",
    "hr",
    "managerial",
    "final",
    "other",
]
InterviewStatus = Literal["scheduled", "completed", "cancelled", "rescheduled"]
InterviewSortOrder = Literal["asc", "desc"]

InterviewTitle = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=255),
]
TimeZoneName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=64),
]
InterviewerName = Annotated[
    str | None,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=255),
]
InterviewLocation = Annotated[
    str | None,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=512),
]
PreparationNotes = Annotated[
    str | None,
    StringConstraints(max_length=10000),
]


def _validate_timezone(value: str) -> str:
    try:
        ZoneInfo(value)
    except (ValueError, ZoneInfoNotFoundError) as exc:
        raise ValueError("timezone must be a valid IANA timezone name.") from exc
    return value


def _require_aware(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Datetime values must include a timezone offset.")
    return value


def _validate_timezone_offset(value: datetime, timezone: str) -> None:
    if value.utcoffset() != value.astimezone(ZoneInfo(timezone)).utcoffset():
        raise ValueError("Datetime offset must match the selected timezone.")


class InterviewCreateRequest(BaseModel):
    application_id: int = Field(gt=0)
    title: InterviewTitle
    interview_type: InterviewType
    scheduled_start: datetime
    scheduled_end: datetime
    timezone: TimeZoneName
    interviewer_name: InterviewerName = None
    interviewer_email: EmailStr | None = None
    meeting_url: HttpUrl | None = None
    location: InterviewLocation = None
    preparation_notes: PreparationNotes = None

    model_config = ConfigDict(extra="forbid")

    @field_validator("scheduled_start", "scheduled_end")
    @classmethod
    def validate_aware_datetimes(cls, value: datetime) -> datetime:
        return _require_aware(value)

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        return _validate_timezone(value)

    @field_validator("meeting_url")
    @classmethod
    def meeting_url_length(cls, value: HttpUrl | None) -> HttpUrl | None:
        if value is not None and len(str(value)) > 2048:
            raise ValueError("meeting_url must be at most 2048 characters.")
        return value

    @model_validator(mode="after")
    def end_must_follow_start(self) -> "InterviewCreateRequest":
        if self.scheduled_end.astimezone(UTC) <= self.scheduled_start.astimezone(UTC):
            raise ValueError("scheduled_end must be later than scheduled_start.")
        _validate_timezone_offset(self.scheduled_start, self.timezone)
        _validate_timezone_offset(self.scheduled_end, self.timezone)
        return self


class InterviewUpdateRequest(BaseModel):
    title: InterviewTitle | None = None
    interview_type: InterviewType | None = None
    interviewer_name: InterviewerName = None
    interviewer_email: EmailStr | None = None
    meeting_url: HttpUrl | None = None
    location: InterviewLocation = None
    preparation_notes: PreparationNotes = None

    model_config = ConfigDict(extra="forbid")

    @field_validator("meeting_url")
    @classmethod
    def meeting_url_length(cls, value: HttpUrl | None) -> HttpUrl | None:
        if value is not None and len(str(value)) > 2048:
            raise ValueError("meeting_url must be at most 2048 characters.")
        return value

    @model_validator(mode="after")
    def title_and_type_cannot_be_null(self) -> "InterviewUpdateRequest":
        if "title" in self.model_fields_set and self.title is None:
            raise ValueError("title cannot be null.")
        if "interview_type" in self.model_fields_set and self.interview_type is None:
            raise ValueError("interview_type cannot be null.")
        if not self.model_fields_set:
            raise ValueError("At least one interview detail must be provided.")
        return self


class InterviewRescheduleRequest(BaseModel):
    scheduled_start: datetime
    scheduled_end: datetime
    timezone: TimeZoneName

    model_config = ConfigDict(extra="forbid")

    @field_validator("scheduled_start", "scheduled_end")
    @classmethod
    def validate_aware_datetimes(cls, value: datetime) -> datetime:
        return _require_aware(value)

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        return _validate_timezone(value)

    @model_validator(mode="after")
    def end_must_follow_start(self) -> "InterviewRescheduleRequest":
        if self.scheduled_end.astimezone(UTC) <= self.scheduled_start.astimezone(UTC):
            raise ValueError("scheduled_end must be later than scheduled_start.")
        _validate_timezone_offset(self.scheduled_start, self.timezone)
        _validate_timezone_offset(self.scheduled_end, self.timezone)
        return self


class InterviewApplicationSummary(BaseModel):
    id: int
    status: str
    job_id: int
    job_title: str = Field(validation_alias=AliasPath("job", "title"))
    company: str = Field(validation_alias=AliasPath("job", "company"))

    model_config = ConfigDict(from_attributes=True)


class InterviewResponse(BaseModel):
    id: int
    application_id: int
    title: str
    interview_type: InterviewType
    scheduled_start: datetime
    scheduled_end: datetime
    timezone: str
    interviewer_name: str | None
    interviewer_email: EmailStr | None
    meeting_url: str | None
    location: str | None
    preparation_notes: str | None
    status: InterviewStatus
    created_at: datetime
    updated_at: datetime
    application: InterviewApplicationSummary

    model_config = ConfigDict(from_attributes=True)

    @field_validator("scheduled_start", "scheduled_end", "created_at", "updated_at")
    @classmethod
    def normalize_sqlite_datetime(cls, value: datetime) -> datetime:
        return value.replace(tzinfo=ZoneInfo("UTC")) if value.tzinfo is None else value


class InterviewListResponse(BaseModel):
    interviews: list[InterviewResponse]
    total: int
