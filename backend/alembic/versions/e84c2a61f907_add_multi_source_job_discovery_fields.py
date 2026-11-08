"""add multi-source job discovery fields

Revision ID: e84c2a61f907
Revises: c51d7b2e9a43
Create Date: 2026-11-08
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e84c2a61f907"
down_revision: Union[str, None] = "c51d7b2e9a43"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("jobs", sa.Column("provider", sa.String(length=40), nullable=True))
    op.add_column(
        "jobs",
        sa.Column("external_job_id", sa.String(length=100), nullable=True),
    )
    op.add_column(
        "jobs",
        sa.Column("apply_url", sa.String(length=2048), nullable=True),
    )
    op.add_column(
        "jobs",
        sa.Column("source_type", sa.String(length=30), nullable=True),
    )
    op.add_column(
        "jobs",
        sa.Column(
            "sources",
            sa.JSON(),
            server_default=sa.text("'[]'"),
            nullable=False,
        ),
    )
    op.add_column(
        "jobs",
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "jobs",
        sa.Column("posted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "jobs",
        sa.Column("application_deadline", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "jobs",
        sa.Column("employment_type", sa.String(length=40), nullable=True),
    )
    op.add_column(
        "jobs",
        sa.Column("experience_level", sa.String(length=100), nullable=True),
    )
    op.add_column("jobs", sa.Column("work_mode", sa.String(length=20), nullable=True))
    op.add_column("jobs", sa.Column("department", sa.String(length=255), nullable=True))
    op.add_column("jobs", sa.Column("team", sa.String(length=255), nullable=True))
    op.add_column(
        "jobs",
        sa.Column(
            "skills",
            sa.JSON(),
            server_default=sa.text("'[]'"),
            nullable=False,
        ),
    )
    op.add_column("jobs", sa.Column("salary_min", sa.Float(), nullable=True))
    op.add_column("jobs", sa.Column("salary_max", sa.Float(), nullable=True))
    op.add_column(
        "jobs",
        sa.Column("salary_currency", sa.String(length=3), nullable=True),
    )
    op.add_column(
        "jobs",
        sa.Column("salary_period", sa.String(length=20), nullable=True),
    )
    op.add_column("jobs", sa.Column("notes", sa.Text(), nullable=True))
    op.add_column(
        "jobs",
        sa.Column(
            "is_archived",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
    )
    op.create_index(
        "uq_jobs_user_provider_external_id",
        "jobs",
        ["user_id", "provider", "external_job_id"],
        unique=True,
        postgresql_where=sa.text("external_job_id IS NOT NULL"),
        sqlite_where=sa.text("external_job_id IS NOT NULL"),
    )
    op.create_index(
        "ix_jobs_user_archived_created",
        "jobs",
        ["user_id", "is_archived", "created_at"],
    )
    with op.batch_alter_table("applications") as batch_op:
        batch_op.drop_constraint(
            op.f("ck_applications_valid_status"),
            type_="check",
        )
        batch_op.create_check_constraint(
            "valid_status",
            "status IN ('Saved', 'Applied', 'Interview', 'Rejected', 'Offered', 'Not Interested')",
        )


def downgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE applications SET status = 'Saved' "
            "WHERE status = 'Not Interested'"
        )
    )
    with op.batch_alter_table("applications") as batch_op:
        batch_op.drop_constraint(
            op.f("ck_applications_valid_status"),
            type_="check",
        )
        batch_op.create_check_constraint(
            "valid_status",
            "status IN ('Saved', 'Applied', 'Interview', 'Rejected', 'Offered')",
        )
    op.drop_index("ix_jobs_user_archived_created", table_name="jobs")
    op.drop_index("uq_jobs_user_provider_external_id", table_name="jobs")
    for column in (
        "is_archived",
        "notes",
        "salary_period",
        "salary_currency",
        "salary_max",
        "salary_min",
        "skills",
        "work_mode",
        "team",
        "department",
        "experience_level",
        "employment_type",
        "application_deadline",
        "posted_at",
        "fetched_at",
        "sources",
        "source_type",
        "apply_url",
        "external_job_id",
        "provider",
    ):
        op.drop_column("jobs", column)
