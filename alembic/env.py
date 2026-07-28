"""
alembic/env.py
───────────────
Alembic migration environment.

Configured to:
- Read DATABASE_URL from application settings (not alembic.ini)
- Import all ORM models via app.database.session.Base for autogenerate support
- Suppress Alembic's own logging config so our structured logger stays in control
"""
from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool

from alembic import context

# ── Alembic config object ─────────────────────────────────────────────────────
alembic_cfg = context.config

# Only configure Alembic's file-based logging if explicitly set.
# In production we use our own structured logger.
if alembic_cfg.config_file_name is not None:
    fileConfig(alembic_cfg.config_file_name)

# ── Import models so Alembic autogenerate can detect schema changes ───────────
# This MUST import all model modules before target_metadata is read.
from app.database.session import Base  # noqa: E402
import app.models  # noqa: E402, F401  — triggers all model imports via __init__

target_metadata = Base.metadata

# ── Override sqlalchemy.url from application settings ────────────────────────
# This ensures Alembic and the application always use the same DATABASE_URL.
from app.core.settings import get_settings  # noqa: E402

_settings = get_settings()
alembic_cfg.set_main_option("sqlalchemy.url", _settings.DATABASE_URL)


# ── Migration runners ─────────────────────────────────────────────────────────

def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode (no live DB connection required)."""
    url = alembic_cfg.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode (uses a live DB connection)."""
    connectable = engine_from_config(
        alembic_cfg.get_section(alembic_cfg.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
