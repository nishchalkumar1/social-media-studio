"""
app/api/deps.py
───────────────
Shared FastAPI dependencies injected into route handlers.

Keeping all dependency definitions in one place:
- Avoids duplicate Depends() boilerplate across routers
- Makes test overrides easy (override one import, not many)
- Single location for wiring services and adapters
"""
from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.core.settings import Settings, get_settings
from app.database.session import get_db
from app.services.ai_providers.base import AIProvider

# ── Typed dependency aliases ──────────────────────────────────────────────────

DbSession = Annotated[Session, Depends(get_db)]
AppSettings = Annotated[Settings, Depends(get_settings)]


# ── AI Provider (singleton) ───────────────────────────────────────────────────

@lru_cache
def _get_ai_provider() -> AIProvider:
    """Build and cache the AI provider singleton.

    lru_cache ensures the provider (and its SDK client) is instantiated
    exactly once per process. In tests, call _get_ai_provider.cache_clear()
    before injecting a mock.
    """
    from app.services.ai_providers.factory import create_ai_provider
    return create_ai_provider(get_settings())


def get_ai_provider() -> AIProvider:
    """FastAPI dependency that returns the cached AIProvider instance."""
    return _get_ai_provider()


AIProviderDep = Annotated[AIProvider, Depends(get_ai_provider)]
