"""Structured exception hierarchy for DOWNLY."""

from __future__ import annotations

from typing import Optional


class DownlyError(Exception):
    """Base application exception carrying HTTP status and machine-readable code."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "internal_error",
        status_code: int = 500,
        detail: Optional[str] = None,
        platform: Optional[str] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.detail = detail
        self.platform = platform


class InvalidUrlError(DownlyError):
    def __init__(self, message: str, *, detail: Optional[str] = None) -> None:
        super().__init__(
            message,
            code="invalid_url",
            status_code=400,
            detail=detail,
        )


class UnsupportedPlatformError(DownlyError):
    def __init__(self, message: str, *, detail: Optional[str] = None) -> None:
        super().__init__(
            message,
            code="unsupported_platform",
            status_code=422,
            detail=detail,
        )


class SsrfBlockedError(DownlyError):
    def __init__(self, message: str = "Target host is blocked by security policy.") -> None:
        super().__init__(
            message,
            code="security_blocked",
            status_code=403,
            detail="Only public HTTPS/HTTP endpoints on approved platform domains are permitted.",
        )


class MediaUnavailableError(DownlyError):
    def __init__(
        self,
        message: str,
        *,
        platform: Optional[str] = None,
        detail: Optional[str] = None,
        status_code: int = 404,
    ) -> None:
        super().__init__(
            message,
            code="media_unavailable",
            status_code=status_code,
            detail=detail,
            platform=platform,
        )


class DownloadNotPermittedError(DownlyError):
    def __init__(
        self,
        message: str,
        *,
        platform: Optional[str] = None,
        detail: Optional[str] = None,
    ) -> None:
        super().__init__(
            message,
            code="download_not_permitted",
            status_code=403,
            detail=detail,
            platform=platform,
        )


class UpstreamApiError(DownlyError):
    def __init__(
        self,
        message: str,
        *,
        platform: Optional[str] = None,
        detail: Optional[str] = None,
        status_code: int = 502,
    ) -> None:
        super().__init__(
            message,
            code="upstream_error",
            status_code=status_code,
            detail=detail,
            platform=platform,
        )


class RateLimitExceededError(DownlyError):
    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__(
            "Rate limit exceeded. Please wait before submitting another request.",
            code="rate_limit_exceeded",
            status_code=429,
            detail=f"Retry after {retry_after_seconds} seconds.",
        )
        self.retry_after_seconds = retry_after_seconds
