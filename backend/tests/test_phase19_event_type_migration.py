import importlib.util
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import (
    CheckConstraint,
    Column,
    Integer,
    MetaData,
    String,
    Table,
    create_engine,
    inspect,
    text,
)

from app.database.base import NAMING_CONVENTION


def _migration():
    path = (
        Path(__file__).parents[1]
        / "alembic"
        / "versions"
        / "d2a14f7b8c30_extend_activity_event_types.py"
    )
    spec = importlib.util.spec_from_file_location(
        "phase19_event_type_migration",
        path,
    )
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    return migration


def test_activity_event_type_migration_upgrade_and_safe_downgrade(
    tmp_path: Path,
) -> None:
    engine = create_engine(
        f"sqlite+pysqlite:///{tmp_path / 'activity-events.db'}"
    )
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    Table(
        "application_activities",
        metadata,
        Column("id", Integer, primary_key=True),
        Column("event_type", String(40), nullable=False),
        CheckConstraint(
            "event_type IN ('application_created', 'status_changed', "
            "'interview_scheduled', 'interview_rescheduled', "
            "'interview_completed', 'interview_cancelled', 'reminder_created', "
            "'reminder_completed', 'reminder_rescheduled', 'note_added', "
            "'offer_received', 'application_rejected', 'application_withdrawn')",
            name="valid_event_type",
        ),
    )
    metadata.create_all(engine)
    migration = _migration()

    with engine.begin() as connection:
        context = MigrationContext.configure(connection)
        with Operations.context(context):
            migration.upgrade()

        connection.execute(
            text(
                "INSERT INTO application_activities (event_type) VALUES "
                "('reminder_cancelled'), ('reminder_updated'), "
                "('application_archived'), ('application_restored')"
            )
        )
        assert any(
            "application_archived" in constraint.get("sqltext", "")
            for constraint in inspect(connection).get_check_constraints(
                "application_activities"
            )
        )

    with engine.begin() as connection:
        context = MigrationContext.configure(connection)
        with Operations.context(context), pytest.raises(RuntimeError):
            migration.downgrade()

    with engine.begin() as connection:
        connection.execute(text("DELETE FROM application_activities"))

    with engine.begin() as connection:
        context = MigrationContext.configure(connection)
        with Operations.context(context):
            migration.downgrade()

        check = inspect(connection).get_check_constraints(
            "application_activities"
        )[0]["sqltext"]
        assert "application_archived" not in check

    engine.dispose()
