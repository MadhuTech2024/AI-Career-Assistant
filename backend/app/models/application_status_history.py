from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.application_status import APPLICATION_STATUSES
from app.database.base import Base

if TYPE_CHECKING:
    from app.models.application import Application

class ApplicationStatusHistory(Base):
    __tablename__ = "application_status_history"
    __table_args__ = (
        CheckConstraint(
            "new_status IN ("
            + ", ".join(f"'{status}'" for status in APPLICATION_STATUSES)
            + ")",
            name="valid_new_status",
        ),
        CheckConstraint(
            "previous_status IS NULL OR previous_status IN ("
            + ", ".join(f"'{status}'" for status in APPLICATION_STATUSES)
            + ")",
            name="valid_previous_status",
        ),
        CheckConstraint(
            "previous_status IS NULL OR previous_status <> new_status",
            name="status_must_change",
        ),
        Index(
            "ix_application_status_history_application_changed",
            "application_id",
            "changed_at",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(
        ForeignKey("applications.id", ondelete="CASCADE"),
        nullable=False,
    )
    previous_status: Mapped[str | None] = mapped_column(String(30))
    new_status: Mapped[str] = mapped_column(String(30), nullable=False)
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    notes: Mapped[str | None] = mapped_column(Text)

    application: Mapped["Application"] = relationship(
        back_populates="status_history",
    )
