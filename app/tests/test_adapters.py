"""
app/tests/test_adapters.py
──────────────────────────
Unit tests for social platform HTTP adapters.
"""
import pytest
import respx
import httpx

from app.adapters.factory import get_adapter
from app.adapters.instagram import InstagramAdapter
from app.adapters.x import XAdapter
from app.core.exceptions import DuplicatePublishError, PublishError, RateLimitError
from app.core.settings import Settings


@pytest.fixture
def fake_settings():
    settings = Settings()
    settings.FAKE_PLATFORM_BASE_URL = "http://mock-server:9000"
    return settings


@pytest.fixture
def dummy_image(tmp_path):
    img = tmp_path / "test.jpg"
    img.write_bytes(b"fake-image-data")
    return str(img)


def test_factory_returns_correct_adapters(fake_settings):
    assert isinstance(get_adapter("instagram", fake_settings), InstagramAdapter)
    assert isinstance(get_adapter("x", fake_settings), XAdapter)


def test_factory_raises_value_error_for_unknown_platform(fake_settings):
    with pytest.raises(ValueError, match="Unknown platform adapter"):
        get_adapter("linkedin", fake_settings)


# ── Instagram Adapter Tests ───────────────────────────────────────────────────

@respx.mock
def test_instagram_publish_success(fake_settings, dummy_image):
    adapter = get_adapter("instagram", fake_settings)
    
    # Mock the HTTP endpoint
    route = respx.post(f"{fake_settings.FAKE_PLATFORM_BASE_URL}/api/instagram/post").mock(
        return_value=httpx.Response(201, json={"id": "insta_123", "url": "http://insta/123"})
    )

    result = adapter.publish(
        token="test-token",
        caption="Hello Insta",
        image_path=dummy_image,
        idempotency_key="camp-123",
    )

    assert route.called
    assert result["platform_post_id"] == "insta_123"
    assert result["published_url"] == "http://insta/123"

    # Verify request headers/data
    request = route.calls.last.request
    assert request.headers["Authorization"] == "Bearer test-token"
    assert request.headers["Idempotency-Key"] == "camp-123"


def test_instagram_raises_error_if_no_image(fake_settings):
    adapter = get_adapter("instagram", fake_settings)
    with pytest.raises(PublishError, match="requires an image"):
        adapter.publish(token="tok", caption="text", image_path=None)


@respx.mock
def test_instagram_raises_rate_limit_error(fake_settings, dummy_image):
    adapter = get_adapter("instagram", fake_settings)
    respx.post(f"{fake_settings.FAKE_PLATFORM_BASE_URL}/api/instagram/post").mock(
        return_value=httpx.Response(429, headers={"Retry-After": "120"})
    )

    with pytest.raises(RateLimitError) as exc:
        adapter.publish(token="tok", caption="text", image_path=dummy_image)
    
    assert exc.value.retry_after == 120


@respx.mock
def test_instagram_raises_duplicate_publish_error(fake_settings, dummy_image):
    adapter = get_adapter("instagram", fake_settings)
    respx.post(f"{fake_settings.FAKE_PLATFORM_BASE_URL}/api/instagram/post").mock(
        return_value=httpx.Response(409, headers={"Idempotency-Key": "camp-123"})
    )

    with pytest.raises(DuplicatePublishError) as exc:
        adapter.publish(token="tok", caption="text", image_path=dummy_image)
    
    assert exc.value.idempotency_key == "camp-123"


# ── X Adapter Tests ───────────────────────────────────────────────────────────

@respx.mock
def test_x_publish_text_only_success(fake_settings):
    adapter = get_adapter("x", fake_settings)
    route = respx.post(f"{fake_settings.FAKE_PLATFORM_BASE_URL}/api/x/tweet").mock(
        return_value=httpx.Response(200, json={"id": "x_123", "url": "http://x/123"})
    )

    result = adapter.publish(
        token="test-token",
        caption="Hello X",
        image_path=None,  # No image
    )

    assert route.called
    assert result["platform_post_id"] == "x_123"
    assert result["published_url"] == "http://x/123"


@respx.mock
def test_x_publish_with_image_success(fake_settings, dummy_image):
    adapter = get_adapter("x", fake_settings)
    route = respx.post(f"{fake_settings.FAKE_PLATFORM_BASE_URL}/api/x/tweet").mock(
        return_value=httpx.Response(201, json={"id": "x_456", "url": "http://x/456"})
    )

    result = adapter.publish(
        token="test-token",
        caption="Hello X",
        image_path=dummy_image,
    )

    assert route.called
    assert result["platform_post_id"] == "x_456"
