"""
app/database/session.py
───────────────────────
SQLAlchemy engine, session factory, and shared declarative base.

Design decisions:
- Synchronous SQLAlchemy is used intentionally. FastAPI handles sync
  dependencies in a thread pool, so this is safe and avoids the complexity
  of async session management with APScheduler.
- SQLite WAL mode is enabled for better concurrent read performance.
- Foreign key enforcement is enabled (SQLite disables it by default).
"""
import logging
from typing import Generator

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.settings import get_settings

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    """Shared declarative base inherited by all ORM models.

    Centralising the base here means Alembic's env.py only needs to import
    this one object to discover every model for autogenerate migrations.
    """


def _build_engine():
    """Build and configure the SQLAlchemy engine from application settings."""
    settings = get_settings()
    connect_args = {}

    if settings.DATABASE_URL.startswith("sqlite"):
        # check_same_thread=False is required when using a single SQLite
        # connection across multiple threads (e.g. APScheduler + FastAPI).
        connect_args["check_same_thread"] = False

    engine = create_engine(
        settings.DATABASE_URL,
        connect_args=connect_args,
        # echo=True floods logs with SQL; only enable in DEBUG mode
        echo=settings.DEBUG,
    )

    if settings.DATABASE_URL.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _set_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
            """Apply SQLite performance and integrity pragmas on every new connection."""
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")   # Write-Ahead Logging
            cursor.execute("PRAGMA foreign_keys=ON")    # Enforce FK constraints
            cursor.execute("PRAGMA synchronous=NORMAL") # Balance durability/speed
            cursor.close()

    logger.info("Database engine initialised: %s", settings.DATABASE_URL)
    return engine


engine = _build_engine()

SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    # expire_on_commit=False prevents DetachedInstanceError when returning
    # ORM objects from endpoints after the session is closed.
    expire_on_commit=False,
)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency that provides a request-scoped database session.

    Usage:
        @router.get("/example")
        def example(db: Session = Depends(get_db)):
            ...
    """
    db: Session = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
