"""
app/adapters/x.py
─────────────────
X (Twitter) HTTP client adapter for the fake social platform.
"""
import logging
from typing import Any

import httpx

from app.adapters.base import PlatformAdapter
from app.core.exceptions import DuplicatePublishError, PublishError, RateLimitError
from app.core.settings import Settings

logger = logging.getLogger(__name__)


class XAdapter(PlatformAdapter):
    """Adapter for the X (Twitter) fake platform API."""

    def __init__(self, settings: Settings) -> None:
        self.base_url = settings.FAKE_PLATFORM_BASE_URL.rstrip("/")
        self.endpoint = f"{self.base_url}/api/x/tweet"

    @property
    def platform_name(self) -> str:
        return "x"

    def publish(
        self,
        token: str,
        caption: str,
        image_path: str | None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        """Post to fake X. Image is optional."""
        headers = {
            "Authorization": f"Bearer {token}",
        }
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key

        data = {"text": caption}
        files = None

        try:
            if image_path:
                # Need to use a context manager for the file if present
                f = open(image_path, "rb")
                files = {"media": ("x.jpg", f, "image/jpeg")}
            else:
                f = None

            try:
                with httpx.Client(timeout=10.0) as client:
                    if files:
                        response = client.post(self.endpoint, headers=headers, data=data, files=files)
                    else:
                        response = client.post(self.endpoint, headers=headers, data=data)
            finally:
                if f is not None:
                    f.close()
            
            return self._handle_response(response)

        except FileNotFoundError as exc:
            raise PublishError(f"Image file not found: {image_path}") from exc
        except httpx.RequestError as exc:
            raise PublishError(f"Network error connecting to X mock: {exc}") from exc

    def _handle_response(self, response: httpx.Response) -> dict[str, Any]:
        """Handle HTTP status codes and map to domain exceptions."""
        if response.status_code == 200 or response.status_code == 201:
            data = response.json()
            return {
                "platform_post_id": data.get("id", "unknown"),
                "published_url": data.get("url", ""),
                "raw_response": data,
            }
        
        if response.status_code == 429:
            retry_after = int(response.headers.get("Retry-After", 60))
            raise RateLimitError(retry_after=retry_after)
            
        if response.status_code == 409:
            key = response.headers.get("Idempotency-Key", "unknown")
            raise DuplicatePublishError(idempotency_key=key)

        # Catch-all for other errors (4xx, 5xx)
        error_msg = f"X publish failed: HTTP {response.status_code} - {response.text}"
        logger.error(error_msg)
        raise PublishError(error_msg)
