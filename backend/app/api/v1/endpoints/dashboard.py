from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_current_user
from app.database.session import get_db
from app.models import (
    Application,
    ApplicationActivity,
    Interview,
    Job,
    Reminder,
    Resume,
    User,
)
from app.schemas.dashboard import (
    DashboardActivity,
    DashboardAnalysisSummary,
    DashboardInterviewPreview,
    DashboardReminderPreview,
    DashboardResume,
    DashboardSummaryResponse,
)
from app.core.application_status import APPLICATION_STATUSES, ApplicationStatus
from app.schemas.activity import ACTIVITY_TITLES
from app.schemas.resume_analysis import ResumeAnalysis
from app.services.resumes import get_latest_resume_analyses

router = APIRouter(prefix="/dashboard", tags=["dashboard"])
DatabaseSession = Annotated[Session, Depends(get_db)]
AuthenticatedUser = Annotated[User, Depends(get_current_user)]
@router.get("/summary", response_model=DashboardSummaryResponse)
def read_dashboard_summary(
    user: AuthenticatedUser,
    db: DatabaseSession,
) -> DashboardSummaryResponse:
    counts = db.execute(
        select(
            select(func.count(Resume.id))
            .where(Resume.user_id == user.id)
            .scalar_subquery()
            .label("resume_count"),
            select(func.count(Job.id))
            .where(Job.user_id == user.id)
            .where(Job.is_archived.is_(False))
            .scalar_subquery()
            .label("job_count"),
        )
    ).one()

    status_counts = {status: 0 for status in APPLICATION_STATUSES}
    for status, count in db.execute(
        select(Application.status, func.count(Application.id))
        .join(Job, Job.id == Application.job_id)
        .where(Application.user_id == user.id)
        .where(
            Job.user_id == user.id,
            Job.is_archived.is_(False),
        )
        .group_by(Application.status)
    ):
        status_counts[status] = count

    resume_activity_rows = db.execute(
        select(Resume.id, Resume.file_name, Resume.uploaded_at)
        .where(Resume.user_id == user.id)
        .order_by(Resume.uploaded_at.desc(), Resume.id.desc())
        .limit(10)
    ).all()
    application_activity_rows = db.execute(
        select(
            ApplicationActivity,
            Application.job_id,
            Job.title,
            Job.company,
        )
        .join(
            Application,
            Application.id == ApplicationActivity.application_id,
        )
        .join(Job, Job.id == Application.job_id)
        .where(
            ApplicationActivity.user_id == user.id,
            Application.user_id == user.id,
            Job.user_id == user.id,
        )
        .order_by(
            ApplicationActivity.created_at.desc(),
            ApplicationActivity.id.desc(),
        )
        .limit(10)
    ).all()
    recent_activities = [
        DashboardActivity(
            activity_type="resume_uploaded",
            title="Resume uploaded",
            description=row.file_name,
            related_id=row.id,
            occurred_at=row.uploaded_at,
        )
        for row in resume_activity_rows
    ]
    recent_activities.extend(
        DashboardActivity(
            activity_type="application_activity",
            title=ACTIVITY_TITLES[activity.event_type],
            description=f"{activity.description} · {job_title} at {company}",
            related_id=job_id,
            occurred_at=activity.created_at,
            application_id=activity.application_id,
            event_type=activity.event_type,
            activity_id=activity.id,
        )
        for activity, job_id, job_title, company in application_activity_rows
    )
    recent_activities.sort(
        key=lambda activity: (
            (
                activity.occurred_at.replace(tzinfo=UTC)
                if activity.occurred_at.tzinfo is None
                else activity.occurred_at
            ),
            activity.activity_id or activity.related_id,
        ),
        reverse=True,
    )
    recent_activities = recent_activities[:10]

    now = datetime.now(UTC)
    upcoming_interview_rows = db.scalars(
        select(Interview)
        .join(Application, Application.id == Interview.application_id)
        .join(Job, Job.id == Application.job_id)
        .where(
            Interview.user_id == user.id,
            Application.user_id == user.id,
            Application.status != ApplicationStatus.WITHDRAWN.value,
            Job.user_id == user.id,
            Job.is_archived.is_(False),
            Interview.status.in_(("scheduled", "rescheduled")),
            Interview.scheduled_start > now,
        )
        .options(joinedload(Interview.application).joinedload(Application.job))
        .order_by(Interview.scheduled_start.asc(), Interview.id.asc())
        .limit(5)
    ).unique()
    upcoming_interviews = [
        DashboardInterviewPreview(
            id=interview.id,
            application_id=interview.application_id,
            title=interview.title,
            interview_type=interview.interview_type,
            scheduled_start=interview.scheduled_start,
            scheduled_end=interview.scheduled_end,
            timezone=interview.timezone,
            status=interview.status,
            job_title=interview.application.job.title,
            company=interview.application.job.company,
            meeting_url=interview.meeting_url,
            location=interview.location,
        )
        for interview in upcoming_interview_rows
    ]

    actionable_at = func.coalesce(Reminder.snoozed_until, Reminder.remind_at)
    overdue_reminder_rows = db.scalars(
        select(Reminder)
        .outerjoin(Application, Application.id == Reminder.application_id)
        .outerjoin(Job, Job.id == Application.job_id)
        .where(
            Reminder.user_id == user.id,
            Reminder.status == "pending",
            actionable_at < now,
            or_(Reminder.application_id.is_(None), Job.is_archived.is_(False)),
        )
        .options(joinedload(Reminder.application).joinedload(Application.job))
        .order_by(actionable_at.asc(), Reminder.id.asc())
        .limit(5)
    ).unique()
    overdue_reminders = [
        DashboardReminderPreview(
            id=reminder.id,
            application_id=reminder.application_id,
            title=reminder.title,
            reminder_type=reminder.reminder_type,
            remind_at=reminder.remind_at,
            snoozed_until=reminder.snoozed_until,
            timezone=reminder.timezone,
            job_title=(
                reminder.application.job.title
                if reminder.application is not None
                else None
            ),
            company=(
                reminder.application.job.company
                if reminder.application is not None
                else None
            ),
        )
        for reminder in overdue_reminder_rows
    ]

    latest_resume_row = db.execute(
        select(Resume)
        .where(Resume.user_id == user.id)
        .order_by(Resume.uploaded_at.desc(), Resume.id.desc())
        .limit(1)
    ).first()
    primary_resume = db.scalar(
        select(Resume).where(
            Resume.user_id == user.id,
            Resume.is_primary.is_(True),
        )
    )
    latest_resume = latest_resume_row[0] if latest_resume_row else None
    resumes = [
        resume
        for resume in (latest_resume, primary_resume)
        if resume is not None
    ]
    latest_analyses = get_latest_resume_analyses(
        db,
        user.id,
        list({resume.id for resume in resumes}),
    )

    def dashboard_resume(resume: Resume | None) -> DashboardResume | None:
        if resume is None:
            return None
        record = latest_analyses.get(resume.id)
        analysis_summary = None
        if record is not None:
            analysis = ResumeAnalysis.model_validate(record.analysis_json)
            analysis_summary = DashboardAnalysisSummary(
                id=record.id,
                created_at=record.created_at,
                overall_score=analysis.overall_score,
                ats_compatibility=analysis.ats_compatibility,
            )
        return DashboardResume(
            id=resume.id,
            file_name=resume.file_name,
            uploaded_at=resume.uploaded_at,
            version_number=resume.version_number,
            is_primary=resume.is_primary,
            latest_analysis=analysis_summary,
        )

    return DashboardSummaryResponse(
        resume_count=counts.resume_count,
        job_count=counts.job_count,
        application_count=sum(status_counts.values()),
        interview_count=sum(
            status_counts[status]
            for status in (
                ApplicationStatus.INTERVIEW.value,
                ApplicationStatus.TECHNICAL_INTERVIEW.value,
                ApplicationStatus.HR_INTERVIEW.value,
            )
        ),
        offer_count=status_counts[ApplicationStatus.OFFERED.value],
        recent_activities=recent_activities,
        application_status_summary=status_counts,
        latest_resume=dashboard_resume(latest_resume),
        primary_resume=dashboard_resume(primary_resume),
        recommendations_preview=[],
        upcoming_interviews=upcoming_interviews,
        overdue_reminders=overdue_reminders,
    )
