from datetime import UTC, datetime

from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from app.core.application_status import ApplicationStatus
from app.models import (
    Application,
    ApplicationActivity,
    ApplicationStatusHistory,
    Job,
    User,
)
from app.schemas.jobs import JobCreateRequest
from app.schemas.job_match import JobMatchAssessment


class JobError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)


def _contains(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def create_saved_job(
    db: Session,
    user: User,
    payload: JobCreateRequest,
) -> tuple[Job, Application]:
    application_status = ApplicationStatus(payload.application_status)
    created_at = datetime.now(UTC)
    job = Job(
        user_id=user.id,
        title=payload.title,
        company=payload.company,
        location=payload.location,
        description=payload.description,
        job_url=str(payload.job_url) if payload.job_url else None,
        apply_url=str(payload.apply_url) if payload.apply_url else None,
        provider=payload.provider,
        external_job_id=payload.external_job_id,
        source_type=payload.source_type,
        sources=payload.sources,
        fetched_at=payload.fetched_at,
        posted_at=payload.posted_at,
        application_deadline=payload.application_deadline,
        employment_type=payload.employment_type,
        experience_level=payload.experience_level,
        work_mode=payload.work_mode,
        department=payload.department,
        team=payload.team,
        skills=payload.skills,
        salary_min=payload.salary_min,
        salary_max=payload.salary_max,
        salary_currency=payload.salary_currency,
        salary_period=payload.salary_period,
    )
    application = Application(
        user_id=user.id,
        job=job,
        status=application_status.value,
        applied_at=(
            created_at
            if application_status is ApplicationStatus.APPLIED
            else None
        ),
    )
    db.add_all(
        [
            job,
            application,
            ApplicationActivity(
                user_id=user.id,
                application=application,
                event_type="application_created",
                description="Application tracker entry created.",
                event_metadata={"initial_status": application_status.value},
                created_at=created_at,
            ),
        ]
    )
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise
    db.refresh(job)
    db.refresh(application)
    return job, application


def list_saved_jobs(
    db: Session,
    user_id: int,
    *,
    q: str | None = None,
    title: str | None = None,
    company: str | None = None,
    location: str | None = None,
    keywords: str | None = None,
    status: ApplicationStatus | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[list[tuple[Job, str | None]], int]:
    statement = (
        select(Job, Application.status)
        .outerjoin(
            Application,
            and_(
                Application.job_id == Job.id,
                Application.user_id == user_id,
            ),
        )
        .where(
            Job.user_id == user_id,
            Job.is_archived.is_(False),
        )
    )
    filters = []
    if q:
        pattern = _contains(q)
        filters.append(
            or_(
                Job.title.ilike(pattern, escape="\\"),
                Job.company.ilike(pattern, escape="\\"),
                Job.location.ilike(pattern, escape="\\"),
                Job.description.ilike(pattern, escape="\\"),
                Job.job_url.ilike(pattern, escape="\\"),
            )
        )
    for field, column in (
        (title, Job.title),
        (company, Job.company),
        (location, Job.location),
        (keywords, Job.description),
    ):
        if field:
            filters.append(column.ilike(_contains(field), escape="\\"))
    if status:
        filters.append(Application.status == status)
    if filters:
        statement = statement.where(*filters)

    count_statement = (
        select(func.count(Job.id))
        .outerjoin(
            Application,
            and_(
                Application.job_id == Job.id,
                Application.user_id == user_id,
            ),
        )
        .where(
            Job.user_id == user_id,
            Job.is_archived.is_(False),
            *filters,
        )
    )
    total = db.scalar(count_statement) or 0
    statement = statement.order_by(Job.created_at.desc(), Job.id.desc())
    if limit is not None:
        statement = statement.limit(limit)
    if offset:
        statement = statement.offset(offset)
    rows = db.execute(statement).all()
    return [(job, status_value) for job, status_value in rows], total


def get_saved_job(
    db: Session,
    user_id: int,
    job_id: int,
) -> tuple[Job, Application | None]:
    result = db.execute(
        select(Job, Application)
        .outerjoin(
            Application,
            and_(
                Application.job_id == Job.id,
                Application.user_id == user_id,
            ),
        )
        .where(
            Job.id == job_id,
            Job.user_id == user_id,
        )
    ).first()
    if result is None:
        raise JobError(404, "job_not_found", "Job not found.")
    return result


def _create_application_tracker(
    db: Session,
    user_id: int,
    job: Job,
) -> Application:
    application = Application(user_id=user_id, job=job, status="Saved")
    db.add(application)
    try:
        db.flush()
    except SQLAlchemyError:
        db.rollback()
        raise
    db.add(
        ApplicationActivity(
            user_id=user_id,
            application_id=application.id,
            event_type="application_created",
            description="Application tracker entry created for a saved job.",
            event_metadata={"initial_status": "Saved"},
        )
    )
    return application


def ensure_application_tracker(
    db: Session,
    user_id: int,
    job_id: int,
) -> tuple[Job, Application]:
    job, application = get_saved_job(db, user_id, job_id)
    if application is not None:
        return job, application
    application = _create_application_tracker(db, user_id, job)
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise
    db.refresh(application)
    return job, application


def delete_saved_job(db: Session, user_id: int, job_id: int) -> None:
    job = db.scalar(
        select(Job).where(Job.id == job_id, Job.user_id == user_id)
    )
    if job is None:
        raise JobError(404, "job_not_found", "Job not found.")
    db.delete(job)
    db.commit()


def update_application_status(
    db: Session,
    user_id: int,
    job_id: int,
    status: ApplicationStatus,
    *,
    notes: str | None = None,
) -> Application:
    job, application = get_saved_job(db, user_id, job_id)
    try:
        if application is None:
            application = _create_application_tracker(db, user_id, job)
        _record_status_transition(db, application, status, notes=notes)
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise
    db.refresh(application)
    return application


def _record_status_transition(
    db: Session,
    application: Application,
    requested_status: ApplicationStatus | str,
    *,
    notes: str | None = None,
) -> bool:
    try:
        new_status = ApplicationStatus(requested_status).value
    except (TypeError, ValueError) as exc:
        raise JobError(
            422,
            "invalid_application_status",
            "The requested application status is not supported.",
        ) from exc

    previous_status = application.status
    if previous_status == new_status:
        return False

    changed_at = datetime.now(UTC)
    application.status = new_status
    if new_status == ApplicationStatus.APPLIED.value and application.applied_at is None:
        application.applied_at = changed_at

    metadata: dict[str, object] = {
        "previous_status": previous_status,
        "new_status": new_status,
    }
    db.add(
        ApplicationStatusHistory(
            application_id=application.id,
            previous_status=previous_status,
            new_status=new_status,
            changed_at=changed_at,
            notes=notes,
        )
    )
    activities = [
        ApplicationActivity(
            user_id=application.user_id,
            application_id=application.id,
            event_type="status_changed",
            description=(
                f"Application status changed from {previous_status} to {new_status}."
            ),
            event_metadata=metadata,
            created_at=changed_at,
        )
    ]
    special_events = {
        ApplicationStatus.OFFERED.value: (
            "offer_received",
            "Offer received.",
        ),
        ApplicationStatus.REJECTED.value: (
            "application_rejected",
            "Application rejected.",
        ),
        ApplicationStatus.WITHDRAWN.value: (
            "application_withdrawn",
            "Application withdrawn.",
        ),
    }
    if special_event := special_events.get(new_status):
        event_type, description = special_event
        activities.append(
            ApplicationActivity(
                user_id=application.user_id,
                application_id=application.id,
                event_type=event_type,
                description=description,
                event_metadata=metadata,
                created_at=changed_at,
            )
        )
    db.add_all(activities)
    return True


def _require_owned_application(
    db: Session,
    user_id: int,
    application_id: int,
) -> Application:
    application = db.scalar(
        select(Application)
        .join(Job, Job.id == Application.job_id)
        .where(
            Application.id == application_id,
            Application.user_id == user_id,
            Job.user_id == user_id,
        )
        .options(joinedload(Application.job))
    )
    if application is None:
        raise JobError(
            404,
            "application_not_found",
            "Application not found.",
        )
    return application


def delete_application_tracker(
    db: Session,
    user_id: int,
    application_id: int,
) -> None:
    application = _require_owned_application(db, user_id, application_id)
    list(application.status_history)
    list(application.interviews)
    list(application.reminders)
    list(application.activities)
    db.delete(application)
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise


def list_application_status_history(
    db: Session,
    user_id: int,
    application_id: int,
) -> list[ApplicationStatusHistory]:
    _require_owned_application(db, user_id, application_id)
    return list(
        db.scalars(
            select(ApplicationStatusHistory)
            .where(ApplicationStatusHistory.application_id == application_id)
            .order_by(
                ApplicationStatusHistory.changed_at,
                ApplicationStatusHistory.id,
            )
        )
    )


def list_application_activity(
    db: Session,
    user_id: int,
    application_id: int,
    *,
    event_type: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[Application, list[ApplicationActivity], int]:
    application = _require_owned_application(db, user_id, application_id)
    filters = [
        ApplicationActivity.user_id == user_id,
        ApplicationActivity.application_id == application_id,
    ]
    if event_type is not None:
        filters.append(ApplicationActivity.event_type == event_type)
    if since is not None:
        filters.append(ApplicationActivity.created_at >= since)
    if until is not None:
        filters.append(ApplicationActivity.created_at < until)
    total = db.scalar(
        select(func.count(ApplicationActivity.id)).where(*filters)
    ) or 0
    activities = list(
        db.scalars(
            select(ApplicationActivity)
            .where(*filters)
            .order_by(
                ApplicationActivity.created_at.desc(),
                ApplicationActivity.id.desc(),
            )
            .limit(limit)
            .offset(offset)
        )
    )
    return application, activities, total


def list_applications(
    db: Session,
    user_id: int,
    status: ApplicationStatus | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[Application]:
    statement = (
        select(Application)
        .join(Job, Job.id == Application.job_id)
        .where(Application.user_id == user_id)
        .where(
            Job.user_id == user_id,
            Job.is_archived.is_(False),
        )
        .options(joinedload(Application.job))
        .order_by(Application.updated_at.desc(), Application.id.desc())
    )
    if status:
        statement = statement.where(Application.status == status)
    if limit is not None:
        statement = statement.limit(limit)
    if offset:
        statement = statement.offset(offset)
    return list(db.scalars(statement).unique())


def count_applications(
    db: Session,
    user_id: int,
    status: ApplicationStatus | None = None,
) -> int:
    statement = (
        select(func.count(Application.id))
        .join(Job, Job.id == Application.job_id)
        .where(Application.user_id == user_id)
        .where(
            Job.user_id == user_id,
            Job.is_archived.is_(False),
        )
    )
    if status:
        statement = statement.where(Application.status == status)
    return int(db.scalar(statement) or 0)


def update_saved_job_metadata(
    db: Session,
    user_id: int,
    job_id: int,
    updates: dict[str, object],
) -> tuple[Job, Application | None]:
    job, application = get_saved_job(db, user_id, job_id)
    if application is None and "status" in updates:
        application = _create_application_tracker(db, user_id, job)
    activity_time = datetime.now(UTC)
    archive_changed = False
    if "notes" in updates:
        notes = updates["notes"]
        if notes is not None and not isinstance(notes, str):
            raise ValueError("Invalid job notes.")
        note_changed = job.notes != notes
        job.notes = notes
        if note_changed and notes and application is not None:
            db.add(
                ApplicationActivity(
                    user_id=user_id,
                    application_id=application.id,
                    event_type="note_added",
                    description="Application notes updated.",
                    event_metadata={"field": "notes"},
                    created_at=activity_time,
                )
            )
    if "application_deadline" in updates:
        deadline = updates["application_deadline"]
        if deadline is not None and not isinstance(deadline, datetime):
            raise ValueError("Invalid application deadline.")
        job.application_deadline = deadline
    if "is_archived" in updates:
        archived = updates["is_archived"]
        if not isinstance(archived, bool):
            raise ValueError("Invalid archive state.")
        archive_changed = job.is_archived != archived
        job.is_archived = archived
    if "status" in updates:
        application_status = updates["status"]
        if application is not None:
            _record_status_transition(db, application, application_status)
    if archive_changed and application is not None:
        event_type = (
            "application_archived" if job.is_archived else "application_restored"
        )
        db.add(
            ApplicationActivity(
                user_id=user_id,
                application_id=application.id,
                event_type=event_type,
                description=(
                    "Application archived."
                    if job.is_archived
                    else "Application restored from archive."
                ),
                event_metadata={"job_id": job.id},
                created_at=activity_time,
            )
        )
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise
    db.refresh(job)
    if application is not None:
        db.refresh(application)
    return job, application


def calculate_match_score(assessment: JobMatchAssessment) -> int:
    matched = {skill.casefold() for skill in assessment.matching_skills}
    missing = {skill.casefold() for skill in assessment.missing_skills}
    total_required = len(matched | missing)
    skill_coverage = len(matched) / total_required * 100 if total_required else 0
    return round(skill_coverage * 0.7 + assessment.experience_relevance * 0.3)
