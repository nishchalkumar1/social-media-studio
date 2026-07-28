"""
app/adapters/base.py
────────────────────
Abstract base class for all social media platform adapters.
"""
from abc import ABC, abstractmethod


class PlatformAdapter(ABC):
    """Interface for posting content to a social media platform."""

    @property
    @abstractmethod
    def platform_name(self) -> str:
        """Name of the platform (e.g., 'instagram', 'x')."""
        pass

    @abstractmethod
    def publish(
        self,
        token: str,
        caption: str,
        image_path: str | None,
        idempotency_key: str | None = None,
    ) -> dict:
        """Publish a post to the platform.

        Args:
            token:           Decrypted OAuth token for the user.
            caption:         The generated text content.
            image_path:      Absolute path to the platform-specific image variant (if any).
            idempotency_key: Unique key (e.g., campaign_id) to prevent duplicate posts.

        Returns:
            A dictionary containing platform response data:
                - 'platform_post_id': The ID returned by the platform.
                - 'published_url': URL to view the post.
                - 'raw_response': Full JSON response from the platform.

        Raises:
            app.core.exceptions.PublishError: On permanent failures (4xx, 5xx).
            app.core.exceptions.RateLimitError: On HTTP 429.
            app.core.exceptions.DuplicatePublishError: If the idempotency key was already processed.
        """
        pass
