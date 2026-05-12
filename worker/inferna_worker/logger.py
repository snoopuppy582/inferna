from __future__ import annotations

import logging

import structlog


def setup_logging(log_level: str = "INFO", node_name: str = "") -> structlog.stdlib.BoundLogger:
    """Configure structlog for JSON structured logging.

    Call once at process startup. Returns a bound logger with an optional
    ``node`` key set to *node_name* (or ``"unknown"`` when empty).
    """
    structlog.configure(
        processors=[
            structlog.stdlib.filter_by_level,
            structlog.stdlib.add_logger_name,
            structlog.stdlib.add_log_level,
            structlog.stdlib.PositionalArgumentsFormatter(),
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.UnicodeDecoder(),
            structlog.processors.JSONRenderer(),
        ],
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )
    logging.basicConfig(
        format="%(message)s",
        level=getattr(logging, log_level.upper(), logging.INFO),
    )
    return structlog.get_logger(node=node_name or "unknown")
