from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.application import Application
    from app.models.user import User

REMINDER_TYPES = (
    "recruiter_follow_up",
    "application_follow_up",
    "interview_preparation",
    "interview_reminder",
    "application_deadline",
    "custom",
)
REMINDER_STATUSES = ("pending", "completed", "cancelled")


class Reminder(Base):
    __tablename__ = "reminders"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "application_id"],
            ["applications.user_id", "applications.id"],
            name="fk_reminders_user_application",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "reminder_type IN "
            "('recruiter_follow_up', 'application_follow_up', "
            "'interview_preparation', 'interview_reminder', "
            "'application_deadline', 'custom')",
            name="valid_reminder_type",
        ),
        CheckConstraint(
            "status IN ('pending', 'completed', 'cancelled')",
            name="valid_reminder_status",
        ),
        Index("ix_reminders_user_id", "user_id"),
        Index("ix_reminders_application_id", "application_id"),
        Index("ix_reminders_remind_at", "remind_at"),
        Index("ix_reminders_status", "status"),
        Index(
            "ix_reminders_user_status_remind_at",
            "user_id",
            "status",
            "remind_at",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    application_id: Mapped[int | None] = mapped_column(nullable=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    reminder_type: Mapped[str] = mapped_column(String(40), nullable=False)
    remind_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="pending",
        server_default="pending",
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
    )
    snoozed_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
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

    user: Mapped["User"] = relationship(
        back_populates="reminders",
        foreign_keys=[user_id],
    )
    application: Mapped["Application | None"] = relationship(
        back_populates="reminders",
        foreign_keys=[user_id, application_id],
        overlaps="user,reminders",
    )
