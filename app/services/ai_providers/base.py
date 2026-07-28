"""
app/services/ai_providers/base.py
──────────────────────────────────
Abstract interface for AI text generation providers.

Following the Dependency Inversion Principle:
- CaptionService depends on AIProvider (abstract)
- Never depends on GeminiProvider or OpenAIProvider directly
- Swapping providers requires zero changes to CaptionService
"""
from abc import ABC, abstractmethod


class AIProvider(ABC):
    """Abstract AI text generation provider.

    Any class implementing this interface can be used by CaptionService
    without any changes to the service or API layer.
    """

    @abstractmethod
    def generate_text(self, prompt: str) -> str:
        """Generate text from a prompt string.

        Args:
            prompt: Complete prompt to send to the AI model.

        Returns:
            Generated text as a plain string.

        Raises:
            CaptionGenerationError: If the provider fails or returns empty content.
        """
        ...

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Human-readable name of this provider (for logging)."""
        ...
