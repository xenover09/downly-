"""Security utilities: URL validation, SSRF protection, domain allowlisting, and signed download tokens."""

from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import re
import socket
import time
from dataclasses import dataclass
from typing import Iterable, Optional, Tuple
from urllib.parse import urlsplit, urlunsplit

from app.core.exceptions import InvalidUrlError, SsrfBlockedError

MAX_URL_LENGTH = 2048
_CONTROL_OR_SPACE_RE = re.compile(r"[\x00-\x1f\x7f\s]")
_COUNTRY_PINTEREST_RE = re.compile(r"^[a-z]{2}\.pinterest\.com$")
_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")

YOUTUBE_HOSTS = frozenset({"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"})
INSTAGRAM_HOSTS = frozenset({"instagram.com", "www.instagram.com"})
PINTEREST_BASE_HOSTS = frozenset({"pinterest.com", "www.pinterest.com", "pin.it"})
PINTEREST_REDIRECT_EXTRA_HOSTS = frozenset({"api.pinterest.com"})
FACEBOOK_HOSTS = frozenset({"facebook.com", "www.facebook.com", "m.facebook.com", "web.facebook.com", "fb.watch"})
TIKTOK_HOSTS = frozenset({"tiktok.com", "www.tiktok.com", "m.tiktok.com", "vm.tiktok.com", "vt.tiktok.com"})

ALLOWED_MEDIA_CDN_EXACT = frozenset(
    {
        "i.ytimg.com",
        "img.youtube.com",
        "i.pinimg.com",
        "v.pinimg.com",
        "v1.pinimg.com",
    }
)
ALLOWED_MEDIA_CDN_SUFFIXES = (
    ".cdninstagram.com",
    ".fbcdn.net",
    ".tiktokcdn.com",
    ".tiktokcdn-us.com",
    ".tiktokcdn-eu.com",
)

ALLOWED_DOWNLOAD_MIME_PREFIXES = ("image/", "video/", "audio/")


@dataclass(frozen=True)
class SanitizedUrl:
    raw: str
    normalized: str
    scheme: str
    hostname: str
    path: str
    query: str


def is_allowed_pinterest_host(hostname: str) -> bool:
    host = hostname.lower().rstrip(".")
    return host in PINTEREST_BASE_HOSTS or bool(_COUNTRY_PINTEREST_RE.match(host))


def is_allowed_pinterest_redirect_host(hostname: str) -> bool:
    host = hostname.lower().rstrip(".")
    return is_allowed_pinterest_host(host) or host in PINTEREST_REDIRECT_EXTRA_HOSTS


def is_allowed_media_cdn_host(hostname: str) -> bool:
    host = hostname.lower().rstrip(".")
    if host in ALLOWED_MEDIA_CDN_EXACT:
        return True
    return any(
        host.endswith(suffix) and len(host) > len(suffix)
        for suffix in ALLOWED_MEDIA_CDN_SUFFIXES
    )


def sanitize_and_validate_url(raw_url: str) -> SanitizedUrl:
    """Strictly parse and validate an untrusted user-supplied URL."""
    if not isinstance(raw_url, str):
        raise InvalidUrlError("URL must be a text string.")

    trimmed = raw_url.strip()
    if not trimmed:
        raise InvalidUrlError("Please enter a media URL.")

    if len(trimmed) > MAX_URL_LENGTH:
        raise InvalidUrlError(
            "URL exceeds maximum allowed length.",
            detail=f"Maximum supported URL length is {MAX_URL_LENGTH} characters.",
        )

    if _CONTROL_OR_SPACE_RE.search(trimmed):
        raise InvalidUrlError("URL contains invalid whitespace or control characters.")

    try:
        parsed = urlsplit(trimmed)
    except ValueError as exc:
        raise InvalidUrlError("Malformed URL syntax.") from exc

    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        raise InvalidUrlError(
            "Only HTTP and HTTPS URLs are supported.",
            detail="Ensure the link starts with https:// or http://.",
        )

    if parsed.username is not None or parsed.password is not None:
        raise SsrfBlockedError("URLs containing embedded credentials are not permitted.")

    if not parsed.netloc or not parsed.hostname:
        raise InvalidUrlError("URL must include a valid domain name.")

    hostname = parsed.hostname.lower().rstrip(".")

    # Reject raw IP addresses and local/internal hostnames to mitigate SSRF.
    try:
        ipaddress.ip_address(hostname)
        raise SsrfBlockedError("Direct IP address URLs are not permitted.")
    except ValueError:
        pass

    if (
        hostname == "localhost"
        or hostname.endswith(".localhost")
        or hostname.endswith(".local")
        or hostname.endswith(".internal")
        or "." not in hostname
    ):
        raise SsrfBlockedError("Local or internal hostnames are not permitted.")

    try:
        port = parsed.port
    except ValueError as exc:
        raise InvalidUrlError("Invalid port specified in URL.") from exc

    if port is not None and port not in (80, 443):
        raise SsrfBlockedError("Non-standard network ports are not permitted.")

    normalized = urlunsplit((scheme, hostname, parsed.path or "/", parsed.query, ""))
    return SanitizedUrl(
        raw=trimmed,
        normalized=normalized,
        scheme=scheme,
        hostname=hostname,
        path=parsed.path or "/",
        query=parsed.query,
    )


def _is_public_ip(ip_str: str) -> bool:
    try:
        ip_obj = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    return (
        ip_obj.is_global
        and not ip_obj.is_private
        and not ip_obj.is_loopback
        and not ip_obj.is_link_local
        and not ip_obj.is_multicast
        and not ip_obj.is_reserved
        and not ip_obj.is_unspecified
    )


def verify_public_dns_resolution(hostname: str) -> None:
    """Resolve hostname via DNS and verify every resolved IP is globally routable."""
    try:
        records = socket.getaddrinfo(hostname, None, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise SsrfBlockedError(f"Could not safely resolve hostname '{hostname}'.") from exc

    if not records:
        raise SsrfBlockedError(f"Hostname '{hostname}' resolved to no addresses.")

    for record in records:
        sockaddr = record[4]
        ip_str = sockaddr[0]
        if not _is_public_ip(ip_str):
            raise SsrfBlockedError(
                "Target domain resolved to a restricted or non-public network address."
            )


def verify_allowed_host(hostname: str, allowed_hosts: Iterable[str]) -> bool:
    host = hostname.lower().rstrip(".")
    return host in set(allowed_hosts)


def sanitize_filename(name: str, default_ext: str = "bin") -> str:
    """Produce a safe ASCII filename for Content-Disposition headers."""
    cleaned = _SAFE_FILENAME_RE.sub("_", (name or "downly_media").strip()).strip("._-")
    if not cleaned:
        cleaned = "downly_media"
    cleaned = cleaned[:80]
    ext = re.sub(r"[^A-Za-z0-9]", "", default_ext.lower())[:8] or "bin"
    if not cleaned.lower().endswith(f".{ext}"):
        return f"{cleaned}.{ext}"
    return cleaned


def create_download_token(
    *,
    secret: str,
    media_url: str,
    filename: str,
    mime_type: str,
    platform: str,
    ttl_seconds: int = 600,
) -> str:
    """Create a short-lived HMAC-SHA256 signed download token."""
    payload = {
        "u": media_url,
        "f": filename,
        "m": mime_type,
        "p": platform,
        "exp": int(time.time()) + ttl_seconds,
    }
    raw_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    encoded_payload = base64.urlsafe_b64encode(raw_bytes).rstrip(b"=").decode("ascii")
    sig = hmac.new(secret.encode("utf-8"), encoded_payload.encode("ascii"), hashlib.sha256).digest()
    encoded_sig = base64.urlsafe_b64encode(sig).rstrip(b"=").decode("ascii")
    return f"{encoded_payload}.{encoded_sig}"


def verify_download_token(token: str, secret: str) -> Tuple[str, str, str, str]:
    """Verify HMAC signature, expiry, and CDN safety of a download token."""
    if not token or "." not in token or len(token) > 4096:
        raise InvalidUrlError("Invalid or malformed download token.")

    encoded_payload, encoded_sig = token.split(".", 1)
    expected_sig = hmac.new(
        secret.encode("utf-8"),
        encoded_payload.encode("ascii"),
        hashlib.sha256,
    ).digest()
    expected_sig_b64 = base64.urlsafe_b64encode(expected_sig).rstrip(b"=").decode("ascii")

    if not hmac.compare_digest(encoded_sig, expected_sig_b64):
        raise SsrfBlockedError("Download token signature verification failed.")

    padding = "=" * (-len(encoded_payload) % 4)
    try:
        payload = json.loads(base64.urlsafe_b64decode(encoded_payload + padding).decode("utf-8"))
    except Exception as exc:
        raise InvalidUrlError("Corrupted download token payload.") from exc

    exp = payload.get("exp", 0)
    if not isinstance(exp, int) or exp < int(time.time()):
        raise InvalidUrlError(
            "Download link has expired.",
            detail="Please fetch the media details again to generate a fresh link.",
        )

    media_url = payload.get("u", "")
    filename = payload.get("f", "downly_media.bin")
    mime_type = payload.get("m", "application/octet-stream")
    platform = payload.get("p", "unknown")

    sanitized = sanitize_and_validate_url(media_url)
    if not is_allowed_media_cdn_host(sanitized.hostname):
        raise SsrfBlockedError("Media CDN host is not on the authorized allowlist.")

    return sanitized.normalized, filename, mime_type, platform
