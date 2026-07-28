"""
app/api/deps.py
───────────────
Shared FastAPI dependencies injected into route handlers.

Keeping all dependency definitions in one place:
- Avoids duplicate Depends() boilerplate across routers
- Makes test overrides easy (override one import, not many)
- Provides a single location to wire adapters and services
"""
from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.core.settings import Settings, get_settings
from app.database.session import get_db

# ── Typed dependency aliases ──────────────────────────────────────────────────
# Use these in route signatures for clean, readable parameter lists.

DbSession = Annotated[Session, Depends(get_db)]
AppSettings = Annotated[Settings, Depends(get_settings)]
