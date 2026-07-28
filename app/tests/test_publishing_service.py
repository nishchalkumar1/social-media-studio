"""
app/tests/test_publishing_service.py
────────────────────────────────────
Unit tests for the PublishingService.
"""
import pytest
from unittest.mock import MagicMock, patch
from datetime import datetime, timezone

from app.core.exceptions import PublishError, RateLimitError, DuplicatePublishError
from app.models.campaign import Campaign, CampaignPlatform, CampaignStatus
from app.services.publishing_service import PublishingService
from app.core.settings import Settings


@pytest.fixture
def fake_settings():
    settings = Settings()
    settings.MAX_PUBLISH_RETRIES = 3
    settings.STORAGE_BASE_DIR = "/fake/storage"
    return settings


@pytest.fixture
def mock_db():
    db = MagicMock()
    return db


@pytest.fixture
def mock_campaign():
    c = Campaign(
        id="camp_123",
        status=CampaignStatus.SCHEDULED,
        captions={"instagram": "caption 1", "x": "caption 2"},
        source_image_path="/fake/storage/uploads/camp_123/source.jpg"
    )
    
    cp_insta = CampaignPlatform(
        campaign_id="camp_123", platform="instagram", status="pending", attempt_number=0
    )
    cp_x = CampaignPlatform(
        campaign_id="camp_123", platform="x", status="pending", attempt_number=0
    )
    
    c.platforms = [cp_insta, cp_x]
    return c


@patch("app.services.publishing_service.get_adapter")
@patch("os.path.exists", return_value=True)
def test_publish_campaign_success(mock_exists, mock_get_adapter, mock_db, mock_campaign, fake_settings):
    """Test successful publish sets status to published for platforms and campaign."""
    # Setup mock DB to return our campaign
    mock_db.query().filter_by().with_for_update().first.return_value = mock_campaign
    mock_db.query().get.return_value = mock_campaign

    # Setup mock adapters
    mock_insta_adapter = MagicMock()
    mock_insta_adapter.publish.return_value = {"platform_post_id": "1", "published_url": "url1"}
    
    mock_x_adapter = MagicMock()
    mock_x_adapter.publish.return_value = {"platform_post_id": "2", "published_url": "url2"}

    # Return correct adapter based on platform name
    mock_get_adapter.side_effect = lambda platform, settings: mock_insta_adapter if platform == "instagram" else mock_x_adapter

    service = PublishingService(mock_db, fake_settings)
    service.publish_campaign("camp_123", "fake-token")

    assert mock_campaign.status == CampaignStatus.PUBLISHED
    
    assert mock_campaign.platforms[0].status == "published"
    assert mock_campaign.platforms[0].platform_post_id == "1"
    
    assert mock_campaign.platforms[1].status == "published"
    assert mock_campaign.platforms[1].platform_post_id == "2"

    assert mock_db.commit.call_count >= 3


@patch("app.services.publishing_service.get_adapter")
@patch("os.path.exists", return_value=True)
def test_publish_campaign_partial_failure(mock_exists, mock_get_adapter, mock_db, mock_campaign, fake_settings):
    """Test when one platform fails, campaign is marked as FAILED but other platforms succeed."""
    mock_db.query().filter_by().with_for_update().first.return_value = mock_campaign
    mock_db.query().get.return_value = mock_campaign

    mock_insta_adapter = MagicMock()
    mock_insta_adapter.publish.side_effect = PublishError("Perm fail")
    
    mock_x_adapter = MagicMock()
    mock_x_adapter.publish.return_value = {"platform_post_id": "2"}

    mock_get_adapter.side_effect = lambda platform, settings: mock_insta_adapter if platform == "instagram" else mock_x_adapter

    service = PublishingService(mock_db, fake_settings)
    service.publish_campaign("camp_123", "fake-token")

    # Overall campaign failed because Insta failed
    assert mock_campaign.status == CampaignStatus.FAILED
    
    assert mock_campaign.platforms[0].status == "failed"
    assert "Perm fail" in mock_campaign.platforms[0].error_message
    
    assert mock_campaign.platforms[1].status == "published"


@patch("app.services.publishing_service.get_adapter")
def test_publish_campaign_skips_already_published(mock_get_adapter, mock_db, mock_campaign, fake_settings):
    """Test that idempotency skips already published platforms."""
    mock_campaign.platforms[0].status = "published"  # Insta already published

    mock_db.query().filter_by().with_for_update().first.return_value = mock_campaign
    mock_db.query().get.return_value = mock_campaign

    mock_x_adapter = MagicMock()
    mock_x_adapter.publish.return_value = {"platform_post_id": "2"}
    mock_get_adapter.return_value = mock_x_adapter

    service = PublishingService(mock_db, fake_settings)
    service.publish_campaign("camp_123", "fake-token")

    # Insta adapter should not have been called
    mock_get_adapter.assert_called_once_with("x", fake_settings)
    assert mock_campaign.platforms[0].attempt_number == 0 # no new attempt
    assert mock_campaign.platforms[1].attempt_number == 1
    assert mock_campaign.status == CampaignStatus.PUBLISHED


@patch("app.services.publishing_service.get_adapter")
@patch("os.path.exists", return_value=True)
def test_publish_campaign_rate_limit(mock_exists, mock_get_adapter, mock_db, mock_campaign, fake_settings):
    """Test RateLimitError sets status to failed and http_status to 429."""
    mock_db.query().filter_by().with_for_update().first.return_value = mock_campaign
    mock_db.query().get.return_value = mock_campaign

    mock_insta_adapter = MagicMock()
    mock_insta_adapter.publish.side_effect = RateLimitError(120)
    mock_get_adapter.return_value = mock_insta_adapter

    # Remove X platform to simplify
    mock_campaign.platforms.pop()

    service = PublishingService(mock_db, fake_settings)
    service.publish_campaign("camp_123", "fake-token")

    assert mock_campaign.status == CampaignStatus.FAILED
    assert mock_campaign.platforms[0].status == "failed"
    assert mock_campaign.platforms[0].http_status == 429
