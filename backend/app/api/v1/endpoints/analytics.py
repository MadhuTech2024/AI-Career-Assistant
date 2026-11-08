from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.session import get_db
from app.models import User
from app.schemas.analytics import (
    AnalyticsPeriod,
    AnalyticsSummaryResponse,
    ApplicationAnalytics,
    ApplicationTrendsResponse,
    InterviewAnalytics,
)
from app.services.analytics import (
    get_application_analytics,
    get_application_trends,
    get_interview_analytics,
    get_reminder_analytics,
)

router = APIRouter(prefix="/analytics", tags=["analytics"])
DatabaseSession = Annotated[Session, Depends(get_db)]
AuthenticatedUser = Annotated[User, Depends(get_current_user)]
AnalyticsTimezone = Annotated[str, Query(min_length=1, max_length=64)]


def _validate_timezone(timezone: str) -> str:
    try:
        ZoneInfo(timezone)
    except (ValueError, ZoneInfoNotFoundError) as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "invalid_timezone",
                "message": "timezone must be a valid IANA timezone name.",
            },
        ) from exc
    return timezone


@router.get("/applications", response_model=ApplicationAnalytics)
def application_analytics(
    user: AuthenticatedUser,
    db: DatabaseSession,
    period: AnalyticsPeriod = "90d",
    timezone: AnalyticsTimezone = "UTC",
) -> ApplicationAnalytics:
    return get_application_analytics(
        db,
        user.id,
        period=period,
        timezone=_validate_timezone(timezone),
    )


@router.get("/applications/trends", response_model=ApplicationTrendsResponse)
def application_trends(
    user: AuthenticatedUser,
    db: DatabaseSession,
    period: AnalyticsPeriod = "90d",
    timezone: AnalyticsTimezone = "UTC",
) -> ApplicationTrendsResponse:
    return get_application_trends(
        db,
        user.id,
        period=period,
        timezone=_validate_timezone(timezone),
    )


@router.get("/interviews", response_model=InterviewAnalytics)
def interview_analytics(
    user: AuthenticatedUser,
    db: DatabaseSession,
    period: AnalyticsPeriod = "90d",
    timezone: AnalyticsTimezone = "UTC",
) -> InterviewAnalytics:
    zone = _validate_timezone(timezone)
    applications = get_application_analytics(
        db,
        user.id,
        period=period,
        timezone=zone,
    )
    return get_interview_analytics(
        db,
        user.id,
        period=period,
        timezone=zone,
        interview_to_offer=applications.conversions.interview_to_offer,
    )


@router.get("/summary", response_model=AnalyticsSummaryResponse)
def analytics_summary(
    user: AuthenticatedUser,
    db: DatabaseSession,
    period: AnalyticsPeriod = "90d",
    timezone: AnalyticsTimezone = "UTC",
) -> AnalyticsSummaryResponse:
    zone = _validate_timezone(timezone)
    applications = get_application_analytics(
        db,
        user.id,
        period=period,
        timezone=zone,
    )
    trends = get_application_trends(
        db,
        user.id,
        period=period,
        timezone=zone,
    )
    interviews = get_interview_analytics(
        db,
        user.id,
        period=period,
        timezone=zone,
        interview_to_offer=applications.conversions.interview_to_offer,
    )
    reminders = get_reminder_analytics(db, user.id)
    return AnalyticsSummaryResponse(
        applications=applications,
        interviews=interviews,
        reminders=reminders,
        trends=trends,
    )
