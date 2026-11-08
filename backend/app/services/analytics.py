from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.application_status import ApplicationStatus
from app.models import (
    Application,
    ApplicationActivity,
    ApplicationStatusHistory,
    Interview,
    Job,
    Reminder,
)
from app.schemas.analytics import (
    AnalyticsPeriod,
    ApplicationAnalytics,
    ApplicationConversions,
    ApplicationTrendsResponse,
    ConversionRate,
    InterviewAnalytics,
    MonthlyApplicationTrend,
    ReminderAnalytics,
)

PERIOD_DAYS: dict[AnalyticsPeriod, int] = {
    "30d": 30,
    "90d": 90,
    "6m": 180,
    "12m": 365,
}
INTERVIEW_STAGE_STATUSES = (
    ApplicationStatus.INTERVIEW.value,
    ApplicationStatus.TECHNICAL_INTERVIEW.value,
    ApplicationStatus.HR_INTERVIEW.value,
)
SUBMITTED_TERMINAL_EXCLUSIONS = (
    ApplicationStatus.WITHDRAWN.value,
    ApplicationStatus.NOT_INTERESTED.value,
)
ACTIVE_PIPELINE_STATUSES = (
    ApplicationStatus.APPLIED.value,
    ApplicationStatus.SCREENING.value,
    ApplicationStatus.ASSESSMENT.value,
    *INTERVIEW_STAGE_STATUSES,
)


def _rate(numerator: int, denominator: int) -> ConversionRate:
    return ConversionRate(
        numerator=numerator,
        denominator=denominator,
        rate_percent=round(numerator / denominator * 100, 2) if denominator else 0,
    )


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _window(
    period: AnalyticsPeriod,
    timezone: str,
    now: datetime | None = None,
) -> tuple[datetime, datetime, datetime]:
    zone = ZoneInfo(timezone)
    current = (now or datetime.now(UTC)).astimezone(UTC)
    local_now = current.astimezone(zone)
    if period in {"6m", "12m"}:
        month_index = (
            local_now.year * 12
            + local_now.month
            - 1
            - (5 if period == "6m" else 11)
        )
        year, month_zero_based = divmod(month_index, 12)
        start = datetime(year, month_zero_based + 1, 1, tzinfo=zone)
    else:
        start = local_now - timedelta(days=PERIOD_DAYS[period])
    return start.astimezone(UTC), current, start


def _count(db: Session, statement) -> int:
    return int(db.scalar(statement) or 0)


def _conversion_applications(
    db: Session,
    user_id: int,
) -> tuple[int, int, int]:
    base = (
        select(Application.id, Application.status)
        .join(Job, Job.id == Application.job_id)
        .where(
            Application.user_id == user_id,
            Job.user_id == user_id,
            Job.is_archived.is_(False),
            Application.applied_at.is_not(None),
            Application.status.not_in(SUBMITTED_TERMINAL_EXCLUSIONS),
        )
    )
    submitted_count = _count(
        db,
        select(func.count()).select_from(base.subquery()),
    )

    interview_exists = (
        select(Interview.id)
        .where(
            Interview.application_id == Application.id,
            Interview.user_id == user_id,
            Interview.status != "cancelled",
        )
        .exists()
    )
    interview_status_exists = (
        select(ApplicationStatusHistory.id)
        .where(
            ApplicationStatusHistory.application_id == Application.id,
            ApplicationStatusHistory.new_status.in_(INTERVIEW_STAGE_STATUSES),
        )
        .exists()
    )
    has_interview = or_(
        Application.status.in_(INTERVIEW_STAGE_STATUSES),
        interview_exists,
        interview_status_exists,
    )
    with_interview_filters = [
        Application.user_id == user_id,
        Job.user_id == user_id,
        Job.is_archived.is_(False),
        Application.applied_at.is_not(None),
        Application.status.not_in(SUBMITTED_TERMINAL_EXCLUSIONS),
        has_interview,
    ]
    interview_count = _count(
        db,
        select(func.count(Application.id))
        .join(Job, Job.id == Application.job_id)
        .where(*with_interview_filters),
    )
    interview_offers = _count(
        db,
        select(func.count(Application.id))
        .join(Job, Job.id == Application.job_id)
        .where(
            *with_interview_filters,
            Application.status == ApplicationStatus.OFFERED.value,
        ),
    )
    return submitted_count, interview_count, interview_offers


def _monthly_keys(start: datetime, end: datetime, timezone: str) -> list[str]:
    zone = ZoneInfo(timezone)
    local_start = start.astimezone(zone)
    local_end = end.astimezone(zone)
    year, month = local_start.year, local_start.month
    keys: list[str] = []
    while (year, month) <= (local_end.year, local_end.month):
        keys.append(f"{year:04d}-{month:02d}")
        if month == 12:
            year, month = year + 1, 1
        else:
            month += 1
    return keys


def _month_key(value: datetime, timezone: str) -> str:
    return _utc(value).astimezone(ZoneInfo(timezone)).strftime("%Y-%m")


def _monthly_counts(
    db: Session,
    *,
    table,
    timestamp_column,
    identity_column,
    filters: list,
    start: datetime,
    end: datetime,
    timezone: str,
) -> dict[str, int]:
    criteria = [
        *filters,
        timestamp_column.is_not(None),
        timestamp_column >= start,
        timestamp_column < end,
    ]
    if db.get_bind().dialect.name == "postgresql":
        month = func.to_char(
            func.date_trunc(
                "month",
                timestamp_column.op("AT TIME ZONE")(timezone),
            ),
            "YYYY-MM",
        )
        rows = db.execute(
            select(month, func.count(identity_column))
            .select_from(table)
            .where(*criteria)
            .group_by(month)
        )
        return {key: count for key, count in rows}

    dates = db.scalars(
        select(timestamp_column)
        .select_from(table)
        .where(*criteria)
    )
    counts: dict[str, int] = {}
    for value in dates:
        key = _month_key(value, timezone)
        counts[key] = counts.get(key, 0) + 1
    return counts


def get_application_analytics(
    db: Session,
    user_id: int,
    *,
    period: AnalyticsPeriod,
    timezone: str,
) -> ApplicationAnalytics:
    start, now, local_start = _window(period, timezone)
    grouped = db.execute(
        select(Job.is_archived, Application.status, func.count(Application.id))
        .join(Job, Job.id == Application.job_id)
        .where(
            Application.user_id == user_id,
            Job.user_id == user_id,
        )
        .group_by(Job.is_archived, Application.status)
    )
    status_counts: dict[str, int] = {}
    archived_counts: dict[str, int] = {}
    for archived, status, count in grouped:
        target = archived_counts if archived else status_counts
        target[status] = count

    active_count = sum(
        status_counts.get(status, 0)
        for status in ACTIVE_PIPELINE_STATUSES
    )
    archived_count = sum(archived_counts.values())
    applied_count = _count(
        db,
        select(func.count(Application.id))
        .join(Job, Job.id == Application.job_id)
        .where(
            Application.user_id == user_id,
            Job.user_id == user_id,
            Job.is_archived.is_(False),
            Application.applied_at.is_not(None),
        ),
    )
    saved_conversion_denominator = sum(
        count
        for status, count in status_counts.items()
        if status != ApplicationStatus.NOT_INTERESTED.value
    )
    saved_conversion_numerator = _count(
        db,
        select(func.count(Application.id))
        .join(Job, Job.id == Application.job_id)
        .where(
            Application.user_id == user_id,
            Job.user_id == user_id,
            Job.is_archived.is_(False),
            Application.applied_at.is_not(None),
            Application.status != ApplicationStatus.NOT_INTERESTED.value,
        ),
    )
    submitted_count, interview_count, interview_offers = (
        _conversion_applications(db, user_id)
    )
    application_offer_count = status_counts.get(
        ApplicationStatus.OFFERED.value,
        0,
    )
    rejected_count = status_counts.get(ApplicationStatus.REJECTED.value, 0)
    created_in_period = _count(
        db,
        select(func.count(Application.id))
        .join(Job, Job.id == Application.job_id)
        .where(
            Application.user_id == user_id,
            Job.user_id == user_id,
            Job.is_archived.is_(False),
            Application.created_at >= start,
            Application.created_at < now,
        ),
    )
    submitted_in_period = _count(
        db,
        select(func.count(Application.id))
        .join(Job, Job.id == Application.job_id)
        .where(
            Application.user_id == user_id,
            Job.user_id == user_id,
            Job.is_archived.is_(False),
            Application.applied_at >= start,
            Application.applied_at < now,
        ),
    )
    submitted_offer_count = _count(
        db,
        select(func.count(Application.id))
        .join(Job, Job.id == Application.job_id)
        .where(
            Application.user_id == user_id,
            Job.user_id == user_id,
            Job.is_archived.is_(False),
            Application.applied_at.is_not(None),
            Application.status == ApplicationStatus.OFFERED.value,
        ),
    )
    submitted_rejected_count = _count(
        db,
        select(func.count(Application.id))
        .join(Job, Job.id == Application.job_id)
        .where(
            Application.user_id == user_id,
            Job.user_id == user_id,
            Job.is_archived.is_(False),
            Application.applied_at.is_not(None),
            Application.status == ApplicationStatus.REJECTED.value,
        ),
    )
    submitted_interview_rate = _rate(interview_count, submitted_count)
    offer_rate = _rate(submitted_offer_count, submitted_count)
    return ApplicationAnalytics(
        generated_at=now,
        period=period,
        timezone=timezone,
        period_start=local_start,
        total_active_applications=active_count,
        total_saved_jobs=_count(
            db,
            select(func.count(Application.id))
            .join(Job, Job.id == Application.job_id)
            .where(
                Application.user_id == user_id,
                Job.user_id == user_id,
                Job.is_archived.is_(False),
                Application.status == ApplicationStatus.SAVED.value,
                Application.applied_at.is_(None),
            ),
        ),
        total_applied=applied_count,
        screening_count=status_counts.get(ApplicationStatus.SCREENING.value, 0),
        assessment_count=status_counts.get(ApplicationStatus.ASSESSMENT.value, 0),
        interview_stage_count=sum(
            status_counts.get(status, 0)
            for status in INTERVIEW_STAGE_STATUSES
        ),
        offer_count=application_offer_count,
        rejected_count=rejected_count,
        withdrawn_count=status_counts.get(ApplicationStatus.WITHDRAWN.value, 0),
        archived_count=archived_count,
        applications_created_in_period=created_in_period,
        applications_submitted_in_period=submitted_in_period,
        submitted_active_count=submitted_count,
        status_distribution=status_counts,
        archived_status_distribution=archived_counts,
        conversions=ApplicationConversions(
            saved_to_applied=_rate(
                saved_conversion_numerator,
                saved_conversion_denominator,
            ),
            applied_to_interview=submitted_interview_rate,
            interview_to_offer=_rate(interview_offers, interview_count),
            application_to_offer=offer_rate,
            rejection_rate=_rate(submitted_rejected_count, submitted_count),
        ),
    )


def get_application_trends(
    db: Session,
    user_id: int,
    *,
    period: AnalyticsPeriod,
    timezone: str,
) -> ApplicationTrendsResponse:
    start, now, local_start = _window(period, timezone)
    application_filters = [
        Application.user_id == user_id,
        Job.user_id == user_id,
        Job.is_archived.is_(False),
    ]
    created = _monthly_counts(
        db,
        table=Application.__table__.join(Job.__table__, Job.id == Application.job_id),
        timestamp_column=Application.created_at,
        identity_column=Application.id,
        filters=application_filters,
        start=start,
        end=now,
        timezone=timezone,
    )
    submitted = _monthly_counts(
        db,
        table=Application.__table__.join(Job.__table__, Job.id == Application.job_id),
        timestamp_column=Application.applied_at,
        identity_column=Application.id,
        filters=application_filters,
        start=start,
        end=now,
        timezone=timezone,
    )
    interview_filters = [
        Interview.user_id == user_id,
        Application.user_id == user_id,
        Job.user_id == user_id,
        Job.is_archived.is_(False),
        Application.status.not_in(SUBMITTED_TERMINAL_EXCLUSIONS),
    ]
    interviews = _monthly_counts(
        db,
        table=(
            Interview.__table__
            .join(Application.__table__, Application.id == Interview.application_id)
            .join(Job.__table__, Job.id == Application.job_id)
        ),
        timestamp_column=Interview.created_at,
        identity_column=Interview.id,
        filters=interview_filters,
        start=start,
        end=now,
        timezone=timezone,
    )
    offers = _monthly_counts(
        db,
        table=(
            ApplicationActivity.__table__
            .join(Application.__table__, Application.id == ApplicationActivity.application_id)
            .join(Job.__table__, Job.id == Application.job_id)
        ),
        timestamp_column=ApplicationActivity.created_at,
        identity_column=ApplicationActivity.id,
        filters=[
            ApplicationActivity.user_id == user_id,
            ApplicationActivity.event_type == "offer_received",
            Application.user_id == user_id,
            Job.user_id == user_id,
            Job.is_archived.is_(False),
        ],
        start=start,
        end=now,
        timezone=timezone,
    )
    months = _monthly_keys(start, now, timezone)
    return ApplicationTrendsResponse(
        generated_at=now,
        period=period,
        timezone=timezone,
        period_start=local_start,
        monthly=[
            MonthlyApplicationTrend(
                month=month,
                applications_created=created.get(month, 0),
                applications_submitted=submitted.get(month, 0),
                interviews_scheduled=interviews.get(month, 0),
                offers_received=offers.get(month, 0),
            )
            for month in months
        ],
    )


def get_interview_analytics(
    db: Session,
    user_id: int,
    *,
    period: AnalyticsPeriod,
    timezone: str,
    interview_to_offer: ConversionRate,
) -> InterviewAnalytics:
    now = datetime.now(UTC)
    rows = db.execute(
        select(Interview.interview_type, Interview.status, func.count(Interview.id))
        .join(Application, Application.id == Interview.application_id)
        .join(Job, Job.id == Application.job_id)
        .where(
            Interview.user_id == user_id,
            Application.user_id == user_id,
            Job.user_id == user_id,
            Job.is_archived.is_(False),
            Application.status.not_in(SUBMITTED_TERMINAL_EXCLUSIONS),
        )
        .group_by(Interview.interview_type, Interview.status)
    )
    by_type: dict[str, int] = {}
    by_status: dict[str, int] = {}
    for interview_type, status, count in rows:
        by_type[interview_type] = by_type.get(interview_type, 0) + count
        by_status[status] = by_status.get(status, 0) + count
    upcoming = _count(
        db,
        select(func.count(Interview.id))
        .join(Application, Application.id == Interview.application_id)
        .join(Job, Job.id == Application.job_id)
        .where(
            Interview.user_id == user_id,
            Application.user_id == user_id,
            Job.user_id == user_id,
            Job.is_archived.is_(False),
            Application.status.not_in(SUBMITTED_TERMINAL_EXCLUSIONS),
            Interview.status.in_(("scheduled", "rescheduled")),
            Interview.scheduled_start >= now,
        ),
    )
    trends = get_application_trends(
        db,
        user_id,
        period=period,
        timezone=timezone,
    )
    return InterviewAnalytics(
        total_interviews=sum(by_type.values()),
        upcoming_interviews=upcoming,
        completed_interviews=by_status.get("completed", 0),
        cancelled_interviews=by_status.get("cancelled", 0),
        by_type=by_type,
        monthly=trends.monthly,
        interview_to_offer=interview_to_offer,
    )


def get_reminder_analytics(db: Session, user_id: int) -> ReminderAnalytics:
    pending_followups = _count(
        db,
        select(func.count(Reminder.id))
        .join(Application, Application.id == Reminder.application_id)
        .join(Job, Job.id == Application.job_id)
        .where(
            Reminder.user_id == user_id,
            Reminder.status == "pending",
            Reminder.reminder_type.in_(
                ("recruiter_follow_up", "application_follow_up")
            ),
            Application.user_id == user_id,
            Application.status.not_in(SUBMITTED_TERMINAL_EXCLUSIONS),
            Job.user_id == user_id,
            Job.is_archived.is_(False),
        ),
    )
    overdue = _count(
        db,
        select(func.count(Reminder.id))
        .outerjoin(Application, Application.id == Reminder.application_id)
        .outerjoin(Job, Job.id == Application.job_id)
        .where(
            Reminder.user_id == user_id,
            Reminder.status == "pending",
            func.coalesce(Reminder.snoozed_until, Reminder.remind_at)
            < datetime.now(UTC),
            or_(Reminder.application_id.is_(None), Job.is_archived.is_(False)),
        ),
    )
    return ReminderAnalytics(
        pending_followups=pending_followups,
        overdue_reminders=overdue,
    )
