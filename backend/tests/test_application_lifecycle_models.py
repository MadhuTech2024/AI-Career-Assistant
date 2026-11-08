import importlib.util
from datetime import UTC, datetime, timedelta
from pathlib import Path
from collections.abc import Iterator

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    UniqueConstraint,
    create_engine,
    event,
    inspect,
    text,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.base import Base, NAMING_CONVENTION
from app.models import (
    Application,
    ApplicationActivity,
    ApplicationStatusHistory,
    Interview,
    Job,
    Reminder,
    User,
)


@pytest.fixture
def db_session() -> Iterator[Session]:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    event.listen(
        engine,
        "connect",
        lambda connection, _: connection.execute("PRAGMA foreign_keys=ON"),
    )
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    Base.metadata.drop_all(engine)
    engine.dispose()


def _new_user(email: str) -> User:
    return User(
        full_name="Lifecycle Test User",
        email=email,
        hashed_password="test-hash",
    )


def _new_application(user: User, suffix: str) -> Application:
    return Application(
        user=user,
        job=Job(
            user=user,
            title=f"Engineer {suffix}",
            company="Example",
            description="A test role.",
        ),
    )


def test_application_submission_timestamp_is_nullable_and_timezone_aware(
    db_session: Session,
) -> None:
    application = _new_application(_new_user("applied-at@example.com"), "one")
    db_session.add(application)
    db_session.commit()
    db_session.refresh(application)

    column = Application.__table__.c.applied_at
    assert application.applied_at is None
    assert column.nullable is True
    assert column.type.timezone is True

    submitted_at = datetime.now(UTC)
    application.applied_at = submitted_at
    db_session.commit()
    assert application.applied_at is not None
    assert application.applied_at.replace(tzinfo=UTC) == submitted_at


def test_status_history_relationship_and_initial_creation_marker(
    db_session: Session,
) -> None:
    application = _new_application(_new_user("status-history@example.com"), "one")
    history = ApplicationStatusHistory(
        application=application,
        previous_status=None,
        new_status="Saved",
        notes="Initial tracker entry",
    )
    db_session.add(history)
    db_session.commit()
    db_session.refresh(application)

    assert len(application.status_history) == 1
    assert application.status_history[0].previous_status is None
    assert application.status_history[0].new_status == "Saved"
    assert ApplicationStatusHistory.__table__.c.changed_at.type.timezone is True


def test_interview_creation_types_statuses_and_duplicate_guard(
    db_session: Session,
) -> None:
    application = _new_application(_new_user("interview@example.com"), "one")
    start = datetime.now(UTC) + timedelta(days=1)
    interview = Interview(
        user=application.user,
        application=application,
        title="Technical interview",
        interview_type="technical",
        scheduled_start=start,
        timezone="Asia/Kolkata",
        status="scheduled",
    )
    db_session.add(interview)
    db_session.commit()

    assert interview in application.interviews
    assert interview in application.user.interviews
    assert Interview.__table__.c.scheduled_start.type.timezone is True

    db_session.add(
        Interview(
            user=application.user,
            application=application,
            title="Technical interview",
            interview_type="technical",
            scheduled_start=start,
            timezone="Asia/Kolkata",
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    invalid = Interview(
        user=application.user,
        application=application,
        title="Invalid type",
        interview_type="unlisted",
        scheduled_start=start + timedelta(hours=1),
        timezone="Asia/Kolkata",
    )
    db_session.add(invalid)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_interview_foreign_key_prevents_cross_user_application(
    db_session: Session,
) -> None:
    owner = _new_user("interview-owner@example.com")
    other_user = _new_user("interview-other@example.com")
    owned_application = _new_application(owner, "owned")
    db_session.add_all([owned_application, other_user])
    db_session.flush()
    interview = Interview(
        user=other_user,
        application_id=owned_application.id,
        title="Cross-account attempt",
        interview_type="screening",
        scheduled_start=datetime.now(UTC),
        timezone="UTC",
    )
    db_session.add(interview)

    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


@pytest.mark.parametrize(
    "interview_status",
    ("scheduled", "completed", "cancelled", "rescheduled"),
)
def test_interview_status_values_are_supported(
    db_session: Session,
    interview_status: str,
) -> None:
    application = _new_application(
        _new_user(f"interview-{interview_status}@example.com"),
        interview_status,
    )
    db_session.add(
        Interview(
            user=application.user,
            application=application,
            title=f"{interview_status} interview",
            interview_type="other",
            scheduled_start=datetime.now(UTC),
            timezone="UTC",
            status=interview_status,
        )
    )
    db_session.commit()


def test_reminder_completion_snooze_and_general_reminder(
    db_session: Session,
) -> None:
    user = _new_user("reminder@example.com")
    application = _new_application(user, "one")
    remind_at = datetime.now(UTC) + timedelta(days=2)
    snoozed_until = remind_at + timedelta(hours=3)
    completed_at = datetime.now(UTC)
    reminder = Reminder(
        user=user,
        application=application,
        title="Follow up",
        reminder_type="recruiter_follow_up",
        remind_at=remind_at,
        timezone="Asia/Kolkata",
        snoozed_until=snoozed_until,
        status="completed",
        completed_at=completed_at,
    )
    general = Reminder(
        user=user,
        title="General task",
        reminder_type="custom",
        remind_at=remind_at,
        timezone="UTC",
    )
    db_session.add_all([reminder, general])
    db_session.commit()
    db_session.refresh(application)

    assert reminder in application.reminders
    assert reminder in user.reminders
    assert general.application is None
    assert reminder.remind_at.replace(tzinfo=UTC) == remind_at
    assert reminder.snoozed_until is not None
    assert reminder.snoozed_until.replace(tzinfo=UTC) == snoozed_until
    assert reminder.completed_at is not None
    assert reminder.completed_at.replace(tzinfo=UTC) == completed_at
    assert Reminder.__table__.c.remind_at.type.timezone is True
    assert Reminder.__table__.c.completed_at.type.timezone is True


@pytest.mark.parametrize(
    "reminder_status",
    ("pending", "completed", "cancelled"),
)
def test_reminder_status_values_are_supported(
    db_session: Session,
    reminder_status: str,
) -> None:
    user = _new_user(f"reminder-{reminder_status}@example.com")
    db_session.add(
        Reminder(
            user=user,
            title=f"{reminder_status} reminder",
            reminder_type="custom",
            remind_at=datetime.now(UTC),
            timezone="UTC",
            status=reminder_status,
            completed_at=(
                datetime.now(UTC) if reminder_status == "completed" else None
            ),
        )
    )
    db_session.commit()


def test_activity_metadata_relationship_and_archive_preservation(
    db_session: Session,
) -> None:
    application = _new_application(_new_user("activity@example.com"), "one")
    activity = ApplicationActivity(
        user=application.user,
        application=application,
        event_type="status_changed",
        description="Application moved to Applied.",
        event_metadata={"previous_status": "Saved", "new_status": "Applied"},
    )
    history = ApplicationStatusHistory(
        application=application,
        previous_status="Saved",
        new_status="Applied",
    )
    interview = Interview(
        user=application.user,
        application=application,
        title="Screening",
        interview_type="screening",
        scheduled_start=datetime.now(UTC) + timedelta(days=1),
        timezone="UTC",
    )
    db_session.add_all([activity, history, interview])
    db_session.commit()

    application.job.is_archived = True
    db_session.commit()
    db_session.expire(application, ["activities", "status_history", "interviews"])

    assert activity in application.activities
    assert history in application.status_history
    assert interview in application.interviews
    assert activity.event_metadata == {
        "previous_status": "Saved",
        "new_status": "Applied",
    }


def test_activity_and_reminder_foreign_keys_enforce_ownership(
    db_session: Session,
) -> None:
    owner = _new_user("activity-owner@example.com")
    other_user = _new_user("activity-other@example.com")
    application = _new_application(owner, "owned")
    db_session.add_all([application, other_user])
    db_session.flush()

    db_session.add(
        ApplicationActivity(
            user_id=other_user.id,
            application_id=application.id,
            event_type="application_created",
            description="Cross-account attempt",
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    db_session.add(
        Reminder(
            user_id=other_user.id,
            application_id=application.id,
            title="Cross-account reminder",
            reminder_type="custom",
            remind_at=datetime.now(UTC),
            timezone="UTC",
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_application_lifecycle_migration_upgrade_and_downgrade(
    tmp_path: Path,
) -> None:
    migration_path = (
        Path(__file__).parents[1]
        / "alembic"
        / "versions"
        / "f31a9d8c2b47_add_application_lifecycle_records.py"
    )
    spec = importlib.util.spec_from_file_location(
        "application_lifecycle_migration",
        migration_path,
    )
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'migration.db'}")
    event.listen(
        engine,
        "connect",
        lambda connection, _: connection.execute("PRAGMA foreign_keys=ON"),
    )
    metadata = MetaData()
    Table(
        "users",
        metadata,
        Column("id", Integer, primary_key=True),
    )
    Table(
        "jobs",
        metadata,
        Column("id", Integer, primary_key=True),
        Column(
            "user_id",
            Integer,
            ForeignKey("users.id"),
            nullable=False,
        ),
    )
    Table(
        "applications",
        metadata,
        Column("id", Integer, primary_key=True),
        Column(
            "user_id",
            Integer,
            ForeignKey("users.id"),
            nullable=False,
        ),
        Column(
            "job_id",
            Integer,
            ForeignKey("jobs.id"),
            nullable=False,
        ),
        Column("status", String(20), nullable=False),
        Column(
            "created_at",
            DateTime(timezone=True),
            nullable=False,
        ),
        Column(
            "updated_at",
            DateTime(timezone=True),
            nullable=False,
        ),
        UniqueConstraint("user_id", "job_id", name="uq_applications_user_id_job_id"),
        CheckConstraint(
            "status IN ('Saved', 'Applied', 'Interview', 'Rejected', 'Offered', "
            "'Not Interested')",
            name="ck_applications_valid_status",
        ),
    )
    metadata.create_all(engine)

    with engine.begin() as connection:
        context = MigrationContext.configure(connection)
        with Operations.context(context):
            migration.upgrade()

        table_names = set(inspect(connection).get_table_names())
        assert {
            "application_status_history",
            "interviews",
            "reminders",
            "application_activities",
        } <= table_names
        assert "applied_at" in {
            column["name"]
            for column in inspect(connection).get_columns("applications")
        }
        assert any(
            constraint["name"] == "fk_interviews_user_application"
            for constraint in inspect(connection).get_foreign_keys("interviews")
        )
        connection.execute(text("INSERT INTO users (id) VALUES (1), (2)"))
        connection.execute(text("INSERT INTO jobs (id, user_id) VALUES (1, 1)"))
        connection.execute(
            text(
                "INSERT INTO applications "
                "(id, user_id, job_id, status, created_at, updated_at) "
                "VALUES (1, 1, 1, 'Saved', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            )
        )
        with pytest.raises(IntegrityError):
            connection.execute(
                text(
                    "INSERT INTO interviews "
                    "(user_id, application_id, title, interview_type, "
                    "scheduled_start, timezone, status, created_at, updated_at) "
                    "VALUES (2, 1, 'Wrong owner', 'technical', CURRENT_TIMESTAMP, "
                    "'UTC', 'scheduled', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                )
            )

        context = MigrationContext.configure(connection)
        with Operations.context(context):
            migration.downgrade()
        assert "interviews" not in inspect(connection).get_table_names()
        assert "applied_at" not in {
            column["name"]
            for column in inspect(connection).get_columns("applications")
        }
        assert connection.execute(
            text("SELECT COUNT(*) FROM applications")
        ).scalar_one() == 1

    engine.dispose()


def test_application_status_migration_upgrade_and_downgrade_guard(
    tmp_path: Path,
) -> None:
    migration_path = (
        Path(__file__).parents[1]
        / "alembic"
        / "versions"
        / "a79c4f1d2e63_expand_application_pipeline_statuses.py"
    )
    spec = importlib.util.spec_from_file_location(
        "application_status_migration",
        migration_path,
    )
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'status-migration.db'}")
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    Table(
        "applications",
        metadata,
        Column("id", Integer, primary_key=True),
        Column("status", String(20), nullable=False),
        CheckConstraint(
            "status IN ('Saved', 'Applied', 'Interview', 'Rejected', 'Offered', "
            "'Not Interested')",
            name="valid_status",
        ),
    )
    metadata.create_all(engine)

    with engine.begin() as connection:
        connection.execute(
            text("INSERT INTO applications (status) VALUES ('Saved')")
        )
        context = MigrationContext.configure(
            connection,
            opts={
                "target_metadata": metadata,
                "naming_convention": NAMING_CONVENTION,
            },
        )
        with Operations.context(context):
            migration.upgrade()

        connection.execute(
            text(
                "INSERT INTO applications (status) "
                "VALUES ('Technical Interview')"
            )
        )
        with pytest.raises(RuntimeError, match="Cannot downgrade"):
            with Operations.context(context):
                migration.downgrade()

        connection.execute(
            text("DELETE FROM applications WHERE status = 'Technical Interview'")
        )
        with Operations.context(context):
            migration.downgrade()
        connection.execute(
            text("INSERT INTO applications (status) VALUES ('Not Interested')")
        )
        with pytest.raises(IntegrityError):
            connection.execute(
                text("INSERT INTO applications (status) VALUES ('Screening')")
            )

    engine.dispose()
