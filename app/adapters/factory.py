"""
app/adapters/factory.py
───────────────────────
Factory for social platform adapters.
"""
from app.adapters.base import PlatformAdapter
from app.adapters.instagram import InstagramAdapter
from app.adapters.x import XAdapter
from app.core.settings import Settings


def get_adapter(platform_name: str, settings: Settings) -> PlatformAdapter:
    """Return the correct platform adapter instance based on platform name."""
    if platform_name == "instagram":
        return InstagramAdapter(settings)
    if platform_name == "x":
        return XAdapter(settings)
    
    raise ValueError(f"Unknown platform adapter requested: {platform_name}")
