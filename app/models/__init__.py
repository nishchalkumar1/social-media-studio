"""
app/models/__init__.py
───────────────────────
Re-export all ORM models so that:
1. Alembic env.py can trigger all model imports with a single `import app.models`
2. Table creation via Base.metadata.create_all() sees every table
"""
from app.models.campaign import Campaign, CampaignPlatform, CampaignStatus
from app.models.oauth_token import OAuthToken

__all__ = ["Campaign", "CampaignPlatform", "CampaignStatus", "OAuthToken"]
