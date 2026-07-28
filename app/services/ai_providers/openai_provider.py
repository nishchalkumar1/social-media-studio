"""
app/services/ai_providers/openai_provider.py
──────────────────────────────────────────────
OpenAI provider implementation (optional — activated via AI_PROVIDER=openai).

Uses the official openai SDK.
Default model: gpt-4o-mini (fast, cost-effective, strong at copywriting tasks)
"""
import logging

from app.core.exceptions import CaptionGenerationError
from app.services.ai_providers.base import AIProvider

logger = logging.getLogger(__name__)


class OpenAIProvider(AIProvider):
    """Generates text using the OpenAI Chat Completions API.

    Uses a system prompt / user message pattern for best instruction-following.
    """

    def __init__(self, api_key: str, model_name: str = "gpt-4o-mini") -> None:
        """Initialise the OpenAI provider.

        Args:
            api_key:    OpenAI API key (sk-...).
            model_name: Model to use (default: gpt-4o-mini).

        Raises:
            ValueError: If api_key is empty.
        """
        if not api_key:
            raise ValueError(
                "OPENAI_API_KEY is not set. Add it to your .env file."
            )
        # Import lazily so users without openai installed are not affected
        try:
            from openai import OpenAI
        except ImportError as exc:
            raise ImportError(
                "The 'openai' package is required to use AI_PROVIDER=openai. "
                "Run: pip install openai"
            ) from exc

        self._client = OpenAI(api_key=api_key)
        self._model_name = model_name
        logger.info("OpenAIProvider initialised with model=%s", model_name)

    @property
    def provider_name(self) -> str:
        return f"openai/{self._model_name}"

    def generate_text(self, prompt: str) -> str:
        """Send prompt to OpenAI and return the generated text.

        The full prompt is passed as the user message. The system message
        sets the assistant persona.

        Args:
            prompt: Complete assembled prompt string.

        Returns:
            Generated caption text.

        Raises:
            CaptionGenerationError: If OpenAI returns empty content or raises.
        """
        logger.debug("Sending prompt to OpenAI (length=%d chars)", len(prompt))
        try:
            response = self._client.chat.completions.create(
                model=self._model_name,
                messages=[
                    {
                        "role": "system",
                        "content": "You are a professional social media copywriter.",
                    },
                    {"role": "user", "content": prompt},
                ],
                temperature=0.7,
                max_tokens=1024,
            )

            choice = response.choices[0]
            text = (choice.message.content or "").strip()

            if not text:
                raise CaptionGenerationError(
                    "OpenAI returned empty content — check your prompt or quota."
                )

            logger.debug("OpenAI response received (length=%d chars)", len(text))
            return text

        except CaptionGenerationError:
            raise
        except Exception as exc:
            logger.exception("OpenAI API call failed: %s", exc)
            raise CaptionGenerationError(f"OpenAI API error: {exc}") from exc
