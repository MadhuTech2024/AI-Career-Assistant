"""add Gmail OAuth state storage

Revision ID: 71bc43d9a0e2
Revises: a388717434a3
Create Date: 2026-10-31
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "71bc43d9a0e2"
down_revision: Union[str, None] = "a388717434a3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "gmail_oauth_states",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("state_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "length(state_hash) = 64",
            name=op.f("ck_gmail_oauth_states_state_hash_sha256_length"),
        ),
        sa.CheckConstraint(
            "expires_at > created_at",
            name=op.f("ck_gmail_oauth_states_expires_after_created"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_gmail_oauth_states_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_gmail_oauth_states")),
        sa.UniqueConstraint(
            "state_hash",
            name="uq_gmail_oauth_states_state_hash",
        ),
    )
    op.create_index(
        "ix_gmail_oauth_states_user_id",
        "gmail_oauth_states",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        "ix_gmail_oauth_states_expires_at",
        "gmail_oauth_states",
        ["expires_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_gmail_oauth_states_expires_at",
        table_name="gmail_oauth_states",
    )
    op.drop_index(
        "ix_gmail_oauth_states_user_id",
        table_name="gmail_oauth_states",
    )
    op.drop_table("gmail_oauth_states")
