"""
app/services/publishing_service.py
──────────────────────────────────
Service for executing the publishing workflow.

Orchestrates calls to platform adapters, handles partial failures,
and manages campaign state transitions during publishing.
"""
import logging
from datetime import datetime, timezone
from typing import Any

from app.adapters.factory import get_adapter
from app.core.exceptions import (
    DuplicatePublishError,
    PublishError,
    RateLimitError,
)
from app.core.settings import Settings
from sqlalchemy.orm import Session
from app.models.campaign import Campaign, CampaignPlatform, CampaignStatus

logger = logging.getLogger(__name__)


class PublishingService:
    """Handles the business logic for publishing campaigns to external platforms."""

    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    def publish_campaign(self, campaign_id: str, token: str) -> None:
        """Publish a campaign to all its selected platforms.

        This method is meant to be called by a background job or worker.
        It updates the status of individual platform jobs and eventually
        the overall campaign status.

        Args:
            campaign_id: UUID of the campaign to publish.
            token: Decrypted OAuth token for the user to pass to adapters.
        """
        campaign = self.db.query(Campaign).filter_by(id=campaign_id).with_for_update().first()
        if not campaign:
            logger.error("Campaign %s not found for publishing.", campaign_id)
            return

        if campaign.status not in {CampaignStatus.SCHEDULED, CampaignStatus.QUEUED, CampaignStatus.FAILED}:
            logger.warning("Campaign %s is in status '%s'; cannot publish.", campaign_id, campaign.status)
            return

        # Mark campaign as publishing
        campaign.status = CampaignStatus.PUBLISHING
        self.db.commit()
        logger.info("Campaign %s started publishing.", campaign_id)

        all_success = True

        for cp in campaign.platforms:
            if cp.status == "published":
                # Idempotency: skip platforms that already succeeded in a previous attempt.
                continue
                
            if cp.attempt_number >= self.settings.MAX_PUBLISH_RETRIES:
                logger.error("Platform %s for campaign %s exceeded max retries.", cp.platform, campaign_id)
                cp.status = "failed"
                cp.error_message = "Max retries exceeded."
                all_success = False
                continue

            cp.status = "publishing"
            cp.attempt_number += 1
            self.db.commit()

            try:
                adapter = get_adapter(cp.platform, self.settings)
                
                # Fetch platform-specific caption (generated in Stage 2)
                caption = ""
                if campaign.captions and cp.platform in campaign.captions:
                    caption = campaign.captions[cp.platform]

                # Fetch platform-specific image variant (generated in Stage 3)
                image_path = None
                if campaign.source_image_path:
                    import os
                    variant_path = os.path.join(
                        self.settings.STORAGE_BASE_DIR,
                        "variants",
                        campaign_id,
                        f"{cp.platform}.jpg"
                    )
                    if os.path.exists(variant_path):
                        image_path = variant_path

                # Call the external API adapter
                logger.info(
                    "Publishing to %s for campaign %s (attempt %d)",
                    cp.platform, campaign_id, cp.attempt_number
                )
                start_time = datetime.now(timezone.utc)
                
                result = adapter.publish(
                    token=token,
                    caption=caption,
                    image_path=image_path,
                    idempotency_key=f"camp_{campaign_id}_{cp.platform}",
                )

                end_time = datetime.now(timezone.utc)
                latency = int((end_time - start_time).total_seconds() * 1000)

                # Update success
                cp.platform_post_id = result.get("platform_post_id")
                cp.published_url = result.get("published_url")
                cp.http_status = 200 # approximate success if not explicitly given
                cp.latency_ms = latency
                cp.status = "published"
                cp.error_message = None

                logger.info("Successfully published to %s for campaign %s", cp.platform, campaign_id)

            except RateLimitError as exc:
                # Rate limit is a temporary failure
                cp.status = "failed"
                cp.http_status = 429
                cp.error_message = str(exc)
                logger.warning(
                    "Rate limited on %s for campaign %s. Will retry later.",
                    cp.platform, campaign_id
                )
                all_success = False
                
            except DuplicatePublishError as exc:
                # Treat duplicate publish as success since it's already there
                cp.status = "published"
                cp.http_status = 409
                cp.error_message = str(exc)
                logger.info(
                    "Duplicate publish on %s for campaign %s. Treated as success.",
                    cp.platform, campaign_id
                )
                
            except PublishError as exc:
                # Permanent failure
                cp.status = "failed"
                cp.error_message = str(exc)
                logger.error(
                    "PublishError on %s for campaign %s: %s",
                    cp.platform, campaign_id, exc
                )
                all_success = False
                
            except Exception as exc:
                # Unexpected failure
                cp.status = "failed"
                cp.error_message = f"Unexpected error: {exc}"
                logger.exception(
                    "Unexpected error on %s for campaign %s: %s",
                    cp.platform, campaign_id, exc
                )
                all_success = False

            # Commit per-platform result
            self.db.commit()

        # After attempting all platforms, update overall campaign status
        # We need to refresh the campaign to get latest state
        campaign = self.db.query(Campaign).get(campaign_id)
        if all_success:
            campaign.status = CampaignStatus.PUBLISHED
            logger.info("Campaign %s fully published.", campaign_id)
        else:
            # If at least one platform failed, the campaign is marked as FAILED.
            # In a production system, a retry worker might sweep FAILED/QUEUED
            # campaigns and re-attempt the individual platforms that haven't succeeded.
            campaign.status = CampaignStatus.FAILED
            logger.warning("Campaign %s failed to publish to one or more platforms.", campaign_id)
            
        self.db.commit()
