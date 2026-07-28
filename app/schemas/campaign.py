"""
app/schemas/campaign.py
────────────────────────
Pydantic schemas for Campaign request / response validation.

Follows a three-layer pattern:
    CampaignBase      — shared fields (no ID, no computed fields)
    CampaignCreate    — request body for POST /campaigns
    CampaignResponse  — full response shape for GET /campaigns/{id}
    CampaignSummary   — lightweight shape for list responses
    CampaignPreview   — unified preview for GET /campaigns/{id}/preview
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator


# ── Request Schemas ───────────────────────────────────────────────────────────

class CampaignCreate(BaseModel):
    """Request body for creating a new campaign.

    The source image is supplied as a separate file upload (multipart/form-data)
    alongside this JSON body, handled by the router using UploadFile.
    """
    title: str = Field(..., min_length=1, max_length=500, description="Blog post title")
    body: str = Field(..., min_length=1, description="Full blog post body text")
    url: str = Field(..., description="Public URL of the blog post")
    platforms: list[str] = Field(
        ...,
        min_length=1,
        description="Target platforms, e.g. ['instagram', 'x']",
    )
    scheduled_at: datetime = Field(
        ..., description="UTC datetime when the campaign should be published"
    )

    @field_validator("platforms")
    @classmethod
    def validate_platforms(cls, v: list[str]) -> list[str]:
        """Ensure all platforms are recognised and deduplicated."""
        allowed = {"instagram", "x"}
        normalised = [p.lower().strip() for p in v]
        invalid = set(normalised) - allowed
        if invalid:
            raise ValueError(
                f"Unknown platform(s): {invalid}. Allowed: {allowed}"
            )
        return list(dict.fromkeys(normalised))  # deduplicate, preserve order

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "title": "10 Tips for Better Python Code",
                "body": "Python is a versatile language...",
                "url": "https://myblog.com/python-tips",
                "platforms": ["instagram", "x"],
                "scheduled_at": "2025-02-01T10:00:00Z",
            }
        }
    )


# ── Response Schemas ──────────────────────────────────────────────────────────

class PlatformResponse(BaseModel):
    """Single platform entry in a campaign response."""
    platform: str
    status: str
    platform_post_id: str | None = None
    published_url: str | None = None
    attempt_number: int
    http_status: int | None = None
    latency_ms: int | None = None
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CampaignResponse(BaseModel):
    """Full campaign detail response."""
    id: str
    title: str
    body: str
    url: str
    platforms: list[PlatformResponse]
    scheduled_at: datetime
    status: str
    source_image_path: str | None
    captions: dict[str, Any] | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CampaignSummary(BaseModel):
    """Lightweight campaign representation for paginated list responses."""
    id: str
    title: str
    status: str
    platforms: list[str]
    scheduled_at: datetime
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CampaignStatusResponse(BaseModel):
    """Lightweight status poll response."""
    id: str
    status: str
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CampaignListResponse(BaseModel):
    """Paginated list of campaign summaries."""
    total: int
    items: list[CampaignSummary]


# ── Preview Schema ────────────────────────────────────────────────────────────

class CampaignPreviewImages(BaseModel):
    """Platform → image variant path mapping."""
    instagram: str | None = None
    x: str | None = None


class CampaignPreviewPublishStatus(BaseModel):
    """Per-platform publish status for the preview endpoint."""
    status: str
    platform_post_id: str | None = None
    published_url: str | None = None
    attempt_number: int | None = None
    published_at: datetime | None = None


class CampaignPreviewResponse(BaseModel):
    """Unified campaign preview — designed for easy frontend rendering."""
    campaign: CampaignStatusResponse
    captions: dict[str, str] | None
    images: CampaignPreviewImages
    publish_status: dict[str, CampaignPreviewPublishStatus]
