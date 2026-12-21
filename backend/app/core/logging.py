"""Privacy-conscious structured logging utilities."""

from __future__ import annotations

import logging
from urllib.parse import urlsplit


def configure_logging(level_name: str = "INFO") -> None:
    """Configure root logger without exposing sensitive user query data."""
    level = getattr(logging, level_name.upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    # Prevent verbose third-party loggers from printing full URLs with tokens.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


def sanitize_url_for_log(raw_url: str) -> str:
    """Strip query parameters and credentials before logging a URL."""
    try:
        parsed = urlsplit(raw_url)
        host = parsed.hostname or "unknown"
        return f"{parsed.scheme}://{host}{parsed.path}"
    except Exception:
        return "<unparseable-url>"
