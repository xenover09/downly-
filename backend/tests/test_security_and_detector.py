"""Tests for URL sanitization, SSRF protection, signed download tokens, and platform detection."""

from __future__ import annotations

import socket
import time

import pytest

from app.core.exceptions import InvalidUrlError, SsrfBlockedError, UnsupportedPlatformError
from app.core.security import (
    create_download_token,
    sanitize_and_validate_url,
    sanitize_filename,
    verify_download_token,
    verify_public_dns_resolution,
)
from app.schemas.media import PlatformName
from app.services.detector import detect_platform


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", PlatformName.YOUTUBE),
        ("https://youtube.com/watch?v=dQw4w9WgXcQ", PlatformName.YOUTUBE),
        ("https://m.youtube.com/watch?v=dQw4w9WgXcQ", PlatformName.YOUTUBE),
        ("https://youtu.be/dQw4w9WgXcQ", PlatformName.YOUTUBE),
        ("https://www.instagram.com/reel/C12345abcde/", PlatformName.INSTAGRAM),
        ("https://instagram.com/p/C12345abcde/", PlatformName.INSTAGRAM),
        ("https://www.pinterest.com/pin/1234567890/", PlatformName.PINTEREST),
        ("https://pinterest.com/pin/1234567890/", PlatformName.PINTEREST),
        ("https://pin.it/abc123XYZ", PlatformName.PINTEREST),
        ("https://www.tiktok.com/@creator/video/7312345678901234567", PlatformName.TIKTOK),
        ("https://www.tiktok.com/@creator/photo/7312345678901234567", PlatformName.TIKTOK),
        ("https://m.tiktok.com/v/7312345678901234567.html", PlatformName.TIKTOK),
        ("https://vm.tiktok.com/ZMabc123/", PlatformName.TIKTOK),
        ("https://vt.tiktok.com/ZSabc123/", PlatformName.TIKTOK),
    ],
)
def test_detect_supported_platforms(url: str, expected: PlatformName) -> None:
    detected = detect_platform(url)
    assert detected.platform == expected


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "   ",
        "not-a-url",
        "ftp://youtube.com/watch?v=dQw4w9WgXcQ",
        "javascript:alert(1)",
        "file:///etc/passwd",
        "https://youtube.com/watch?v=abc def",
    ],
)
def test_reject_invalid_urls(bad_url: str) -> None:
    with pytest.raises(InvalidUrlError):
        detect_platform(bad_url)


@pytest.mark.parametrize(
    "ssrf_url",
    [
        "http://127.0.0.1/admin",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]/",
        "http://localhost:8000/api/v1/health",
        "https://metadata.internal/secrets",
        "https://printer.local/status",
        "https://user:pass@youtube.com/watch?v=dQw4w9WgXcQ",
        "https://youtube.com:8443/watch?v=dQw4w9WgXcQ",
    ],
)
def test_reject_ssrf_and_malicious_urls(ssrf_url: str) -> None:
    with pytest.raises(SsrfBlockedError):
        detect_platform(ssrf_url)


@pytest.mark.parametrize(
    "unsupported_url",
    [
        "https://vimeo.com/123456",
        "https://www.threads.net/@user/post/123456",
        "https://www.tiktok.com.evil.example/@user/video/123456",
        "https://evil-youtube.com/watch?v=dQw4w9WgXcQ",
        "https://youtube.com.attacker.tld/watch?v=dQw4w9WgXcQ",
    ],
)
def test_reject_unsupported_or_lookalike_domains(unsupported_url: str) -> None:
    with pytest.raises(UnsupportedPlatformError):
        detect_platform(unsupported_url)


def test_dns_ssrf_guard_blocks_private_resolution(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_getaddrinfo(*args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.12", 0))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    with pytest.raises(SsrfBlockedError):
        verify_public_dns_resolution("youtube.com")


def test_dns_ssrf_guard_allows_public_resolution(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_getaddrinfo(*args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("142.250.190.46", 0))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    verify_public_dns_resolution("youtube.com")


def test_download_token_sign_verify_and_tamper_detection() -> None:
    secret = "super-secret-signing-key-for-tests"
    token = create_download_token(
        secret=secret,
        media_url="https://i.pinimg.com/originals/aa/bb/cc/sample.jpg",
        filename="sample.jpg",
        mime_type="image/jpeg",
        platform="pinterest",
        ttl_seconds=300,
    )
    url, filename, mime, platform = verify_download_token(token, secret)
    assert url == "https://i.pinimg.com/originals/aa/bb/cc/sample.jpg"
    assert filename == "sample.jpg"
    assert mime == "image/jpeg"
    assert platform == "pinterest"

    # Tampered signature fails
    payload_part, sig_part = token.split(".", 1)
    tampered = f"{payload_part}.{'A' * len(sig_part)}"
    with pytest.raises(SsrfBlockedError):
        verify_download_token(tampered, secret)

    # Expired token fails
    expired = create_download_token(
        secret=secret,
        media_url="https://i.pinimg.com/originals/aa/bb/cc/sample.jpg",
        filename="sample.jpg",
        mime_type="image/jpeg",
        platform="pinterest",
        ttl_seconds=-10,
    )
    with pytest.raises(InvalidUrlError):
        verify_download_token(expired, secret)


def test_download_token_blocks_non_cdn_host() -> None:
    secret = "super-secret-signing-key-for-tests"
    token = create_download_token(
        secret=secret,
        media_url="https://evil.example.com/payload.jpg",
        filename="payload.jpg",
        mime_type="image/jpeg",
        platform="pinterest",
        ttl_seconds=300,
    )
    with pytest.raises(SsrfBlockedError):
        verify_download_token(token, secret)


def test_sanitize_filename_prevents_path_traversal() -> None:
    assert sanitize_filename("../../etc/passwd", "jpg") == "etc_passwd.jpg"
    assert sanitize_filename("My Cool Pin! (2026)", "png") == "My_Cool_Pin_2026.png"
    assert sanitize_filename("", "mp4") == "downly_media.mp4"
    sanitized = sanitize_and_validate_url("https://WWW.YouTube.COM/watch?v=dQw4w9WgXcQ")
    assert sanitized.hostname == "www.youtube.com"
