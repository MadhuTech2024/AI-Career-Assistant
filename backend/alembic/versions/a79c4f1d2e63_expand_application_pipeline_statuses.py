"""expand application pipeline statuses

Revision ID: a79c4f1d2e63
Revises: f31a9d8c2b47
Create Date: 2026-11-08
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a79c4f1d2e63"
down_revision: Union[str, None] = "f31a9d8c2b47"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

PIPELINE_STATUSES = (
    "'Saved', 'Applied', 'Screening', 'Assessment', 'Interview', "
    "'Technical Interview', 'HR Interview', 'Rejected', 'Offered', "
    "'Withdrawn', 'Not Interested'"
)
PHASE_19_STATUSES = (
    "'Screening', 'Assessment', 'Technical Interview', "
    "'HR Interview', 'Withdrawn'"
)
LEGACY_STATUSES = (
    "'Saved', 'Applied', 'Interview', 'Rejected', 'Offered', "
    "'Not Interested'"
)


def upgrade() -> None:
    with op.batch_alter_table("applications") as batch_op:
        batch_op.drop_constraint(
            op.f("ck_applications_valid_status"),
            type_="check",
        )
        batch_op.create_check_constraint(
            "valid_status",
            f"status IN ({PIPELINE_STATUSES})",
        )


def downgrade() -> None:
    connection = op.get_bind()
    unsupported_status_count = connection.scalar(
        sa.text(
            "SELECT count(*) FROM applications "
            f"WHERE status IN ({PHASE_19_STATUSES})"
        )
    )
    if unsupported_status_count:
        raise RuntimeError(
            "Cannot downgrade application statuses while Phase 19 pipeline "
            "statuses are in use. Move those applications to legacy statuses "
            "before retrying the downgrade."
        )

    with op.batch_alter_table("applications") as batch_op:
        batch_op.drop_constraint(
            op.f("ck_applications_valid_status"),
            type_="check",
        )
        batch_op.create_check_constraint(
            "valid_status",
            f"status IN ({LEGACY_STATUSES})",
        )
