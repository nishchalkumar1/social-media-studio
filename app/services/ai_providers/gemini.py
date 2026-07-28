"""
app/services/ai_providers/gemini.py
─────────────────────────────────────
Google Gemini AI provider implementation.

Uses the new google-genai SDK (google.genai), which replaced google.generativeai.
Default model: gemini-2.0-flash-001
"""
import logging

from app.core.exceptions import CaptionGenerationError
from app.services.ai_providers.base import AIProvider

logger = logging.getLogger(__name__)


class GeminiProvider(AIProvider):
    """Generates text using the Google Gemini API (google.genai SDK).

    Configured once at instantiation. Thread-safe for concurrent requests.
    """

    def __init__(self, api_key: str, model_name: str = "gemini-2.0-flash-001") -> None:
        """Initialise the Gemini provider.

        Args:
            api_key:    Google AI Studio API key.
            model_name: Gemini model to use.

        Raises:
            ValueError: If api_key is empty.
        """
        if not api_key:
            raise ValueError(
                "GEMINI_API_KEY is not set. Add it to your .env file."
            )
        try:
            from google import genai
            from google.genai import types as genai_types
        except ImportError as exc:
            raise ImportError(
                "google-genai package not found. Run: pip install google-genai"
            ) from exc

        self._client = genai.Client(api_key=api_key)
        self._model_name = model_name
        self._genai_types = genai_types
        logger.info("GeminiProvider initialised with model=%s", model_name)

    @property
    def provider_name(self) -> str:
        return f"gemini/{self._model_name}"

    def generate_text(self, prompt: str) -> str:
        """Send prompt to Gemini and return the generated text.

        Args:
            prompt: Complete assembled prompt string.

        Returns:
            Generated caption text.

        Raises:
            CaptionGenerationError: If Gemini returns empty content or raises.
        """
        logger.debug("Sending prompt to Gemini (length=%d chars)", len(prompt))
        try:
            response = self._client.models.generate_content(
                model=self._model_name,
                contents=prompt,
            )

            if not response.text:
                raise CaptionGenerationError(
                    "Gemini returned empty content — prompt may have been filtered."
                )

            text = response.text.strip()
            logger.debug("Gemini response received (length=%d chars)", len(text))
            return text

        except CaptionGenerationError:
            raise
        except Exception as exc:
            logger.exception("Gemini API call failed: %s", exc)
            raise CaptionGenerationError(f"Gemini API error: {exc}") from exc
