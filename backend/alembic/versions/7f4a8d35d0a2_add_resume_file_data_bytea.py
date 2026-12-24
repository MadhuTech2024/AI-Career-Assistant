"""add resume file_data BYTEA column

Revision ID: 7f4a8d35d0a2
Revises: d2a14f7b8c30
Create Date: 2026-11-14
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "7f4a8d35d0a2"
down_revision: Union[str, None] = "d2a14f7b8c30"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "resumes",
        sa.Column("file_data", sa.LargeBinary(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("resumes", "file_data")
