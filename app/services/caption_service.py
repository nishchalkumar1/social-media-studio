"""
app/services/caption_service.py
─────────────────────────────────
Caption generation service using prompt fragment composition.

Architecture:
    - Loads prompt fragments from prompts/social.yaml ONCE at instantiation
    - Assembles final prompt: common_fragment + platform_fragment + content_context
    - Delegates text generation to the injected AIProvider (DIP)
    - Returns a dict mapping platform → caption string
    - Zero duplicated prompt strings — single YAML source of truth

Extensibility:
    - New platform: add a key in social.yaml, no code changes needed
    - New AI provider: implement AIProvider ABC, update factory.py
"""
import logging
import os
from functools import lru_cache
from typing import TYPE_CHECKING

import yaml

from app.core.exceptions import CaptionGenerationError
from app.core.logging import campaign_id_var, platform_var
from app.services.ai_providers.base import AIProvider

if TYPE_CHECKING:
    from app.models.campaign import Campaign

logger = logging.getLogger(__name__)

# Default path to the prompt fragments file
_DEFAULT_PROMPTS_PATH = os.path.join(
    os.path.dirname(__file__), "..", "..", "prompts", "social.yaml"
)


def _load_prompt_fragments(prompts_path: str) -> dict[str, str]:
    """Load and parse the YAML prompt fragment file.

    Args:
        prompts_path: Absolute or relative path to social.yaml.

    Returns:
        Dict mapping fragment name → prompt string.

    Raises:
        FileNotFoundError: If the prompts file doesn't exist.
        CaptionGenerationError: If the YAML is malformed.
    """
    abs_path = os.path.abspath(prompts_path)
    if not os.path.exists(abs_path):
        raise FileNotFoundError(
            f"Prompt fragments file not found: {abs_path}. "
            f"Ensure 'prompts/social.yaml' exists in the project root."
        )

    with open(abs_path, "r", encoding="utf-8") as f:
        try:
            fragments = yaml.safe_load(f)
        except yaml.YAMLError as exc:
            raise CaptionGenerationError(
                f"Failed to parse prompt fragments YAML: {exc}"
            ) from exc

    if not isinstance(fragments, dict):
        raise CaptionGenerationError(
            "prompts/social.yaml must contain a YAML mapping at the top level."
        )

    required_keys = {"common"}
    missing = required_keys - set(fragments.keys())
    if missing:
        raise CaptionGenerationError(
            f"prompts/social.yaml is missing required keys: {missing}"
        )

    logger.info(
        "Loaded prompt fragments: %s", list(fragments.keys())
    )
    return fragments


class CaptionService:
    """Generates platform-specific captions for a campaign.

    Accepts an AIProvider via constructor injection so the service is
    completely decoupled from specific AI SDKs and is easily mockable in tests.

    Usage:
        provider = create_ai_provider(settings)
        service = CaptionService(provider)
        captions = service.generate_captions(campaign, ["instagram", "x"])
        # {"instagram": "...", "x": "..."}
    """

    def __init__(
        self,
        provider: AIProvider,
        prompts_path: str = _DEFAULT_PROMPTS_PATH,
    ) -> None:
        """Initialise CaptionService.

        Args:
            provider:     Concrete AIProvider instance (Gemini, OpenAI, etc.).
            prompts_path: Path to the social.yaml prompt fragments file.
        """
        self._provider = provider
        self._fragments = _load_prompt_fragments(prompts_path)
        logger.info(
            "CaptionService ready (provider=%s)", self._provider.provider_name
        )

    # ── Public API ────────────────────────────────────────────────────────────

    def generate_captions(
        self, campaign: "Campaign", platforms: list[str]
    ) -> dict[str, str]:
        """Generate captions for all requested platforms.

        For each platform:
        1. Assemble: common_fragment + platform_fragment + content_context
        2. Call provider.generate_text(prompt)
        3. Collect result

        Args:
            campaign:  Campaign ORM instance (reads title, body, url).
            platforms: List of platform names (must have matching YAML fragments).

        Returns:
            Dict mapping platform_name → generated_caption_string.

        Raises:
            CaptionGenerationError: If any platform generation fails.
        """
        campaign_id_var.set(campaign.id)
        logger.info(
            "Generating captions for campaign_id=%s platforms=%s provider=%s",
            campaign.id,
            platforms,
            self._provider.provider_name,
        )

        content_context = self._build_content_context(campaign)
        captions: dict[str, str] = {}

        for platform in platforms:
            platform_var.set(platform)
            try:
                caption = self._generate_for_platform(platform, content_context)
                captions[platform] = caption
                logger.info(
                    "Caption generated for platform=%s length=%d",
                    platform,
                    len(caption),
                )
            except CaptionGenerationError:
                raise
            finally:
                platform_var.set("-")

        return captions

    # ── Private Helpers ───────────────────────────────────────────────────────

    def _generate_for_platform(self, platform: str, content_context: str) -> str:
        """Assemble prompt and generate caption for a single platform.

        Args:
            platform:        Platform name (e.g. 'instagram', 'x').
            content_context: Pre-built content context string.

        Returns:
            Generated caption string.

        Raises:
            CaptionGenerationError: If the platform fragment is missing or AI fails.
        """
        platform_fragment = self._fragments.get(platform)
        if platform_fragment is None:
            raise CaptionGenerationError(
                f"No prompt fragment found for platform '{platform}' in "
                f"prompts/social.yaml. Add a '{platform}:' key to enable it."
            )

        # ── Prompt Assembly ───────────────────────────────────────────────────
        # Pattern: common guidelines + platform rules + content to work with
        # Each section separated by a blank line for clarity.
        prompt = (
            f"{self._fragments['common'].strip()}"
            f"\n\n"
            f"{platform_fragment.strip()}"
            f"\n\n"
            f"---\n"
            f"{content_context}"
        )

        logger.debug(
            "Prompt assembled for platform=%s total_length=%d",
            platform,
            len(prompt),
        )
        return self._provider.generate_text(prompt)

    def _build_content_context(self, campaign: "Campaign") -> str:
        """Build the content context section from campaign fields.

        This section is appended after the prompt guidelines so the AI
        has the blog content to work with.

        Args:
            campaign: Campaign ORM instance.

        Returns:
            Formatted content context string.
        """
        # Truncate body to avoid exceeding model context limits
        body_preview = campaign.body[:3000]
        if len(campaign.body) > 3000:
            body_preview += "\n... [content truncated]"

        return (
            f"Blog Title: {campaign.title}\n"
            f"Blog URL: {campaign.url}\n\n"
            f"Blog Content:\n{body_preview}"
        )

    def get_available_platforms(self) -> list[str]:
        """Return the list of platforms that have prompt fragments defined.

        Excludes the 'common' key which is a shared guideline, not a platform.
        """
        return [key for key in self._fragments if key != "common"]
