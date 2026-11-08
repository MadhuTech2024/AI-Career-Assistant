"""add encrypted Gmail account credentials

Revision ID: 1f7d26c03a91
Revises: 71bc43d9a0e2
Create Date: 2026-10-31
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "1f7d26c03a91"
down_revision: Union[str, None] = "71bc43d9a0e2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "gmail_accounts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("encrypted_refresh_token", sa.LargeBinary(), nullable=False),
        sa.Column("nonce", sa.LargeBinary(length=12), nullable=False),
        sa.Column("key_version", sa.String(length=64), nullable=False),
        sa.Column(
            "granted_scopes",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "connected_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "length(encrypted_refresh_token) >= 16",
            name=op.f("ck_gmail_accounts_encrypted_refresh_token_has_tag"),
        ),
        sa.CheckConstraint(
            "length(trim(key_version)) > 0",
            name=op.f("ck_gmail_accounts_key_version_not_empty"),
        ),
        sa.CheckConstraint(
            "length(nonce) = 12",
            name=op.f("ck_gmail_accounts_nonce_aes_gcm_length"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_gmail_accounts_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_gmail_accounts")),
        sa.UniqueConstraint("user_id", name="uq_gmail_accounts_user_id"),
    )
    op.create_index(
        "ix_gmail_accounts_key_version",
        "gmail_accounts",
        ["key_version"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_gmail_accounts_key_version", table_name="gmail_accounts")
    op.drop_table("gmail_accounts")
