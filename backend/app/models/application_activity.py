from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    JSON,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.application import Application
    from app.models.user import User

APPLICATION_ACTIVITY_TYPES = (
    "application_created",
    "status_changed",
    "interview_scheduled",
    "interview_rescheduled",
    "interview_completed",
    "interview_cancelled",
    "reminder_created",
    "reminder_completed",
    "reminder_rescheduled",
    "reminder_cancelled",
    "reminder_updated",
    "note_added",
    "offer_received",
    "application_rejected",
    "application_withdrawn",
    "application_archived",
    "application_restored",
)


class ApplicationActivity(Base):
    __tablename__ = "application_activities"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "application_id"],
            ["applications.user_id", "applications.id"],
            name="fk_application_activities_user_application",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "event_type IN "
            "('application_created', 'status_changed', 'interview_scheduled', "
            "'interview_rescheduled', 'interview_completed', "
            "'interview_cancelled', 'reminder_created', 'reminder_completed', "
            "'reminder_rescheduled', 'reminder_cancelled', 'reminder_updated', "
            "'note_added', 'offer_received', 'application_rejected', "
            "'application_withdrawn', 'application_archived', "
            "'application_restored')",
            name="valid_event_type",
        ),
        Index("ix_application_activities_application_id", "application_id"),
        Index("ix_application_activities_user_id", "user_id"),
        Index("ix_application_activities_created_at", "created_at"),
        Index(
            "ix_application_activities_application_created",
            "application_id",
            "created_at",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    application_id: Mapped[int] = mapped_column(nullable=False)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    event_metadata: Mapped[dict[str, object] | None] = mapped_column(
        "metadata",
        JSON,
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    user: Mapped["User"] = relationship(
        back_populates="application_activities",
        foreign_keys=[user_id],
    )
    application: Mapped["Application"] = relationship(
        back_populates="activities",
        foreign_keys=[user_id, application_id],
        overlaps="user,application_activities",
    )
