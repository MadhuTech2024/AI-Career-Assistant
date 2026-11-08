"""add application lifecycle records

Revision ID: f31a9d8c2b47
Revises: e84c2a61f907
Create Date: 2026-11-08
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f31a9d8c2b47"
down_revision: Union[str, None] = "e84c2a61f907"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

APPLICATION_STATUSES = (
    "'Saved', 'Applied', 'Screening', 'Assessment', 'Interview', "
    "'Technical Interview', 'HR Interview', 'Rejected', 'Offered', "
    "'Withdrawn', 'Not Interested'"
)


def upgrade() -> None:
    op.add_column(
        "applications",
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
    )
    with op.batch_alter_table("applications") as batch_op:
        batch_op.create_unique_constraint(
            "uq_applications_user_id_id",
            ["user_id", "id"],
        )

    op.create_table(
        "application_status_history",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("application_id", sa.Integer(), nullable=False),
        sa.Column("previous_status", sa.String(length=30), nullable=True),
        sa.Column("new_status", sa.String(length=30), nullable=False),
        sa.Column(
            "changed_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.CheckConstraint(
            f"new_status IN ({APPLICATION_STATUSES})",
            name=op.f("ck_application_status_history_valid_new_status"),
        ),
        sa.CheckConstraint(
            "previous_status IS NULL OR "
            f"previous_status IN ({APPLICATION_STATUSES})",
            name=op.f("ck_application_status_history_valid_previous_status"),
        ),
        sa.CheckConstraint(
            "previous_status IS NULL OR previous_status <> new_status",
            name=op.f("ck_application_status_history_status_must_change"),
        ),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["applications.id"],
            name=op.f(
                "fk_application_status_history_application_id_applications"
            ),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "id",
            name=op.f("pk_application_status_history"),
        ),
    )
    op.create_index(
        "ix_application_status_history_application_changed",
        "application_status_history",
        ["application_id", "changed_at"],
    )

    op.create_table(
        "interviews",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("application_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("interview_type", sa.String(length=30), nullable=False),
        sa.Column("scheduled_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("scheduled_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("timezone", sa.String(length=64), nullable=False),
        sa.Column("interviewer_name", sa.String(length=255), nullable=True),
        sa.Column("interviewer_email", sa.String(length=320), nullable=True),
        sa.Column("meeting_url", sa.String(length=2048), nullable=True),
        sa.Column("location", sa.String(length=512), nullable=True),
        sa.Column("preparation_notes", sa.Text(), nullable=True),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default="scheduled",
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "interview_type IN "
            "('screening', 'assessment', 'technical', 'hr', 'managerial', "
            "'final', 'other')",
            name=op.f("ck_interviews_valid_interview_type"),
        ),
        sa.CheckConstraint(
            "status IN ('scheduled', 'completed', 'cancelled', 'rescheduled')",
            name=op.f("ck_interviews_valid_interview_status"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_interviews_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "application_id"],
            ["applications.user_id", "applications.id"],
            name="fk_interviews_user_application",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_interviews")),
        sa.UniqueConstraint(
            "application_id",
            "scheduled_start",
            "title",
            name="uq_interviews_application_start_title",
        ),
    )
    op.create_index("ix_interviews_user_id", "interviews", ["user_id"])
    op.create_index(
        "ix_interviews_application_id",
        "interviews",
        ["application_id"],
    )
    op.create_index(
        "ix_interviews_scheduled_start",
        "interviews",
        ["scheduled_start"],
    )
    op.create_index(
        "ix_interviews_user_status_start",
        "interviews",
        ["user_id", "status", "scheduled_start"],
    )

    op.create_table(
        "reminders",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("application_id", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("reminder_type", sa.String(length=40), nullable=False),
        sa.Column("remind_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("timezone", sa.String(length=64), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default="pending",
            nullable=False,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("snoozed_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "reminder_type IN "
            "('recruiter_follow_up', 'application_follow_up', "
            "'interview_preparation', 'interview_reminder', "
            "'application_deadline', 'custom')",
            name=op.f("ck_reminders_valid_reminder_type"),
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'completed', 'cancelled')",
            name=op.f("ck_reminders_valid_reminder_status"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_reminders_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "application_id"],
            ["applications.user_id", "applications.id"],
            name="fk_reminders_user_application",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reminders")),
    )
    op.create_index("ix_reminders_user_id", "reminders", ["user_id"])
    op.create_index(
        "ix_reminders_application_id",
        "reminders",
        ["application_id"],
    )
    op.create_index("ix_reminders_remind_at", "reminders", ["remind_at"])
    op.create_index("ix_reminders_status", "reminders", ["status"])
    op.create_index(
        "ix_reminders_user_status_remind_at",
        "reminders",
        ["user_id", "status", "remind_at"],
    )

    op.create_table(
        "application_activities",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("application_id", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(length=40), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("metadata", sa.JSON(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "event_type IN "
            "('application_created', 'status_changed', 'interview_scheduled', "
            "'interview_rescheduled', 'interview_completed', "
            "'interview_cancelled', 'reminder_created', 'reminder_completed', "
            "'reminder_rescheduled', 'note_added', 'offer_received', "
            "'application_rejected', 'application_withdrawn')",
            name=op.f("ck_application_activities_valid_event_type"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_application_activities_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "application_id"],
            ["applications.user_id", "applications.id"],
            name="fk_application_activities_user_application",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "id",
            name=op.f("pk_application_activities"),
        ),
    )
    op.create_index(
        "ix_application_activities_application_id",
        "application_activities",
        ["application_id"],
    )
    op.create_index(
        "ix_application_activities_user_id",
        "application_activities",
        ["user_id"],
    )
    op.create_index(
        "ix_application_activities_created_at",
        "application_activities",
        ["created_at"],
    )
    op.create_index(
        "ix_application_activities_application_created",
        "application_activities",
        ["application_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_application_activities_application_created",
        table_name="application_activities",
    )
    op.drop_index(
        "ix_application_activities_created_at",
        table_name="application_activities",
    )
    op.drop_index(
        "ix_application_activities_user_id",
        table_name="application_activities",
    )
    op.drop_index(
        "ix_application_activities_application_id",
        table_name="application_activities",
    )
    op.drop_table("application_activities")

    op.drop_index(
        "ix_reminders_user_status_remind_at",
        table_name="reminders",
    )
    op.drop_index("ix_reminders_status", table_name="reminders")
    op.drop_index("ix_reminders_remind_at", table_name="reminders")
    op.drop_index("ix_reminders_application_id", table_name="reminders")
    op.drop_index("ix_reminders_user_id", table_name="reminders")
    op.drop_table("reminders")

    op.drop_index(
        "ix_interviews_user_status_start",
        table_name="interviews",
    )
    op.drop_index(
        "ix_interviews_scheduled_start",
        table_name="interviews",
    )
    op.drop_index("ix_interviews_application_id", table_name="interviews")
    op.drop_index("ix_interviews_user_id", table_name="interviews")
    op.drop_table("interviews")

    op.drop_index(
        "ix_application_status_history_application_changed",
        table_name="application_status_history",
    )
    op.drop_table("application_status_history")

    with op.batch_alter_table("applications") as batch_op:
        batch_op.drop_constraint(
            "uq_applications_user_id_id",
            type_="unique",
        )
        batch_op.drop_column("applied_at")
