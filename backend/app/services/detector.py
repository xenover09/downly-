"""Automatic platform detection and URL validation."""

from __future__ import annotations

from dataclasses import dataclass

from app.core.exceptions import UnsupportedPlatformError
from app.core.security import (
    INSTAGRAM_HOSTS,
    FACEBOOK_HOSTS,
    TIKTOK_HOSTS,
    YOUTUBE_HOSTS,
    SanitizedUrl,
    is_allowed_pinterest_host,
    sanitize_and_validate_url,
    verify_allowed_host,
)
from app.schemas.media import PlatformName


@dataclass(frozen=True)
class DetectedTarget:
    platform: PlatformName
    sanitized_url: SanitizedUrl


def detect_platform(raw_url: str) -> DetectedTarget:
    """Validate URL syntax/safety and detect which supported platform owns the domain."""
    sanitized = sanitize_and_validate_url(raw_url)
    host = sanitized.hostname

    if verify_allowed_host(host, YOUTUBE_HOSTS):
        return DetectedTarget(platform=PlatformName.YOUTUBE, sanitized_url=sanitized)

    if verify_allowed_host(host, INSTAGRAM_HOSTS):
        return DetectedTarget(platform=PlatformName.INSTAGRAM, sanitized_url=sanitized)

    if is_allowed_pinterest_host(host):
        return DetectedTarget(platform=PlatformName.PINTEREST, sanitized_url=sanitized)

    if verify_allowed_host(host, FACEBOOK_HOSTS):
        return DetectedTarget(platform=PlatformName.FACEBOOK, sanitized_url=sanitized)

    if verify_allowed_host(host, TIKTOK_HOSTS):
        return DetectedTarget(platform=PlatformName.TIKTOK, sanitized_url=sanitized)

    raise UnsupportedPlatformError(
        f"Domain '{host}' is not supported by DOWNLY.",
        detail=(
            "Supported platforms are YouTube, Instagram, Pinterest, Facebook, and TikTok "
            "(including fb.watch, vm.tiktok.com, and vt.tiktok.com)."
        ),
    )
