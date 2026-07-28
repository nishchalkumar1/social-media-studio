"""
app/services/campaign_service.py
──────────────────────────────────
Business logic for campaign lifecycle management.

Responsibilities:
- Create campaigns with associated platform rows
- Enforce the status state machine (invalid transitions raise exceptions)
- Provide read operations (get by ID, paginated list)
- No HTTP, no direct AI/image calls — those are delegated to their own services

All methods are synchronous to match the SQLAlchemy sync engine.
"""
import logging
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.core.exceptions import CampaignNotFoundError, InvalidStatusTransitionError
from app.core.logging import campaign_id_var
from app.models.campaign import Campaign, CampaignPlatform, CampaignStatus
from app.schemas.campaign import CampaignCreate

logger = logging.getLogger(__name__)


class CampaignService:
    """Encapsulates all campaign domain operations.

    Accepts a SQLAlchemy Session via constructor injection so it is fully
    testable without HTTP context.
    """

    def __init__(self, db: Session) -> None:
        self._db = db

    # ── Create ────────────────────────────────────────────────────────────────

    def create(self, data: CampaignCreate) -> Campaign:
        """Create a new campaign and its associated platform rows.

        The campaign is created in DRAFT status. The caller (router or service)
        is responsible for transitioning to PROCESSING once AI generation begins.

        Args:
            data: Validated CampaignCreate payload.

        Returns:
            Persisted Campaign ORM instance.
        """
        campaign = Campaign(
            title=data.title,
            body=data.body,
            url=data.url,
            scheduled_at=data.scheduled_at,
            status=CampaignStatus.DRAFT,
        )
        self._db.add(campaign)
        self._db.flush()  # Populate campaign.id before adding platforms

        for platform_name in data.platforms:
            platform_row = CampaignPlatform(
                campaign_id=campaign.id,
                platform=platform_name,
            )
            self._db.add(platform_row)

        self._db.commit()
        self._db.refresh(campaign)

        # Set logging context for subsequent log lines in this request
        campaign_id_var.set(campaign.id)
        logger.info(
            "Campaign created: id=%s title=%r platforms=%s",
            campaign.id,
            campaign.title,
            data.platforms,
        )
        return campaign

    # ── Read ──────────────────────────────────────────────────────────────────

    def get_by_id(self, campaign_id: str) -> Campaign:
        """Fetch a campaign by its UUID.

        Args:
            campaign_id: Campaign UUID string.

        Returns:
            Campaign ORM instance with platforms eagerly loaded.

        Raises:
            CampaignNotFoundError: If no campaign matches the ID.
        """
        campaign = (
            self._db.query(Campaign)
            .filter(Campaign.id == campaign_id)
            .first()
        )
        if campaign is None:
            raise CampaignNotFoundError(campaign_id)
        return campaign

    def list_campaigns(
        self,
        skip: int = 0,
        limit: int = 20,
        status_filter: str | None = None,
    ) -> tuple[int, list[Campaign]]:
        """Return a paginated list of campaigns, optionally filtered by status.

        Args:
            skip: Number of records to skip (for pagination).
            limit: Maximum records to return (capped at 100).
            status_filter: Optional status string to filter by.

        Returns:
            Tuple of (total_count, page_of_campaigns).
        """
        limit = min(limit, 100)
        query = self._db.query(Campaign)

        if status_filter:
            query = query.filter(Campaign.status == status_filter)

        total = query.count()
        items = (
            query.order_by(Campaign.created_at.desc())
            .offset(skip)
            .limit(limit)
            .all()
        )
        return total, items

    # ── Status Transition ─────────────────────────────────────────────────────

    def transition_status(self, campaign_id: str, new_status: str) -> Campaign:
        """Apply a status transition to a campaign, enforcing the state machine.

        Args:
            campaign_id: Campaign UUID string.
            new_status: Target status (must be a valid CampaignStatus value).

        Returns:
            Updated Campaign instance.

        Raises:
            CampaignNotFoundError: If the campaign does not exist.
            InvalidStatusTransitionError: If the transition is not allowed.
        """
        campaign = self.get_by_id(campaign_id)

        if not CampaignStatus.is_valid_transition(campaign.status, new_status):
            raise InvalidStatusTransitionError(campaign.status, new_status)

        old_status = campaign.status
        campaign.status = new_status
        campaign.updated_at = datetime.now(timezone.utc)
        self._db.commit()
        self._db.refresh(campaign)

        logger.info(
            "Campaign status transition: %s → %s (campaign_id=%s)",
            old_status,
            new_status,
            campaign_id,
        )
        return campaign

    # ── Internal Update Helpers ───────────────────────────────────────────────

    def set_source_image_path(self, campaign_id: str, path: str) -> Campaign:
        """Record the path of the uploaded source image."""
        campaign = self.get_by_id(campaign_id)
        campaign.source_image_path = path
        campaign.updated_at = datetime.now(timezone.utc)
        self._db.commit()
        self._db.refresh(campaign)
        return campaign

    def set_captions(self, campaign_id: str, captions: dict) -> Campaign:
        """Store generated captions on the campaign record."""
        campaign = self.get_by_id(campaign_id)
        campaign.captions = captions
        campaign.updated_at = datetime.now(timezone.utc)
        self._db.commit()
        self._db.refresh(campaign)
        return campaign

    # ── Delete ────────────────────────────────────────────────────────────────

    def delete_campaign(self, campaign_id: str) -> None:
        """Delete a campaign and its associated records."""
        campaign = self.get_by_id(campaign_id)
        self._db.delete(campaign)
        self._db.commit()
        logger.info("Campaign deleted: id=%s", campaign_id)
