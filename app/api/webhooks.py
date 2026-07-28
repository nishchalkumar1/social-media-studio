"""
app/api/webhooks.py
───────────────────
Webhook callback endpoints for the fake social platform.
"""
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status

from app.api.deps import DbSession
from app.core.exceptions import WebhookVerificationError
from app.core.security import verify_webhook_signature
from app.models.campaign import Campaign, CampaignPlatform, CampaignStatus
from app.schemas.campaign import CampaignStatusResponse

logger = logging.getLogger(__name__)
router = APIRouter()


async def verify_signature(request: Request, x_hub_signature_256: Annotated[str | None, Header()] = None) -> None:
    """Dependency to verify the HMAC signature of incoming webhooks."""
    body = await request.body()
    try:
        verify_webhook_signature(body, x_hub_signature_256 or "")
    except WebhookVerificationError as exc:
        # FastAPI's exception handler will turn this into a 400 Bad Request
        raise exc


@router.post(
    "/platform-callback",
    status_code=status.HTTP_200_OK,
    summary="Platform webhook callback",
    dependencies=[Depends(verify_signature)],
)
async def platform_callback(
    request: Request,
    db: DbSession,
):
    """Handle incoming webhook events from the external platform."""
    payload = await request.json()
    
    event_type = payload.get("event")
    
    if event_type == "post.status_changed":
        platform_post_id = payload.get("platform_post_id")
        new_status = payload.get("status")  # 'published' or 'failed'
        
        if not platform_post_id or not new_status:
            logger.warning("Invalid webhook payload: missing platform_post_id or status")
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid payload format")

        # Find the platform job by platform_post_id
        cp = db.query(CampaignPlatform).filter_by(platform_post_id=platform_post_id).first()
        if not cp:
            logger.warning("Webhook received for unknown platform_post_id: %s", platform_post_id)
            return {"message": "Ignored unknown post"}

        cp.status = new_status
        db.commit()
        logger.info(
            "Webhook updated CampaignPlatform %s for campaign %s to status '%s'",
            platform_post_id, cp.campaign_id, new_status
        )

        # Check if we need to update overall campaign status
        # Note: If status becomes 'failed', the campaign may need to move to FAILED
        # But normally the initial sync publish catches the error.
        # This is just an example of how webhooks could update state.
        campaign = db.get(Campaign, cp.campaign_id)
        
        all_platforms = campaign.platforms
        if all(p.status == "published" for p in all_platforms):
            campaign.status = CampaignStatus.PUBLISHED
            logger.info("Campaign %s fully published via webhook.", campaign.id)
        elif any(p.status == "failed" for p in all_platforms):
            campaign.status = CampaignStatus.FAILED
            logger.warning("Campaign %s failed via webhook.", campaign.id)
            
        db.commit()
        
        return {"message": "Status updated"}

    # Ignore other events
    return {"message": f"Ignored event type: {event_type}"}
