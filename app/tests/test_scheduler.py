"""
app/tests/test_scheduler.py
───────────────────────────
Integration tests for the APScheduler background polling job.
"""
import pytest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from app.models.campaign import Campaign, CampaignStatus
from app.services.scheduler import check_and_publish_due_campaigns


def test_check_and_publish_due_campaigns_queues_and_publishes(db_session, monkeypatch):
    """Test that due scheduled campaigns are picked up and published."""
    now = datetime.now(timezone.utc)
    
    # 1. Due campaign (scheduled in the past)
    due_campaign = Campaign(
        title="Due", body="body", url="url", 
        status=CampaignStatus.SCHEDULED, 
        scheduled_at=now - timedelta(minutes=5)
    )
    
    # 2. Future campaign (not due yet)
    future_campaign = Campaign(
        title="Future", body="body", url="url", 
        status=CampaignStatus.SCHEDULED, 
        scheduled_at=now + timedelta(days=1)
    )
    
    # 3. Draft campaign (due time passed but not scheduled)
    draft_campaign = Campaign(
        title="Draft", body="body", url="url", 
        status=CampaignStatus.DRAFT, 
        scheduled_at=now - timedelta(minutes=5)
    )
    
    db_session.add_all([due_campaign, future_campaign, draft_campaign])
    db_session.commit()

    # Mock the publishing service
    with patch("app.services.scheduler.PublishingService") as MockPubService:
        mock_instance = MockPubService.return_value
        
        # Override SessionLocal to yield our test db_session
        with patch("app.services.scheduler.SessionLocal", return_value=db_session):
            # Because we use the same db_session, we must prevent db.close() in finally block
            # from closing our test session.
            with patch.object(db_session, "close"):
                check_and_publish_due_campaigns()

    # Check that only due_campaign was sent to PublishingService
    mock_instance.publish_campaign.assert_called_once_with(due_campaign.id, "fake-oauth-token")
    
    # Check status transitions
    db_session.refresh(due_campaign)
    assert due_campaign.status == CampaignStatus.QUEUED
    
    db_session.refresh(future_campaign)
    assert future_campaign.status == CampaignStatus.SCHEDULED
    
    db_session.refresh(draft_campaign)
    assert draft_campaign.status == CampaignStatus.DRAFT
