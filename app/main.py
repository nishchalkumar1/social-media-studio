"""
app/main.py
───────────
FastAPI application factory and lifespan event handler.

Responsibilities:
- Construct the FastAPI app with metadata for Swagger/ReDoc
- Register request-ID middleware
- Register a global domain exception handler
- Wire up all API routers
- Expose the /health endpoint
- Manage startup (DB table creation) and shutdown (engine dispose)
"""
import logging
import uuid
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.core.exceptions import (
    CampaignNotFoundError,
    SocialStudioError,
    WebhookVerificationError,
)
from app.core.logging import configure_logging, request_id_var
from app.core.settings import get_settings
from app.database.session import Base, engine

logger = logging.getLogger(__name__)
_settings = get_settings()


# ── Lifespan ──────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Manage application startup and graceful shutdown.

    Startup:
        1. Configure structured logging
        2. Create all database tables (idempotent)
        3. (Stage 7) Start APScheduler

    Shutdown:
        1. (Stage 7) Stop APScheduler
        2. Dispose SQLAlchemy engine connection pool
    """
    # ── Startup ───────────────────────────────────────────────────────────────
    configure_logging(level=logging.DEBUG if _settings.DEBUG else logging.INFO)
    logger.info("Starting %s v%s", _settings.APP_NAME, _settings.APP_VERSION)

    # Create tables if they don't exist. In production this is replaced by
    # running `alembic upgrade head` before starting the server.
    Base.metadata.create_all(bind=engine)
    logger.info("Database schema ensured.")

    # Ensure storage directories exist
    import os
    for sub in ("uploads", "generated", "variants"):
        os.makedirs(os.path.join(_settings.STORAGE_BASE_DIR, sub), exist_ok=True)
    logger.info("Storage directories ready.")

    # Start the APScheduler
    from app.services.scheduler import start_scheduler, stop_scheduler
    start_scheduler()

    yield

    # ── Shutdown ──────────────────────────────────────────────────────────────
    logger.info("Shutting down %s", _settings.APP_NAME)
    stop_scheduler()
    engine.dispose()
    logger.info("Database connections closed.")


# ── Application Factory ───────────────────────────────────────────────────────

def create_app() -> FastAPI:
    """Construct and fully configure the FastAPI application.

    Returns a ready-to-serve FastAPI instance. Separating construction from
    the module-level `app` object allows easy instantiation in tests without
    side effects.
    """
    application = FastAPI(
        title=_settings.APP_NAME,
        version=_settings.APP_VERSION,
        description=(
            "Production-quality social media campaign management API. "
            "Supports multi-platform publishing, AI caption generation, "
            "image variant processing, and webhook status callbacks."
        ),
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    # ── Middleware ─────────────────────────────────────────────────────────────

    @application.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        """Inject a unique request ID into the logging context and response headers.

        Reads X-Request-ID from incoming headers (useful for distributed tracing)
        or generates a fresh UUID if absent.
        """
        rid = request.headers.get("X-Request-ID", str(uuid.uuid4()))
        token = request_id_var.set(rid)
        try:
            response = await call_next(request)
        finally:
            request_id_var.reset(token)
        response.headers["X-Request-ID"] = rid
        return response

    # ── Exception Handlers ────────────────────────────────────────────────────

    @application.exception_handler(CampaignNotFoundError)
    async def campaign_not_found_handler(request: Request, exc: CampaignNotFoundError):
        """Return 404 for missing campaigns."""
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={"detail": str(exc)},
        )

    @application.exception_handler(WebhookVerificationError)
    async def webhook_verification_handler(request: Request, exc: WebhookVerificationError):
        """Return 400 for forged webhook signatures."""
        logger.warning("Webhook HMAC verification failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"detail": "Invalid webhook signature."},
        )

    @application.exception_handler(SocialStudioError)
    async def domain_error_handler(request: Request, exc: SocialStudioError):
        """Catch-all handler for remaining domain errors — returns 400."""
        logger.warning("Domain error on %s %s: %s", request.method, request.url.path, exc)
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"detail": str(exc)},
        )

    # ── Routers ───────────────────────────────────────────────────────────────

    from app.api import campaigns, webhooks, auth, ui  # noqa: PLC0415
    
    application.include_router(
        ui.router,
        tags=["UI"],
    )
    application.include_router(
        campaigns.router,
        prefix="/campaigns",
        tags=["Campaigns"],
    )
    application.include_router(
        auth.router,
        prefix="/auth",
        tags=["Auth"],
    )
    application.include_router(
        webhooks.router,
        prefix="/webhook",
        tags=["Webhooks"],
    )

    # ── System Endpoints ──────────────────────────────────────────────────────

    @application.get(
        "/health",
        tags=["System"],
        summary="Health check",
        description="Returns the application name and version. Use for liveness probes.",
    )
    async def health():
        """Return service health status."""
        return {
            "status": "ok",
            "app": _settings.APP_NAME,
            "version": _settings.APP_VERSION,
        }

    # Mount static assets and storage directory for UI access
    import os
    # Ensure static exists
    os.makedirs(os.path.join(os.path.dirname(__file__), "static"), exist_ok=True)
    application.mount("/static", StaticFiles(directory=os.path.join(os.path.dirname(__file__), "static")), name="static")
    application.mount("/storage", StaticFiles(directory=_settings.STORAGE_BASE_DIR), name="storage")

    logger.info("Application factory complete — routes registered.")
    return application


# Module-level app instance consumed by Uvicorn
app = create_app()
