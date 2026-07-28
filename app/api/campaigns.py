"""
app/api/campaigns.py
─────────────────────
Campaign HTTP router.

Endpoints:
    POST   /campaigns                  — Create campaign (multipart/form-data)
    GET    /campaigns                  — List campaigns (paginated)
    GET    /campaigns/{id}             — Full campaign detail
    GET    /campaigns/{id}/preview     — Unified preview for frontend rendering
    GET    /campaigns/{id}/status      — Lightweight status poll
    POST   /campaigns/{id}/publish     — Manual publish trigger (Stage 5+)
"""
import json
import logging
import os
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, Query, UploadFile, status

from app.api.deps import AIProviderDep, AppSettings, DbSession
from app.core.exceptions import CampaignNotFoundError, InvalidStatusTransitionError
from app.models.campaign import CampaignStatus
from app.schemas.campaign import (
    CampaignListResponse,
    CampaignPreviewImages,
    CampaignPreviewPublishStatus,
    CampaignPreviewResponse,
    CampaignResponse,
    CampaignStatusResponse,
    CampaignSummary,
    PlatformResponse,
)
from app.services.campaign_service import CampaignService

logger = logging.getLogger(__name__)
router = APIRouter()


# ── Helpers ───────────────────────────────────────────────────────────────────

def _build_campaign_response(campaign) -> CampaignResponse:
    """Convert a Campaign ORM instance to a CampaignResponse schema."""
    return CampaignResponse(
        id=campaign.id,
        title=campaign.title,
        body=campaign.body,
        url=campaign.url,
        platforms=[
            PlatformResponse.model_validate(p)
            for p in campaign.platforms
        ],
        scheduled_at=campaign.scheduled_at,
        status=campaign.status,
        source_image_path=campaign.source_image_path,
        captions=campaign.captions,
        created_at=campaign.created_at,
        updated_at=campaign.updated_at,
    )


def _build_campaign_summary(campaign) -> CampaignSummary:
    """Convert a Campaign ORM instance to a lightweight CampaignSummary."""
    return CampaignSummary(
        id=campaign.id,
        title=campaign.title,
        status=campaign.status,
        platforms=[p.platform for p in campaign.platforms],
        scheduled_at=campaign.scheduled_at,
        created_at=campaign.created_at,
    )


# ── POST /campaigns ───────────────────────────────────────────────────────────

@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=CampaignResponse,
    summary="Create a new campaign",
    description=(
        "Create a campaign from blog content and an optional source image. "
        "Captions are generated synchronously via the configured AI provider. "
        "Image variant generation is added in Stage 3."
    ),
)
def create_campaign(
    db: DbSession,
    settings: AppSettings,
    ai_provider: AIProviderDep,
    # ── Form fields (multipart/form-data) ─────────────────────────────────────
    title: Annotated[str, Form(..., description="Blog post title")],
    body: Annotated[str, Form(..., description="Full blog post body")],
    url: Annotated[str, Form(..., description="Public blog post URL")],
    platforms: Annotated[str, Form(..., description='JSON array, e.g. ["instagram","x"]')],
    scheduled_at: Annotated[str, Form(..., description="ISO 8601 UTC datetime")],
    image: Annotated[UploadFile | None, File(description="Source image (optional)")] = None,
):
    """Create a campaign. Accepts multipart/form-data so an image can be uploaded.

    Flow:
        1. Validate and persist campaign (DRAFT)
        2. Save uploaded source image
        3. PROCESSING: generate AI captions
        4. PROCESSING: generate image variants (if image uploaded)
        5. SCHEDULED: ready for the scheduler to pick up
    """
    from datetime import datetime
    from app.schemas.campaign import CampaignCreate
    from app.services.caption_service import CaptionService
    from app.services.image_service import ImageService
    from app.core.exceptions import CaptionGenerationError, ImageProcessingError

    # ── Parse and validate form fields ────────────────────────────────────────
    try:
        platform_list = json.loads(platforms)
    except (json.JSONDecodeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="'platforms' must be a valid JSON array string, e.g. [\"instagram\",\"x\"]",
        )

    try:
        scheduled_dt = datetime.fromisoformat(scheduled_at.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="'scheduled_at' must be a valid ISO 8601 datetime string.",
        )

    try:
        payload = CampaignCreate(
            title=title,
            body=body,
            url=url,
            platforms=platform_list,
            scheduled_at=scheduled_dt,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        )

    service = CampaignService(db)
    campaign = service.create(payload)           # status=DRAFT

    # ── Save uploaded source image ────────────────────────────────────────────
    if image and image.filename:
        upload_dir = os.path.join(settings.STORAGE_BASE_DIR, "uploads", campaign.id)
        os.makedirs(upload_dir, exist_ok=True)

        ext = os.path.splitext(image.filename)[1] or ".jpg"
        dest_path = os.path.join(upload_dir, f"source{ext}")

        contents = image.file.read()
        with open(dest_path, "wb") as f:
            f.write(contents)

        campaign = service.set_source_image_path(campaign.id, dest_path)
        logger.info("Source image saved: %s", dest_path)

    # ── Step 1: Caption generation ────────────────────────────────────────────
    service.transition_status(campaign.id, CampaignStatus.PROCESSING)

    try:
        caption_svc = CaptionService(provider=ai_provider)
        captions = caption_svc.generate_captions(
            campaign=campaign,
            platforms=platform_list,
        )
        campaign = service.set_captions(campaign.id, captions)
        logger.info(
            "Captions stored for campaign_id=%s platforms=%s",
            campaign.id, platform_list,
        )
    except CaptionGenerationError as exc:
        logger.error("Caption generation failed for campaign_id=%s: %s", campaign.id, exc)
        service.transition_status(campaign.id, CampaignStatus.FAILED)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Caption generation failed: {exc}",
        )

    # ── Step 2: Image variant generation ─────────────────────────────────────
    # Non-fatal: if the source image is missing or broken, log a warning and
    # continue. The campaign still becomes SCHEDULED; image variants can be
    # regenerated later without re-running the full caption pipeline.
    if campaign.source_image_path and os.path.exists(campaign.source_image_path):
        try:
            image_svc = ImageService(settings=settings)
            variant_paths = image_svc.generate_variants(
                source_path=campaign.source_image_path,
                campaign_id=campaign.id,
                platforms=platform_list,
            )
            logger.info(
                "Image variants generated for campaign_id=%s: %s",
                campaign.id,
                list(variant_paths.keys()),
            )
        except ImageProcessingError as exc:
            # Warning, not error — campaign proceeds to SCHEDULED
            logger.warning(
                "Image variant generation failed for campaign_id=%s (non-fatal): %s",
                campaign.id,
                exc,
            )
    else:
        logger.info(
            "No source image for campaign_id=%s — skipping variant generation.",
            campaign.id,
        )

    # ── Step 3: Transition to SCHEDULED ───────────────────────────────────────
    # Both caption + image steps complete. Campaign is ready for the scheduler.
    service.transition_status(campaign.id, CampaignStatus.SCHEDULED)

    return _build_campaign_response(service.get_by_id(campaign.id))


# ── GET /campaigns ────────────────────────────────────────────────────────────

@router.get(
    "",
    response_model=CampaignListResponse,
    summary="List campaigns",
    description="Return a paginated list of all campaigns, optionally filtered by status.",
)
def list_campaigns(
    db: DbSession,
    skip: Annotated[int, Query(ge=0, description="Records to skip")] = 0,
    limit: Annotated[int, Query(ge=1, le=100, description="Max records to return")] = 20,
    status_filter: Annotated[str | None, Query(alias="status", description="Filter by campaign status")] = None,
):
    """List campaigns with optional status filter and pagination."""
    if status_filter and status_filter not in CampaignStatus.ALL:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid status '{status_filter}'. Must be one of: {sorted(CampaignStatus.ALL)}",
        )

    service = CampaignService(db)
    total, campaigns = service.list_campaigns(skip=skip, limit=limit, status_filter=status_filter)

    return CampaignListResponse(
        total=total,
        items=[_build_campaign_summary(c) for c in campaigns],
    )


# ── GET /campaigns/{campaign_id} ──────────────────────────────────────────────

@router.get(
    "/{campaign_id}",
    response_model=CampaignResponse,
    summary="Get campaign detail",
    description="Return full campaign detail including captions, image paths, and platform list.",
)
def get_campaign(campaign_id: str, db: DbSession):
    """Fetch a campaign by ID. Returns 404 if not found."""
    service = CampaignService(db)
    campaign = service.get_by_id(campaign_id)
    return _build_campaign_response(campaign)


# ── GET /campaigns/{campaign_id}/status ───────────────────────────────────────

@router.get(
    "/{campaign_id}/status",
    response_model=CampaignStatusResponse,
    summary="Poll campaign status",
    description="Lightweight endpoint for polling the current status of a campaign.",
)
def get_campaign_status(campaign_id: str, db: DbSession):
    """Return only id, status, and updated_at for efficient polling."""
    service = CampaignService(db)
    campaign = service.get_by_id(campaign_id)
    return CampaignStatusResponse(
        id=campaign.id,
        status=campaign.status,
        updated_at=campaign.updated_at,
    )


# ── GET /campaigns/{campaign_id}/preview ──────────────────────────────────────

@router.get(
    "/{campaign_id}/preview",
    response_model=CampaignPreviewResponse,
    summary="Campaign preview",
    description=(
        "Return a unified campaign preview suitable for frontend rendering. "
        "Includes campaign metadata, generated captions, image paths, "
        "and per-platform publish results."
    ),
)
def get_campaign_preview(campaign_id: str, db: DbSession, settings: AppSettings):
    """Unified preview combining campaign, captions, images, and publish status."""
    service = CampaignService(db)
    campaign = service.get_by_id(campaign_id)

    platform_names = [p.platform for p in campaign.platforms]

    # ── Image variant paths ───────────────────────────────────────────────────
    variant_dir = os.path.join(settings.STORAGE_BASE_DIR, "variants", campaign.id)
    images = CampaignPreviewImages(
        instagram=_variant_path(variant_dir, "instagram") if "instagram" in platform_names else None,
        x=_variant_path(variant_dir, "x") if "x" in platform_names else None,
    )

    # ── Publish status (populated in Stage 5+) ────────────────────────────────
    # For now, return empty per-platform stubs.
    publish_status: dict[str, CampaignPreviewPublishStatus] = {
        p: CampaignPreviewPublishStatus(status=campaign.status)
        for p in platform_names
    }

    return CampaignPreviewResponse(
        campaign=CampaignStatusResponse(
            id=campaign.id,
            status=campaign.status,
            updated_at=campaign.updated_at,
        ),
        captions=campaign.captions,
        images=images,
        publish_status=publish_status,
    )


def _variant_path(variant_dir: str, platform: str) -> str | None:
    """Return the variant image path if the file exists, else None."""
    path = os.path.join(variant_dir, f"{platform}.jpg")
    return path if os.path.exists(path) else None


@router.post(
    "/{campaign_id}/publish",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Trigger publish",
    description=(
        "Manually trigger campaign publishing. "
        "Returns 202 Accepted immediately — publishing happens in the background. "
    ),
)
def trigger_publish(campaign_id: str, db: DbSession, settings: AppSettings, background_tasks: BackgroundTasks):
    """Queue a campaign for publishing in the background."""
    service = CampaignService(db)
    campaign = service.get_by_id(campaign_id)  # raises 404 if missing

    if campaign.status not in {CampaignStatus.SCHEDULED, CampaignStatus.FAILED}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Campaign cannot be published from status '{campaign.status}'. "
                f"Must be 'scheduled' or 'failed'."
            ),
        )

    # Transition to QUEUED
    service.transition_status(campaign.id, CampaignStatus.QUEUED)
    logger.info("Manual publish triggered for campaign_id=%s, state -> QUEUED", campaign_id)

    # Enqueue background task
    from app.services.publishing_service import PublishingService
    
    # We must create a new session for the background task to avoid thread issues, 
    # but for simplicity in this FastAPI setup (and since we're using a Dependency session),
    # passing the parameters to a wrapper that creates its own session is best.
    # Alternatively, since SQLAlchemy scoped_session/SessionLocal is thread-safe per thread,
    # we should define a background task runner that gets its own db session.
    
    background_tasks.add_task(_run_publish_task, campaign_id, settings)

    return {
        "job_id": campaign_id,
        "status": "queued",
        "message": "Campaign scheduled for publishing."
    }


def _run_publish_task(campaign_id: str, settings: AppSettings):
    """Background task runner that provides a fresh DB session to the service."""
    from app.database.session import SessionLocal
    from app.services.publishing_service import PublishingService
    
    db = SessionLocal()
    try:
        # In a real system, the token would be retrieved from the user/campaign setup
        # For this fake system, we pass a dummy token
        dummy_token = "fake-oauth-token"
        pub_service = PublishingService(db=db, settings=settings)
        pub_service.publish_campaign(campaign_id, dummy_token)
    finally:
        db.close()

@router.delete(
    "/{campaign_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a campaign",
)
def delete_campaign(campaign_id: str, db: DbSession):
    """Delete a campaign and its associated records."""
    service = CampaignService(db)
    try:
        service.delete_campaign(campaign_id)
    except Exception as e:
        # Note: CampaignNotFoundError is automatically caught by a global handler
        # if configured, otherwise we could catch it explicitly here.
        raise
