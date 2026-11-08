from datetime import datetime
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    JSON,
    LargeBinary,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class GmailAccount(Base):
    __tablename__ = "gmail_accounts"
    __table_args__ = (
        UniqueConstraint("user_id", name="uq_gmail_accounts_user_id"),
        CheckConstraint(
            "length(nonce) = 12",
            name="nonce_aes_gcm_length",
        ),
        CheckConstraint(
            "length(encrypted_refresh_token) >= 16",
            name="encrypted_refresh_token_has_tag",
        ),
        CheckConstraint(
            "length(trim(key_version)) > 0",
            name="key_version_not_empty",
        ),
        Index("ix_gmail_accounts_key_version", "key_version"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    encrypted_refresh_token: Mapped[bytes] = mapped_column(
        LargeBinary,
        nullable=False,
    )
    nonce: Mapped[bytes] = mapped_column(LargeBinary(length=12), nullable=False)
    key_version: Mapped[str] = mapped_column(String(64), nullable=False)
    granted_scopes: Mapped[list[str]] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=False,
    )
    connected_at: Mapped[datetime] = mapped_column(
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

    user: Mapped["User"] = relationship(back_populates="gmail_account")
