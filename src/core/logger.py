from __future__ import annotations

import logging
import sys
from typing import Any


APP_LOGGER_NAME = "naija_gym_buddy"
LOG_FORMAT = "%(asctime)s | %(levelname)s | %(name)s | %(message)s"


def configure_logging(level: str = "INFO") -> None:
    logger = logging.getLogger(APP_LOGGER_NAME)
    logger.setLevel(_log_level(level))
    logger.propagate = False

    if any(getattr(handler, "_naija_gym_buddy_handler", False) for handler in logger.handlers):
        return

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    handler._naija_gym_buddy_handler = True  # type: ignore[attr-defined]
    logger.addHandler(handler)


def get_logger(name: str | None = None) -> logging.Logger:
    configure_logging()
    if not name:
        return logging.getLogger(APP_LOGGER_NAME)
    return logging.getLogger(f"{APP_LOGGER_NAME}.{name}")


def preview(value: Any, limit: int = 140) -> str:
    text = " ".join(str(value).split())
    if len(text) <= limit:
        return text
    return f"{text[: limit - 3]}..."


def _log_level(level: str) -> int:
    normalized = level.upper()
    value = getattr(logging, normalized, logging.INFO)
    return value if isinstance(value, int) else logging.INFO
