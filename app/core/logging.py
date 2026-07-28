"""
app/core/logging.py
───────────────────
Structured logging configuration with per-request context variables.

Every log line includes:
    timestamp | level | request_id | campaign_id | job_id | platform | logger | message

Context values are stored in ContextVar so they propagate automatically
across async boundaries without being passed as function arguments.
"""
import logging
import sys
from contextvars import ContextVar

# ── Context Variables ─────────────────────────────────────────────────────────
# Set at the API / worker boundary; read automatically by ContextFilter below.

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")
campaign_id_var: ContextVar[str] = ContextVar("campaign_id", default="-")
job_id_var: ContextVar[str] = ContextVar("job_id", default="-")
platform_var: ContextVar[str] = ContextVar("platform", default="-")


class ContextFilter(logging.Filter):
    """Inject context-variable values into every LogRecord.

    This filter is attached to the root logger's handler so it applies
    to all loggers in the application tree.
    """

    def filter(self, record: logging.LogRecord) -> bool:  # noqa: A003
        record.request_id = request_id_var.get()
        record.campaign_id = campaign_id_var.get()
        record.job_id = job_id_var.get()
        record.platform = platform_var.get()
        return True


_LOG_FORMAT = (
    "%(asctime)s | %(levelname)-8s | "
    "req=%(request_id)s | cid=%(campaign_id)s | "
    "job=%(job_id)s | plt=%(platform)s | "
    "%(name)s | %(message)s"
)


def configure_logging(level: int = logging.INFO) -> None:
    """Configure application-wide structured logging.

    Should be called exactly once at startup inside the FastAPI lifespan.
    Calling it multiple times is safe (handlers are cleared first).
    """
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter(_LOG_FORMAT, datefmt="%Y-%m-%dT%H:%M:%S"))
    handler.addFilter(ContextFilter())

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level)

    # Reduce noise from third-party libraries
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
    logging.getLogger("apscheduler").setLevel(logging.INFO)
