"""
app/services/scheduler.py
─────────────────────────
APScheduler integration for background jobs.

Polls the database periodically to find campaigns that are SCHEDULED
and whose scheduled_at time has arrived, then transitions them to QUEUED
and triggers the publishing workflow.
"""
import logging
from datetime import datetime, timezone
import warnings
from sqlalchemy import select

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger

from app.database.session import SessionLocal
from app.models.campaign import Campaign, CampaignStatus
from app.core.settings import get_settings
from app.services.publishing_service import PublishingService

logger = logging.getLogger(__name__)

# Filter out timezone warnings from APScheduler if any
warnings.filterwarnings("ignore", category=UserWarning, module="apscheduler")

scheduler = BackgroundScheduler()


def check_and_publish_due_campaigns() -> None:
    """Find and queue campaigns whose scheduled time has arrived."""
    logger.debug("Scheduler checking for due campaigns...")
    db = SessionLocal()
    try:
        now = datetime.now(timezone.utc)
        settings = get_settings()

        # Find campaigns that are SCHEDULED and due to be published
        due_campaigns = db.scalars(
            select(Campaign).where(
                Campaign.status == CampaignStatus.SCHEDULED,
                Campaign.scheduled_at <= now
            )
        ).all()

        for campaign in due_campaigns:
            logger.info("Campaign %s is due for publishing. Queuing.", campaign.id)
            campaign.status = CampaignStatus.QUEUED
            db.commit()

            # Execute the publishing logic inline since APScheduler provides a background thread.
            # In a distributed system, this might push a message to RabbitMQ or SQS.
            try:
                pub_service = PublishingService(db, settings)
                dummy_token = "fake-oauth-token"
                pub_service.publish_campaign(campaign.id, dummy_token)
            except Exception as exc:
                logger.exception("Failed to publish campaign %s via scheduler: %s", campaign.id, exc)
                # Ensure the DB session isn't left in a bad state
                db.rollback()

    except Exception as exc:
        logger.exception("Error in check_and_publish_due_campaigns: %s", exc)
    finally:
        db.close()


def start_scheduler() -> None:
    """Configure and start the background scheduler."""
    if not scheduler.running:
        # Run every 30 seconds for development, typically every minute in prod.
        scheduler.add_job(
            check_and_publish_due_campaigns,
            trigger=IntervalTrigger(seconds=30),
            id="poll_due_campaigns",
            name="Poll for due campaigns",
            replace_existing=True,
            max_instances=1, # prevent overlapping executions
        )
        scheduler.start()
        logger.info("APScheduler started.")


def stop_scheduler() -> None:
    """Stop the background scheduler gracefully."""
    if scheduler.running:
        scheduler.shutdown(wait=True)
        logger.info("APScheduler shutdown successfully.")
