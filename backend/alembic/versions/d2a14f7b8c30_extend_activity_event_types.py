"""extend application activity event types

Revision ID: d2a14f7b8c30
Revises: a79c4f1d2e63
Create Date: 2026-11-08
"""

from typing import Sequence, Union

from alembic import op


revision: str = "d2a14f7b8c30"
down_revision: Union[str, None] = "a79c4f1d2e63"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ACTIVITY_TYPES = (
    "'application_created', 'status_changed', 'interview_scheduled', "
    "'interview_rescheduled', 'interview_completed', 'interview_cancelled', "
    "'reminder_created', 'reminder_completed', 'reminder_rescheduled', "
    "'reminder_cancelled', 'reminder_updated', 'note_added', 'offer_received', "
    "'application_rejected', 'application_withdrawn', "
    "'application_archived', 'application_restored'"
)

PREVIOUS_ACTIVITY_TYPES = (
    "'application_created', 'status_changed', 'interview_scheduled', "
    "'interview_rescheduled', 'interview_completed', 'interview_cancelled', "
    "'reminder_created', 'reminder_completed', 'reminder_rescheduled', "
    "'note_added', 'offer_received', 'application_rejected', "
    "'application_withdrawn'"
)


def upgrade() -> None:
    with op.batch_alter_table("application_activities") as batch_op:
        batch_op.drop_constraint(
            op.f("ck_application_activities_valid_event_type"),
            type_="check",
        )
        batch_op.create_check_constraint(
            op.f("ck_application_activities_valid_event_type"),
            f"event_type IN ({ACTIVITY_TYPES})",
        )


def downgrade() -> None:
    connection = op.get_bind()
    unsupported_count = connection.exec_driver_sql(
        "SELECT count(*) FROM application_activities "
        "WHERE event_type IN "
        "('reminder_cancelled', 'reminder_updated', "
        "'application_archived', 'application_restored')"
    ).scalar_one()
    if unsupported_count:
        raise RuntimeError(
            "Cannot downgrade while reminder cancellation or application "
            "archive/restore activity events exist."
        )
    with op.batch_alter_table("application_activities") as batch_op:
        batch_op.drop_constraint(
            op.f("ck_application_activities_valid_event_type"),
            type_="check",
        )
        batch_op.create_check_constraint(
            op.f("ck_application_activities_valid_event_type"),
            f"event_type IN ({PREVIOUS_ACTIVITY_TYPES})",
        )
