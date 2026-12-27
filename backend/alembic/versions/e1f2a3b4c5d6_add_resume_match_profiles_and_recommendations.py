"""add resume match profiles and job recommendations

Revision ID: e1f2a3b4c5d6
Revises: d9e1f2a3b4c5
Create Date: 2026-12-27
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e1f2a3b4c5d6"
down_revision: Union[str, None] = "d9e1f2a3b4c5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "resume_match_profiles",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("resume_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("profile_json", sa.JSON(), nullable=False),
        sa.Column("matched_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("matched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["resume_id"], ["resumes.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("resume_id", name="uq_resume_match_profiles_resume_id"),
    )
    op.create_index("ix_resume_match_profiles_user_id", "resume_match_profiles", ["user_id"])
    op.create_index("ix_resume_match_profiles_resume_id", "resume_match_profiles", ["resume_id"])
    op.create_index(
        "ix_resume_match_profiles_user_status",
        "resume_match_profiles",
        ["user_id", "status"],
    )

    op.create_table(
        "job_recommendations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("resume_id", sa.Integer(), nullable=False),
        sa.Column("job_id", sa.Integer(), nullable=False),
        sa.Column("match_score", sa.Integer(), nullable=False),
        sa.Column("matching_skills", sa.JSON(), nullable=False),
        sa.Column("missing_skills", sa.JSON(), nullable=False),
        sa.Column("breakdown_json", sa.JSON(), nullable=False),
        sa.Column("experience_compatibility", sa.String(length=24), nullable=False, server_default="unknown"),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["resume_id"], ["resumes.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id",
            "resume_id",
            "job_id",
            name="uq_job_recommendations_user_resume_job",
        ),
    )
    op.create_index("ix_job_recommendations_user_id", "job_recommendations", ["user_id"])
    op.create_index("ix_job_recommendations_resume_id", "job_recommendations", ["resume_id"])
    op.create_index("ix_job_recommendations_job_id", "job_recommendations", ["job_id"])
    op.create_index(
        "ix_job_recommendations_user_resume_score",
        "job_recommendations",
        ["user_id", "resume_id", "match_score"],
    )


def downgrade() -> None:
    op.drop_index("ix_job_recommendations_user_resume_score", table_name="job_recommendations")
    op.drop_index("ix_job_recommendations_job_id", table_name="job_recommendations")
    op.drop_index("ix_job_recommendations_resume_id", table_name="job_recommendations")
    op.drop_index("ix_job_recommendations_user_id", table_name="job_recommendations")
    op.drop_table("job_recommendations")

    op.drop_index("ix_resume_match_profiles_user_status", table_name="resume_match_profiles")
    op.drop_index("ix_resume_match_profiles_resume_id", table_name="resume_match_profiles")
    op.drop_index("ix_resume_match_profiles_user_id", table_name="resume_match_profiles")
    op.drop_table("resume_match_profiles")
