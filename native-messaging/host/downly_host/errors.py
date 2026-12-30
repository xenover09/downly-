"""Structured errors surfaced by the native messaging host."""

from __future__ import annotations

from typing import Any, Optional


class HostError(Exception):
    """A safe, machine-readable error returned to the browser extension."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        detail: Optional[str] = None,
        http_status: Optional[int] = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.detail = detail
        self.http_status = http_status

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.detail:
            payload["detail"] = self.detail
        return payload


class FramingError(HostError):
    """Raised when a native messaging frame is malformed or too large."""


def clean_text(value: Any, max_length: int) -> str:
    """Normalize untrusted display text: single line, no control chars, capped."""
    if not isinstance(value, str):
        return ""
    cleaned = "".join(ch if ch >= " " and ch != "\x7f" else " " for ch in value)
    cleaned = " ".join(cleaned.split())
    return cleaned[:max_length]
