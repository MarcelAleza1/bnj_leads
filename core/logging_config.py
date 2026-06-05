import logging
import sys

import structlog


def configure_logging(debug: bool = False, sentry_dsn: str = "") -> None:
    """Configure structlog + stdlib logging + optional Sentry."""

    log_level = logging.DEBUG if debug else logging.INFO

    # stdlib logging
    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=log_level,
    )
    # Silence noisy libraries
    for noisy in ["httpx", "httpcore", "asyncio", "urllib3", "hpack"]:
        logging.getLogger(noisy).setLevel(logging.WARNING)

    shared_processors: list = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]

    if debug:
        renderer = structlog.dev.ConsoleRenderer(colors=True)
    else:
        renderer = structlog.processors.JSONRenderer()

    structlog.configure(
        processors=shared_processors + [renderer],
        wrapper_class=structlog.make_filtering_bound_logger(log_level),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )

    if sentry_dsn:
        import sentry_sdk
        integrations = []
        try:
            from sentry_sdk.integrations.celery import CeleryIntegration
            integrations.append(CeleryIntegration())
        except Exception:
            pass
        try:
            from sentry_sdk.integrations.sqlalchemy import SqlalchemyIntegration
            integrations.append(SqlalchemyIntegration())
        except Exception:
            pass
        sentry_sdk.init(
            dsn=sentry_dsn,
            integrations=integrations,
            traces_sample_rate=0.1,
            environment="production",
            send_default_pii=False,
        )


def get_logger(name: str) -> structlog.BoundLogger:
    return structlog.get_logger(name)
