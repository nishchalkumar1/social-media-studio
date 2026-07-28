"""
app/tests/test_webhooks.py
──────────────────────────
Integration tests for webhook callback endpoints.
"""
import hmac
import hashlib
import json
import pytest

from app.models.campaign import Campaign, CampaignPlatform, CampaignStatus


@pytest.fixture
def webhook_client(client, monkeypatch):
    """Client with WEBHOOK_SECRET hardcoded for tests."""
    from app.core.settings import get_settings
    settings = get_settings()
    monkeypatch.setattr(settings, "WEBHOOK_SECRET", "test-secret")
    return client


def generate_signature(payload: dict, secret: str = "test-secret") -> str:
    """Helper to generate a valid HMAC signature for a payload."""
    payload_bytes = json.dumps(payload).encode("utf-8")
    mac = hmac.new(secret.encode("utf-8"), msg=payload_bytes, digestmod=hashlib.sha256)
    return f"sha256={mac.hexdigest()}"


def test_webhook_rejects_missing_signature(webhook_client):
    payload = {"event": "post.status_changed"}
    response = webhook_client.post("/webhook/platform-callback", json=payload)
    
    assert response.status_code == 400
    assert "Invalid webhook signature" in response.json()["detail"]


def test_webhook_rejects_invalid_signature(webhook_client):
    payload = {"event": "post.status_changed"}
    response = webhook_client.post(
        "/webhook/platform-callback",
        json=payload,
        headers={"X-Hub-Signature-256": "sha256=invalidhash"}
    )
    
    assert response.status_code == 400
    assert "Invalid webhook signature" in response.json()["detail"]


def test_webhook_accepts_valid_signature_unknown_event(webhook_client):
    payload = {"event": "ping"}
    signature = generate_signature(payload)
    
    response = webhook_client.post(
        "/webhook/platform-callback",
        content=json.dumps(payload),
        headers={"X-Hub-Signature-256": signature}
    )
    
    assert response.status_code == 200
    assert response.json()["message"] == "Ignored event type: ping"


from datetime import datetime, timezone

def test_webhook_updates_status(webhook_client, db_session):
    # Setup campaign in DB
    campaign = Campaign(id="camp_wh_123", title="Test", body="body", url="url", status=CampaignStatus.PUBLISHING, scheduled_at=datetime.now(timezone.utc))
    cp = CampaignPlatform(campaign_id="camp_wh_123", platform="instagram", platform_post_id="post_999", status="publishing")
    campaign.platforms = [cp]
    db_session.add(campaign)
    db_session.commit()

    payload = {
        "event": "post.status_changed",
        "platform_post_id": "post_999",
        "status": "published"
    }
    signature = generate_signature(payload)
    
    response = webhook_client.post(
        "/webhook/platform-callback",
        content=json.dumps(payload),
        headers={"X-Hub-Signature-256": signature}
    )
    
    assert response.status_code == 200
    assert response.json()["message"] == "Status updated"

    # Verify DB update
    db_session.refresh(cp)
    db_session.refresh(campaign)
    assert cp.status == "published"
    assert campaign.status == CampaignStatus.PUBLISHED
