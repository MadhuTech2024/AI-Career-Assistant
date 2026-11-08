from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class GmailOAuthState(Base):
    __tablename__ = "gmail_oauth_states"
    __table_args__ = (
        UniqueConstraint("state_hash", name="uq_gmail_oauth_states_state_hash"),
        CheckConstraint(
            "length(state_hash) = 64",
            name="state_hash_sha256_length",
        ),
        CheckConstraint(
            "expires_at > created_at",
            name="expires_after_created",
        ),
        Index("ix_gmail_oauth_states_user_id", "user_id"),
        Index("ix_gmail_oauth_states_expires_at", "expires_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    state_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    consumed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
    )

    user: Mapped["User"] = relationship(back_populates="gmail_oauth_states")
