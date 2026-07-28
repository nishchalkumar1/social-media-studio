"""
app/tests/test_caption_service.py
───────────────────────────────────
Stage 2 tests: Caption generation service.

All tests mock the AIProvider so NO real API calls are made.
This keeps the test suite fast, deterministic, and offline-capable.

Tests:
    - Prompt assembly includes common + platform fragments
    - Each platform gets a unique prompt (no shared strings)
    - CaptionService returns dict mapping platform → caption
    - Unknown platform raises CaptionGenerationError
    - AI provider failure propagates as CaptionGenerationError
    - AIProvider ABC cannot be instantiated directly
    - GeminiProvider and OpenAIProvider implement the interface
    - Factory raises ValueError for unknown provider name
    - Long blog body is truncated in context
    - X caption enforcement via prompt (character limit instruction present)
"""
import os
import textwrap
from datetime import datetime, timezone, timedelta
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from app.core.exceptions import CaptionGenerationError
from app.services.ai_providers.base import AIProvider
from app.services.caption_service import CaptionService, _load_prompt_fragments


# ── Mock AI Provider ──────────────────────────────────────────────────────────

class MockAIProvider(AIProvider):
    """Deterministic mock that returns the platform name as caption."""

    def __init__(self, response: str = "mock caption", fail: bool = False):
        self._response = response
        self._fail = fail
        self.calls: list[str] = []   # Capture prompts for assertion

    @property
    def provider_name(self) -> str:
        return "mock/test"

    def generate_text(self, prompt: str) -> str:
        self.calls.append(prompt)
        if self._fail:
            raise CaptionGenerationError("Simulated AI failure")
        return self._response


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def mock_campaign():
    """Create a mock campaign object matching the ORM interface."""
    campaign = MagicMock()
    campaign.id = "test-campaign-id"
    campaign.title = "10 Tips for Better Python Code"
    campaign.body = "Python is a versatile and powerful programming language."
    campaign.url = "https://myblog.com/python-tips"
    return campaign


@pytest.fixture
def caption_service():
    """CaptionService with a deterministic mock provider."""
    provider = MockAIProvider(response="Generated caption text")
    return CaptionService(provider=provider)


@pytest.fixture
def capturing_service():
    """CaptionService whose provider captures all prompts sent to it."""
    provider = MockAIProvider(response="captured")
    svc = CaptionService(provider=provider)
    svc._mock_provider = provider  # expose for assertions
    return svc


# ── Prompt Loading Tests ───────────────────────────────────────────────────────

def test_prompt_fragments_load_successfully():
    """social.yaml must load without errors and contain required keys."""
    fragments = _load_prompt_fragments("prompts/social.yaml")
    assert "common" in fragments
    assert len(fragments["common"]) > 0


def test_prompt_fragments_contain_instagram():
    """social.yaml must have an 'instagram' fragment."""
    fragments = _load_prompt_fragments("prompts/social.yaml")
    assert "instagram" in fragments
    assert "Instagram" in fragments["instagram"]


def test_prompt_fragments_contain_x():
    """social.yaml must have an 'x' fragment."""
    fragments = _load_prompt_fragments("prompts/social.yaml")
    assert "x" in fragments
    assert "280" in fragments["x"]  # character limit must be mentioned


def test_missing_prompts_file_raises():
    """Loading from a non-existent path must raise FileNotFoundError."""
    with pytest.raises(FileNotFoundError):
        _load_prompt_fragments("prompts/does_not_exist.yaml")


# ── Caption Generation Tests ──────────────────────────────────────────────────

def test_generate_returns_dict(caption_service, mock_campaign):
    """generate_captions must return a dict keyed by platform name."""
    result = caption_service.generate_captions(mock_campaign, ["instagram"])
    assert isinstance(result, dict)
    assert "instagram" in result


def test_generate_captions_for_all_platforms(caption_service, mock_campaign):
    """Captions must be generated for every requested platform."""
    result = caption_service.generate_captions(mock_campaign, ["instagram", "x"])
    assert set(result.keys()) == {"instagram", "x"}


def test_each_platform_gets_unique_prompt(mock_campaign):
    """Instagram and X must receive different prompts (different fragments)."""
    provider = MockAIProvider(response="ok")
    svc = CaptionService(provider=provider)
    svc.generate_captions(mock_campaign, ["instagram", "x"])

    assert len(provider.calls) == 2
    instagram_prompt = provider.calls[0]
    x_prompt = provider.calls[1]
    # Prompts must differ (platform-specific fragments differ)
    assert instagram_prompt != x_prompt


def test_prompt_includes_common_fragment(mock_campaign):
    """Every prompt must include the common guidelines."""
    provider = MockAIProvider(response="ok")
    svc = CaptionService(provider=provider)
    svc.generate_captions(mock_campaign, ["instagram"])

    prompt = provider.calls[0]
    # Common fragment contains this phrase
    assert "social media copywriter" in prompt.lower()


def test_prompt_includes_platform_fragment(mock_campaign):
    """Instagram prompt must contain Instagram-specific instructions."""
    provider = MockAIProvider(response="ok")
    svc = CaptionService(provider=provider)
    svc.generate_captions(mock_campaign, ["instagram"])

    prompt = provider.calls[0]
    assert "Instagram" in prompt
    assert "hashtag" in prompt.lower()


def test_x_prompt_includes_character_limit(mock_campaign):
    """X prompt must mention the 280-character limit."""
    provider = MockAIProvider(response="ok")
    svc = CaptionService(provider=provider)
    svc.generate_captions(mock_campaign, ["x"])

    prompt = provider.calls[0]
    assert "280" in prompt


def test_prompt_includes_blog_title(mock_campaign):
    """Prompt must include the campaign blog title."""
    provider = MockAIProvider(response="ok")
    svc = CaptionService(provider=provider)
    svc.generate_captions(mock_campaign, ["instagram"])

    prompt = provider.calls[0]
    assert mock_campaign.title in prompt


def test_prompt_includes_blog_url(mock_campaign):
    """Prompt must include the campaign blog URL."""
    provider = MockAIProvider(response="ok")
    svc = CaptionService(provider=provider)
    svc.generate_captions(mock_campaign, ["instagram"])

    prompt = provider.calls[0]
    assert mock_campaign.url in prompt


def test_unknown_platform_raises_caption_error(caption_service, mock_campaign):
    """Requesting a platform with no YAML fragment must raise CaptionGenerationError."""
    with pytest.raises(CaptionGenerationError, match="No prompt fragment found"):
        caption_service.generate_captions(mock_campaign, ["tiktok"])


def test_ai_provider_failure_propagates(mock_campaign):
    """If the AI provider raises, CaptionGenerationError must propagate."""
    failing_provider = MockAIProvider(fail=True)
    svc = CaptionService(provider=failing_provider)

    with pytest.raises(CaptionGenerationError, match="Simulated AI failure"):
        svc.generate_captions(mock_campaign, ["instagram"])


def test_long_body_is_truncated(caption_service):
    """Blog body longer than 3000 chars must be truncated in the prompt."""
    provider = MockAIProvider(response="ok")
    svc = CaptionService(provider=provider)

    long_campaign = MagicMock()
    long_campaign.id = "long-body-id"
    long_campaign.title = "Long Article"
    long_campaign.body = "A" * 5000   # 5000 chars — over the 3000 limit
    long_campaign.url = "https://example.com"

    svc.generate_captions(long_campaign, ["instagram"])

    prompt = provider.calls[0]
    # Truncation marker must appear in the prompt
    assert "truncated" in prompt


def test_get_available_platforms_excludes_common(caption_service):
    """get_available_platforms() must not include 'common'."""
    platforms = caption_service.get_available_platforms()
    assert "common" not in platforms
    assert "instagram" in platforms
    assert "x" in platforms


# ── AIProvider Interface Tests ────────────────────────────────────────────────

def test_ai_provider_is_abstract():
    """AIProvider ABC must not be directly instantiable."""
    with pytest.raises(TypeError):
        AIProvider()  # type: ignore[abstract]


def test_mock_provider_implements_interface():
    """MockAIProvider must pass isinstance check against AIProvider."""
    provider = MockAIProvider()
    assert isinstance(provider, AIProvider)


# ── Factory Tests ─────────────────────────────────────────────────────────────

def test_factory_raises_for_unknown_provider():
    """create_ai_provider must raise ValueError for unsupported provider names."""
    from app.services.ai_providers.factory import create_ai_provider
    from app.core.settings import Settings

    fake_settings = MagicMock(spec=Settings)
    fake_settings.AI_PROVIDER = "unsupported_provider"

    with pytest.raises(ValueError, match="Unknown AI provider"):
        create_ai_provider(fake_settings)


def test_factory_creates_gemini_provider():
    """Factory must return a GeminiProvider when AI_PROVIDER=gemini."""
    from app.services.ai_providers.factory import create_ai_provider
    from app.services.ai_providers.gemini import GeminiProvider
    from app.core.settings import Settings

    fake_settings = MagicMock(spec=Settings)
    fake_settings.AI_PROVIDER = "gemini"
    fake_settings.GEMINI_API_KEY = "fake-key-for-test"

    with patch("app.services.ai_providers.gemini.genai", create=True), \
         patch("google.genai.Client", create=True):
        provider = create_ai_provider(fake_settings)

    assert isinstance(provider, GeminiProvider)


# ── API Integration Test (with mock provider) ─────────────────────────────────

def test_create_campaign_generates_captions(client):
    """POST /campaigns must return captions in the response when AI succeeds."""
    import json
    from datetime import timedelta

    # Inject a mock provider so no real Gemini call is made
    mock_provider = MockAIProvider(response="This is a test caption for the platform.")
    from app.api.deps import get_ai_provider
    client.app.dependency_overrides[get_ai_provider] = lambda: mock_provider

    form = {
        "title": "Caption Integration Test",
        "body": "Blog body content for testing caption generation.",
        "url": "https://example.com/caption-test",
        "platforms": json.dumps(["instagram", "x"]),
        "scheduled_at": (datetime.now(timezone.utc) + timedelta(days=7)).isoformat(),
    }
    response = client.post("/campaigns", data=form)

    # Restore
    del client.app.dependency_overrides[get_ai_provider]

    assert response.status_code == 201
    data = response.json()
    assert data["captions"] is not None
    assert "instagram" in data["captions"]
    assert "x" in data["captions"]


def test_create_campaign_ai_failure_returns_502(client):
    """POST /campaigns must return 502 if AI caption generation fails."""
    import json
    from datetime import timedelta
    from app.api.deps import get_ai_provider

    failing_provider = MockAIProvider(fail=True)
    client.app.dependency_overrides[get_ai_provider] = lambda: failing_provider

    form = {
        "title": "Failing Caption Test",
        "body": "Blog body content.",
        "url": "https://example.com/fail-test",
        "platforms": json.dumps(["instagram"]),
        "scheduled_at": (datetime.now(timezone.utc) + timedelta(days=7)).isoformat(),
    }
    response = client.post("/campaigns", data=form)

    del client.app.dependency_overrides[get_ai_provider]

    assert response.status_code == 502
