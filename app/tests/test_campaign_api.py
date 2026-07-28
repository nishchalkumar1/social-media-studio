"""
app/tests/test_campaign_api.py
────────────────────────────────
Stage 1 tests: Campaign CRUD API and service layer.

Tests:
    - POST /campaigns creates a campaign and returns 201
    - Campaign platforms are persisted and returned
    - GET /campaigns returns a list
    - GET /campaigns/{id} returns full detail
    - GET /campaigns/{id}/status returns lightweight status
    - GET /campaigns/{id}/preview returns unified preview shape
    - GET /campaigns/{unknown_id} returns 404
    - CampaignService status transition enforcement
    - Invalid platform in POST /campaigns returns 422
    - Invalid status filter in GET /campaigns returns 422
"""
import io
import json
from datetime import datetime, timezone, timedelta

import pytest

from app.models.campaign import Campaign, CampaignPlatform, CampaignStatus
from app.services.campaign_service import CampaignService
from app.core.exceptions import CampaignNotFoundError, InvalidStatusTransitionError


# ── Helpers ───────────────────────────────────────────────────────────────────

def _future_dt() -> str:
    """Return an ISO 8601 UTC datetime string 7 days in the future."""
    return (datetime.now(timezone.utc) + timedelta(days=7)).isoformat()


def _campaign_form(
    title: str = "Test Campaign",
    body: str = "Test body content",
    url: str = "https://example.com/blog/test",
    platforms: list = None,
    scheduled_at: str = None,
) -> dict:
    """Build multipart form data for campaign creation."""
    return {
        "title": title,
        "body": body,
        "url": url,
        "platforms": json.dumps(platforms or ["instagram", "x"]),
        "scheduled_at": scheduled_at or _future_dt(),
    }


# ── POST /campaigns ───────────────────────────────────────────────────────────

def test_create_campaign_returns_201(client):
    """Creating a campaign must return HTTP 201 Created."""
    response = client.post("/campaigns", data=_campaign_form())
    assert response.status_code == 201


def test_create_campaign_returns_id(client):
    """Response must include a non-empty campaign id."""
    response = client.post("/campaigns", data=_campaign_form())
    data = response.json()
    assert "id" in data
    assert len(data["id"]) > 0


def test_create_campaign_initial_status_is_scheduled(client):
    """Newly created campaign must have status='scheduled' (captions and images generated)."""
    response = client.post("/campaigns", data=_campaign_form())
    assert response.json()["status"] == "scheduled"


def test_create_campaign_platforms_persisted(client):
    """All specified platforms must appear in the response."""
    response = client.post("/campaigns", data=_campaign_form(platforms=["instagram", "x"]))
    data = response.json()
    returned_platforms = {p["platform"] for p in data["platforms"]}
    assert returned_platforms == {"instagram", "x"}


def test_create_campaign_deduplicates_platforms(client):
    """Duplicate platforms in the request should be deduplicated."""
    response = client.post(
        "/campaigns",
        data=_campaign_form(platforms=["instagram", "instagram", "x"]),
    )
    data = response.json()
    platforms = [p["platform"] for p in data["platforms"]]
    assert len(platforms) == len(set(platforms))


def test_create_campaign_with_image(client, tmp_path):
    """POST /campaigns with an uploaded image must save the source path."""
    img_bytes = b"\xff\xd8\xff"  # minimal JPEG header bytes
    response = client.post(
        "/campaigns",
        data=_campaign_form(),
        files={"image": ("test.jpg", io.BytesIO(img_bytes), "image/jpeg")},
    )
    assert response.status_code == 201
    data = response.json()
    assert data["source_image_path"] is not None
    assert "source" in data["source_image_path"]


def test_create_campaign_invalid_platform_returns_422(client):
    """Unknown platform names must return HTTP 422."""
    response = client.post(
        "/campaigns",
        data=_campaign_form(platforms=["tiktok"]),
    )
    assert response.status_code == 422


def test_create_campaign_missing_title_returns_422(client):
    """Missing required title field must return HTTP 422."""
    form = _campaign_form()
    form["title"] = ""
    response = client.post("/campaigns", data=form)
    assert response.status_code == 422


# ── GET /campaigns ────────────────────────────────────────────────────────────

def test_list_campaigns_returns_200(client):
    """GET /campaigns must return 200."""
    response = client.get("/campaigns")
    assert response.status_code == 200


def test_list_campaigns_includes_created_campaign(client):
    """A created campaign must appear in the list."""
    client.post("/campaigns", data=_campaign_form(title="List Test"))
    response = client.get("/campaigns")
    data = response.json()
    titles = [item["title"] for item in data["items"]]
    assert "List Test" in titles


def test_list_campaigns_returns_total(client):
    """List response must include a total count."""
    response = client.get("/campaigns")
    data = response.json()
    assert "total" in data
    assert isinstance(data["total"], int)


def test_list_campaigns_invalid_status_filter_returns_422(client):
    """Invalid status filter must return 422."""
    response = client.get("/campaigns?status=invalid_status")
    assert response.status_code == 422


# ── GET /campaigns/{id} ───────────────────────────────────────────────────────

def test_get_campaign_returns_200(client):
    """GET /campaigns/{id} must return 200 for an existing campaign."""
    create_resp = client.post("/campaigns", data=_campaign_form())
    cid = create_resp.json()["id"]
    response = client.get(f"/campaigns/{cid}")
    assert response.status_code == 200


def test_get_campaign_returns_correct_fields(client):
    """Campaign detail must contain all expected fields."""
    create_resp = client.post("/campaigns", data=_campaign_form(title="Detail Test"))
    cid = create_resp.json()["id"]
    data = client.get(f"/campaigns/{cid}").json()
    assert data["id"] == cid
    assert data["title"] == "Detail Test"
    assert "platforms" in data
    assert "status" in data
    assert "captions" in data
    assert "created_at" in data


def test_get_campaign_unknown_id_returns_404(client):
    """GET /campaigns/{unknown_id} must return 404."""
    response = client.get("/campaigns/00000000-0000-0000-0000-000000000000")
    assert response.status_code == 404


# ── GET /campaigns/{id}/status ────────────────────────────────────────────────

def test_get_campaign_status(client):
    """GET /campaigns/{id}/status must return id, status, updated_at."""
    create_resp = client.post("/campaigns", data=_campaign_form())
    cid = create_resp.json()["id"]
    response = client.get(f"/campaigns/{cid}/status")
    assert response.status_code == 200
    data = response.json()
    assert data["id"] == cid
    assert data["status"] == "scheduled"
    assert "updated_at" in data


# ── GET /campaigns/{id}/preview ───────────────────────────────────────────────

def test_get_campaign_preview_shape(client):
    """Preview endpoint must return campaign, captions, images, publish_status."""
    create_resp = client.post("/campaigns", data=_campaign_form())
    cid = create_resp.json()["id"]
    response = client.get(f"/campaigns/{cid}/preview")
    assert response.status_code == 200
    data = response.json()
    assert "campaign" in data
    assert "captions" in data
    assert "images" in data
    assert "publish_status" in data


# ── POST /campaigns/{id}/publish ──────────────────────────────────────────────

def test_trigger_publish_on_scheduled_returns_202(client, db_session):
    """Triggering publish on a scheduled campaign returns 202."""
    c = Campaign(id="camp_123", title="Test", body="Body", url="http://test.com", scheduled_at=datetime.now(timezone.utc), status=CampaignStatus.SCHEDULED)
    db_session.add(c)
    db_session.commit()

    response = client.post("/campaigns/camp_123/publish")
    assert response.status_code == 202
    
    data = response.json()
    assert data["job_id"] == "camp_123"
    assert data["status"] == "queued"
    assert "scheduled for publishing" in data["message"]


# ── CampaignService Unit Tests ────────────────────────────────────────────────

def test_service_status_transition_valid(db_session):
    """Valid status transitions must succeed."""
    from app.schemas.campaign import CampaignCreate
    from datetime import timedelta

    service = CampaignService(db_session)
    payload = CampaignCreate(
        title="Transition Test",
        body="body",
        url="https://example.com",
        platforms=["instagram"],
        scheduled_at=datetime.now(timezone.utc) + timedelta(days=1),
    )
    campaign = service.create(payload)
    assert campaign.status == CampaignStatus.DRAFT

    updated = service.transition_status(campaign.id, CampaignStatus.PROCESSING)
    assert updated.status == CampaignStatus.PROCESSING


def test_service_status_transition_invalid(db_session):
    """Invalid transitions must raise InvalidStatusTransitionError."""
    from app.schemas.campaign import CampaignCreate
    from datetime import timedelta

    service = CampaignService(db_session)
    payload = CampaignCreate(
        title="Invalid Transition",
        body="body",
        url="https://example.com",
        platforms=["x"],
        scheduled_at=datetime.now(timezone.utc) + timedelta(days=1),
    )
    campaign = service.create(payload)

    with pytest.raises(InvalidStatusTransitionError):
        service.transition_status(campaign.id, CampaignStatus.PUBLISHED)


def test_service_get_nonexistent_campaign(db_session):
    """Fetching a non-existent campaign must raise CampaignNotFoundError."""
    service = CampaignService(db_session)
    with pytest.raises(CampaignNotFoundError):
        service.get_by_id("does-not-exist")
