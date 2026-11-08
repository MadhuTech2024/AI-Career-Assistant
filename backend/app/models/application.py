from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.application_status import APPLICATION_STATUSES
from app.database.base import Base

if TYPE_CHECKING:
    from app.models.application_activity import ApplicationActivity
    from app.models.application_status_history import ApplicationStatusHistory
    from app.models.interview import Interview
    from app.models.job import Job
    from app.models.reminder import Reminder
    from app.models.user import User

class Application(Base):
    __tablename__ = "applications"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "job_id",
            name="uq_applications_user_id_job_id",
        ),
        UniqueConstraint(
            "user_id",
            "id",
            name="uq_applications_user_id_id",
        ),
        CheckConstraint(
            "status IN ("
            + ", ".join(f"'{status}'" for status in APPLICATION_STATUSES)
            + ")",
            name="valid_status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    job_id: Mapped[int] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="Saved",
        server_default="Saved",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
    applied_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    user: Mapped["User"] = relationship(back_populates="applications")
    job: Mapped["Job"] = relationship(back_populates="applications")
    status_history: Mapped[list["ApplicationStatusHistory"]] = relationship(
        back_populates="application",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    interviews: Mapped[list["Interview"]] = relationship(
        back_populates="application",
        cascade="all, delete-orphan",
        passive_deletes=True,
        overlaps="user,interviews",
    )
    reminders: Mapped[list["Reminder"]] = relationship(
        back_populates="application",
        cascade="all, delete-orphan",
        passive_deletes=True,
        overlaps="user,reminders",
    )
    activities: Mapped[list["ApplicationActivity"]] = relationship(
        back_populates="application",
        cascade="all, delete-orphan",
        passive_deletes=True,
        overlaps="user,application_activities",
    )
