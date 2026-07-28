"""
main.py
───────
Root entry point for the Social Media Studio API server.

Usage:
    python main.py                  # Run with settings from .env
    uvicorn app.main:app --reload   # Development with hot-reload
"""
import uvicorn

if __name__ == "__main__":
    from app.core.settings import get_settings

    settings = get_settings()

    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=settings.DEBUG,
        # Disable uvicorn's default logging config — we configure our own
        log_config=None,
        access_log=False,
    )
