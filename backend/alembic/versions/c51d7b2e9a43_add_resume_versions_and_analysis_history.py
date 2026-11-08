"""add resume versions, primary selection, and analysis history

Revision ID: c51d7b2e9a43
Revises: 1f7d26c03a91
Create Date: 2026-11-02
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c51d7b2e9a43"
down_revision: Union[str, None] = "1f7d26c03a91"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "resumes",
        sa.Column("file_size_bytes", sa.Integer(), nullable=True),
    )
    op.add_column(
        "resumes",
        sa.Column("version_group_id", sa.String(length=36), nullable=True),
    )
    op.add_column(
        "resumes",
        sa.Column("version_number", sa.Integer(), nullable=True),
    )
    op.add_column(
        "resumes",
        sa.Column(
            "is_primary",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )

    op.execute(
        sa.text(
            "UPDATE resumes SET "
            "version_group_id = 'legacy-' || CAST(id AS VARCHAR), "
            "version_number = 1, "
            "is_primary = CASE WHEN id IN ("
            "SELECT id FROM ("
            "SELECT id, ROW_NUMBER() OVER ("
            "PARTITION BY user_id ORDER BY uploaded_at DESC, id DESC"
            ") AS resume_rank FROM resumes"
            ") ranked_resumes WHERE resume_rank = 1"
            ") THEN TRUE ELSE FALSE END"
        )
    )

    with op.batch_alter_table("resumes") as batch_op:
        batch_op.alter_column(
            "version_group_id",
            existing_type=sa.String(length=36),
            nullable=False,
        )
        batch_op.alter_column(
            "version_number",
            existing_type=sa.Integer(),
            nullable=False,
        )
        batch_op.create_unique_constraint(
            "uq_resumes_version_group_version",
            ["version_group_id", "version_number"],
        )

    op.create_index(
        "uq_resumes_one_primary_per_user",
        "resumes",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("is_primary"),
        sqlite_where=sa.text("is_primary = 1"),
    )
    op.create_table(
        "resume_analyses",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("resume_id", sa.Integer(), nullable=False),
        sa.Column("analysis_json", sa.JSON(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["resume_id"],
            ["resumes.id"],
            name=op.f("fk_resume_analyses_resume_id_resumes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_resume_analyses")),
    )
    op.create_index(
        "ix_resume_analyses_resume_id",
        "resume_analyses",
        ["resume_id"],
        unique=False,
    )
    op.create_index(
        "ix_resume_analyses_resume_created",
        "resume_analyses",
        ["resume_id", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_resume_analyses_resume_created",
        table_name="resume_analyses",
    )
    op.drop_index("ix_resume_analyses_resume_id", table_name="resume_analyses")
    op.drop_table("resume_analyses")
    op.drop_index(
        "uq_resumes_one_primary_per_user",
        table_name="resumes",
    )
    with op.batch_alter_table("resumes") as batch_op:
        batch_op.drop_constraint(
            "uq_resumes_version_group_version",
            type_="unique",
        )
        batch_op.drop_column("is_primary")
        batch_op.drop_column("version_number")
        batch_op.drop_column("version_group_id")
        batch_op.drop_column("file_size_bytes")
