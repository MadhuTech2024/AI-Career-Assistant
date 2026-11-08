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
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.application import Application
    from app.models.user import User

INTERVIEW_TYPES = (
    "screening",
    "assessment",
    "technical",
    "hr",
    "managerial",
    "final",
    "other",
)
INTERVIEW_STATUSES = ("scheduled", "completed", "cancelled", "rescheduled")


class Interview(Base):
    __tablename__ = "interviews"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "application_id"],
            ["applications.user_id", "applications.id"],
            name="fk_interviews_user_application",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "interview_type IN "
            "('screening', 'assessment', 'technical', 'hr', 'managerial', "
            "'final', 'other')",
            name="valid_interview_type",
        ),
        CheckConstraint(
            "status IN ('scheduled', 'completed', 'cancelled', 'rescheduled')",
            name="valid_interview_status",
        ),
        UniqueConstraint(
            "application_id",
            "scheduled_start",
            "title",
            name="uq_interviews_application_start_title",
        ),
        Index("ix_interviews_user_id", "user_id"),
        Index("ix_interviews_application_id", "application_id"),
        Index("ix_interviews_scheduled_start", "scheduled_start"),
        Index(
            "ix_interviews_user_status_start",
            "user_id",
            "status",
            "scheduled_start",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    application_id: Mapped[int] = mapped_column(nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    interview_type: Mapped[str] = mapped_column(String(30), nullable=False)
    scheduled_start: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    scheduled_end: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
    )
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    interviewer_name: Mapped[str | None] = mapped_column(String(255))
    interviewer_email: Mapped[str | None] = mapped_column(String(320))
    meeting_url: Mapped[str | None] = mapped_column(String(2048))
    location: Mapped[str | None] = mapped_column(String(512))
    preparation_notes: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="scheduled",
        server_default="scheduled",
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
        back_populates="interviews",
        foreign_keys=[user_id],
    )
    application: Mapped["Application"] = relationship(
        back_populates="interviews",
        foreign_keys=[user_id, application_id],
        overlaps="user,interviews",
    )
