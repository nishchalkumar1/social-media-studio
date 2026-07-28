"""
app/services/ai_providers/groq_provider.py
────────────────────────────────────────────
Groq provider implementation (activated via AI_PROVIDER=groq).
Uses the official openai SDK pointing to Groq's API base URL.
Default model: llama-3.3-70b-versatile (very fast, excellent reasoning)
"""
import logging

from app.core.exceptions import CaptionGenerationError
from app.services.ai_providers.base import AIProvider

logger = logging.getLogger(__name__)


class GroqProvider(AIProvider):
    """Generates text using Groq's LPU API (via OpenAI SDK compat)."""

    def __init__(self, api_key: str, model_name: str = "llama-3.3-70b-versatile") -> None:
        if not api_key:
            raise ValueError(
                "GROQ_API_KEY is not set. Add it to your .env file."
            )
        try:
            from openai import OpenAI
        except ImportError as exc:
            raise ImportError(
                "The 'openai' package is required to use AI_PROVIDER=groq. "
                "Run: pip install openai"
            ) from exc

        # Point the OpenAI client to Groq's OpenAI-compatible endpoint
        self._client = OpenAI(
            api_key=api_key,
            base_url="https://api.groq.com/openai/v1"
        )
        self._model_name = model_name
        logger.info("GroqProvider initialised with model=%s", model_name)

    @property
    def provider_name(self) -> str:
        return f"groq/{self._model_name}"

    def generate_text(self, prompt: str) -> str:
        logger.debug("Sending prompt to Groq (length=%d chars)", len(prompt))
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
                    "Groq returned empty content — check your prompt or quota."
                )

            logger.debug("Groq response received (length=%d chars)", len(text))
            return text

        except CaptionGenerationError:
            raise
        except Exception as exc:
            logger.exception("Groq API call failed: %s", exc)
            raise CaptionGenerationError(f"Groq API error: {exc}") from exc
