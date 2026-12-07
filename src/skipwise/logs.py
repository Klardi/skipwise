"""Logging setup: one plain-text format on stderr, configured once by the app factory."""

import logging
from logging.config import dictConfig

from skipwise.config import LogLevel


def configure_logging(level: LogLevel) -> None:
    """Send skipwise logs to stderr. Never log secrets or user goal text (AGENTS.md)."""
    dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": False,
            "formatters": {
                "plain": {"format": "%(asctime)s %(levelname)-7s %(name)s: %(message)s"}
            },
            "handlers": {"stderr": {"class": "logging.StreamHandler", "formatter": "plain"}},
            "loggers": {"skipwise": {"handlers": ["stderr"], "level": level, "propagate": False}},
        }
    )
    logging.getLogger(__name__).debug("logging configured at %s", level)
