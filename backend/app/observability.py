"""Optional error tracking (Sentry).

Nothing is reported unless ``SENTRY_DSN`` is set, so local development, tests
and anyone who does not want an external tracker are unaffected. When a DSN
is configured, unhandled server errors are reported by the FastAPI error
handler through :func:`capture_exception`.

Automatic framework integrations are turned off on purpose: the application
reports the errors its own handler sees, once, with only the tags that are
safe to send (a request id and the route). No request bodies, headers, or
user data leave the server.
"""

from __future__ import annotations

import logging

from .config import settings

logger = logging.getLogger(__name__)

_active = False


def init_error_tracking() -> bool:
    """Start Sentry when a DSN is configured. Returns whether it is active."""
    global _active
    if _active:
        return True
    if not settings.sentry_dsn:
        return False
    try:
        import sentry_sdk
    except ImportError:  # the dependency is optional at runtime
        logger.warning("sentry_unavailable")
        return False
    try:
        sentry_sdk.init(
            dsn=settings.sentry_dsn,
            environment=settings.environment,
            traces_sample_rate=settings.sentry_traces_sample_rate,
            send_default_pii=False,
            auto_enabling_integrations=False,
            default_integrations=False,
        )
    except Exception:
        logger.exception("sentry_init_failed")
        return False
    _active = True
    logger.info("error_tracking_enabled", extra={"environment": settings.environment})
    return True


def is_active() -> bool:
    return _active


def capture_exception(
    error: BaseException | None = None,
    *,
    request_id: str | None = None,
    method: str | None = None,
    path: str | None = None,
) -> None:
    """Report an unhandled error when error tracking is active. Never raises."""
    if not _active:
        return
    try:
        import sentry_sdk

        with sentry_sdk.push_scope() as scope:
            if request_id:
                scope.set_tag("request_id", request_id)
            if method:
                scope.set_tag("method", method)
            if path:
                scope.set_tag("path", path)
            sentry_sdk.capture_exception(error)
    except Exception:
        logger.debug("sentry_capture_failed", exc_info=True)
