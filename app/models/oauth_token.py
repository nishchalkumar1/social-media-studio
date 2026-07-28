"""
app/models/oauth_token.py
─────────────────────────
ORM model for storing encrypted OAuth tokens.
"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, String, LargeBinary, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base


class OAuthToken(Base):
    """Stores user authentication tokens for external platforms.
    
    Tokens are encrypted using AES-GCM (via Fernet) before being saved.
    """
    __tablename__ = "oauth_tokens"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    platform: Mapped[str] = mapped_column(String(50), nullable=False, unique=True, index=True)
    encrypted_token: Mapped[str] = mapped_column(Text, nullable=False)
    
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    def __repr__(self) -> str:
        return f"<OAuthToken platform={self.platform!r}>"
