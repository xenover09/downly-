"""URL allowlist mirroring the DOWNLY backend's supported platform hosts.

The desktop engine performs its own full URL/SSRF validation; this module is
defence in depth so the native host never forwards unrelated URLs to the local
engine on behalf of a web page.
"""

from __future__ import annotations

import re
from typing import Optional
from urllib.parse import urlsplit

from .constants import MAX_URL_LENGTH

_CONTROL_OR_SPACE_RE = re.compile(r"[\x00-\x1f\x7f\s]")
_PINTEREST_COUNTRY_RE = re.compile(r"^[a-z]{2}\.pinterest\.com$")

_HOSTS_BY_PLATFORM = {
    "youtube": frozenset({"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}),
    "instagram": frozenset({"instagram.com", "www.instagram.com"}),
    "pinterest": frozenset({"pinterest.com", "www.pinterest.com", "pin.it"}),
    "facebook": frozenset({"facebook.com", "www.facebook.com", "m.facebook.com", "web.facebook.com", "fb.watch"}),
    "tiktok": frozenset({"tiktok.com", "www.tiktok.com", "m.tiktok.com", "vm.tiktok.com", "vt.tiktok.com"}),
}


def platform_for_host(hostname: str) -> Optional[str]:
    host = hostname.lower().rstrip(".")
    for platform, hosts in _HOSTS_BY_PLATFORM.items():
        if host in hosts:
            return platform
    if _PINTEREST_COUNTRY_RE.match(host):
        return "pinterest"
    return None


def platform_for_url(raw_url: str) -> Optional[str]:
    """Return the supported platform ID for a URL, or None if not allowed."""
    if not isinstance(raw_url, str):
        return None
    url = raw_url.strip()
    if not url or len(url) > MAX_URL_LENGTH or _CONTROL_OR_SPACE_RE.search(url):
        return None
    try:
        parsed = urlsplit(url)
    except ValueError:
        return None
    if parsed.scheme.lower() not in ("http", "https"):
        return None
    if parsed.username is not None or parsed.password is not None:
        return None
    hostname = parsed.hostname
    if not hostname:
        return None
    try:
        port = parsed.port
    except ValueError:
        return None
    if port is not None and port not in (80, 443):
        return None
    return platform_for_host(hostname)
