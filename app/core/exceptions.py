"""
app/core/exceptions.py
──────────────────────
Custom exception hierarchy for Social Media Studio.

All domain exceptions inherit from SocialStudioError so they can be caught
with a single handler in main.py while remaining individually distinguishable
for fine-grained handling in services.
"""


class SocialStudioError(Exception):
    """Base exception for all Social Media Studio domain errors."""


# ── Campaign ──────────────────────────────────────────────────────────────────

class CampaignNotFoundError(SocialStudioError):
    """Raised when a campaign lookup returns no result."""

    def __init__(self, campaign_id: str) -> None:
        super().__init__(f"Campaign '{campaign_id}' not found.")
        self.campaign_id = campaign_id


class InvalidStatusTransitionError(SocialStudioError):
    """Raised when an invalid campaign status transition is attempted.

    Example: attempting to move from 'published' back to 'draft'.
    """

    def __init__(self, from_status: str, to_status: str) -> None:
        super().__init__(
            f"Cannot transition campaign status from '{from_status}' to '{to_status}'."
        )
        self.from_status = from_status
        self.to_status = to_status


# ── Publishing ────────────────────────────────────────────────────────────────

class PublishError(SocialStudioError):
    """Raised when a platform publish operation fails permanently."""


class RateLimitError(SocialStudioError):
    """Raised when the platform returns HTTP 429.

    Carries the retry_after value (seconds) read from the Retry-After header.
    """

    def __init__(self, retry_after: int = 60) -> None:
        self.retry_after = retry_after
        super().__init__(f"Rate limited by platform. Retry after {retry_after}s.")


class DuplicatePublishError(SocialStudioError):
    """Raised when idempotency check detects the campaign was already published."""

    def __init__(self, idempotency_key: str) -> None:
        super().__init__(
            f"Campaign already published (idempotency_key='{idempotency_key}')."
        )
        self.idempotency_key = idempotency_key


# ── Security ──────────────────────────────────────────────────────────────────

class EncryptionError(SocialStudioError):
    """Raised when token encryption or decryption fails."""


class WebhookVerificationError(SocialStudioError):
    """Raised when an incoming webhook fails HMAC-SHA256 signature verification."""


# ── Media ─────────────────────────────────────────────────────────────────────

class ImageProcessingError(SocialStudioError):
    """Raised when Pillow fails to open, resize, or save an image variant."""


# ── AI ────────────────────────────────────────────────────────────────────────

class CaptionGenerationError(SocialStudioError):
    """Raised when the AI provider fails to return a valid caption."""
