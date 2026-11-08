from datetime import UTC, datetime
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AliasPath, BaseModel, ConfigDict, Field, StringConstraints
from pydantic import field_validator, model_validator

ReminderType = Literal[
    "recruiter_follow_up",
    "application_follow_up",
    "interview_preparation",
    "interview_reminder",
    "application_deadline",
    "custom",
]
ReminderStatus = Literal["pending", "completed", "cancelled"]
ReminderState = Literal[
    "all",
    "upcoming",
    "due",
    "overdue",
    "snoozed",
    "completed",
    "cancelled",
]

ReminderTitle = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=255),
]
ReminderDescription = Annotated[
    str | None,
    StringConstraints(max_length=10000),
]
TimeZoneName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=64),
]


def _validate_timezone(value: str) -> str:
    try:
        ZoneInfo(value)
    except (ValueError, ZoneInfoNotFoundError) as exc:
        raise ValueError("timezone must be a valid IANA timezone name.") from exc
    return value


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Datetime values must include a timezone offset.")
    return value


def _offset_matches(value: datetime, timezone: str) -> None:
    if value.utcoffset() != value.astimezone(ZoneInfo(timezone)).utcoffset():
        raise ValueError("Datetime offset must match the selected timezone.")


class ReminderCreateRequest(BaseModel):
    application_id: int | None = Field(default=None, gt=0)
    title: ReminderTitle
    description: ReminderDescription = None
    reminder_type: ReminderType
    remind_at: datetime
    timezone: TimeZoneName

    model_config = ConfigDict(extra="forbid")

    @field_validator("remind_at")
    @classmethod
    def validate_aware_remind_at(cls, value: datetime) -> datetime:
        return _aware(value)

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        return _validate_timezone(value)

    @model_validator(mode="after")
    def offset_matches_timezone(self) -> "ReminderCreateRequest":
        _offset_matches(self.remind_at, self.timezone)
        return self


class ReminderUpdateRequest(BaseModel):
    title: ReminderTitle | None = None
    description: ReminderDescription = None
    reminder_type: ReminderType | None = None
    remind_at: datetime | None = None
    timezone: TimeZoneName | None = None

    model_config = ConfigDict(extra="forbid")

    @field_validator("remind_at")
    @classmethod
    def validate_aware_remind_at(cls, value: datetime | None) -> datetime | None:
        return _aware(value) if value is not None else None

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str | None) -> str | None:
        return _validate_timezone(value) if value is not None else None

    @model_validator(mode="after")
    def validate_update(self) -> "ReminderUpdateRequest":
        if not self.model_fields_set:
            raise ValueError("At least one reminder field must be provided.")
        if "title" in self.model_fields_set and self.title is None:
            raise ValueError("title cannot be null.")
        if "reminder_type" in self.model_fields_set and self.reminder_type is None:
            raise ValueError("reminder_type cannot be null.")
        if "remind_at" in self.model_fields_set and self.remind_at is None:
            raise ValueError("remind_at cannot be null.")
        if "timezone" in self.model_fields_set and self.timezone is None:
            raise ValueError("timezone cannot be null.")
        changed_schedule = {"remind_at", "timezone"} & self.model_fields_set
        if changed_schedule and changed_schedule != {"remind_at", "timezone"}:
            raise ValueError("remind_at and timezone must be updated together.")
        if changed_schedule:
            _offset_matches(self.remind_at, self.timezone)
        return self


class ReminderSnoozeRequest(BaseModel):
    snoozed_until: datetime

    model_config = ConfigDict(extra="forbid")

    @field_validator("snoozed_until")
    @classmethod
    def validate_aware_snooze(cls, value: datetime) -> datetime:
        return _aware(value)


class ReminderApplicationSummary(BaseModel):
    id: int
    status: str
    job_id: int
    job_title: str = Field(validation_alias=AliasPath("job", "title"))
    company: str = Field(validation_alias=AliasPath("job", "company"))
    is_archived: bool = Field(validation_alias=AliasPath("job", "is_archived"))

    model_config = ConfigDict(from_attributes=True)


class ReminderResponse(BaseModel):
    id: int
    application_id: int | None
    title: str
    description: str | None
    reminder_type: ReminderType
    remind_at: datetime
    timezone: str
    status: ReminderStatus
    completed_at: datetime | None
    snoozed_until: datetime | None
    created_at: datetime
    updated_at: datetime
    application: ReminderApplicationSummary | None = None
    actionable_at: datetime
    state: Literal["upcoming", "due", "overdue", "snoozed", "completed", "cancelled"]

    model_config = ConfigDict(from_attributes=True)

    @field_validator(
        "remind_at",
        "completed_at",
        "snoozed_until",
        "created_at",
        "updated_at",
        "actionable_at",
    )
    @classmethod
    def normalize_sqlite_datetime(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=ZoneInfo("UTC")) if value.tzinfo is None else value


class ReminderListResponse(BaseModel):
    reminders: list[ReminderResponse]
    total: int


class ReminderNotification(BaseModel):
    notification_id: str
    reminder: ReminderResponse
    message: str
    surfaced_at: datetime

    @field_validator("surfaced_at")
    @classmethod
    def normalize_surfaced_at(cls, value: datetime) -> datetime:
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value


class ReminderNotificationListResponse(BaseModel):
    notifications: list[ReminderNotification]
    total: int
    delivered: Literal[False] = False
