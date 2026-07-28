"""
app/services/ai_providers/factory.py
──────────────────────────────────────
Factory function that constructs the correct AIProvider from settings.

This is the ONLY place in the codebase that imports concrete provider classes.
All other code depends on the AIProvider ABC, satisfying DIP.
"""
import logging

from app.core.settings import Settings
from app.services.ai_providers.base import AIProvider

logger = logging.getLogger(__name__)


def create_ai_provider(settings: Settings) -> AIProvider:
    """Build and return the configured AI provider.

    Reads AI_PROVIDER from settings and instantiates the matching class.
    Adding a new provider (e.g. 'anthropic') requires only adding a new
    elif branch here — no changes elsewhere.

    Args:
        settings: Application settings instance.

    Returns:
        Concrete AIProvider instance ready for use.

    Raises:
        ValueError: If AI_PROVIDER is set to an unknown value.
    """
    provider_name = settings.AI_PROVIDER.lower()
    logger.info("Initialising AI provider: %s", provider_name)

    if provider_name == "gemini":
        from app.services.ai_providers.gemini import GeminiProvider
        return GeminiProvider(api_key=settings.GEMINI_API_KEY)

    elif provider_name == "openai":
        from app.services.ai_providers.openai_provider import OpenAIProvider
        return OpenAIProvider(api_key=settings.OPENAI_API_KEY)

    elif provider_name == "mock":
        from app.services.ai_providers.mock import MockProvider
        return MockProvider()

    elif provider_name == "groq":
        from app.services.ai_providers.groq_provider import GroqProvider
        return GroqProvider(api_key=settings.GROQ_API_KEY)

    else:
        raise ValueError(
            f"Unknown AI provider: '{provider_name}'. "
            f"Set AI_PROVIDER to 'gemini', 'openai', or 'mock' in your .env file."
        )
