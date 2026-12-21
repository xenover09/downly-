"""Facebook public metadata inspection. This service never bypasses login or privacy controls."""

from __future__ import annotations

import re
from typing import Optional
from urllib.parse import urlencode, urlsplit

import httpx
from bs4 import BeautifulSoup

from app.core.config import Settings
from app.core.exceptions import InvalidUrlError, MediaUnavailableError
from app.core.security import FACEBOOK_HOSTS
from app.schemas.media import DownloadCapability, MediaInspectResponse, PlatformName
from app.services.http_client import safe_fetch

_GRAPH_HOSTS = frozenset({"graph.facebook.com"})
_ID_RE = re.compile(r"^[A-Za-z0-9._-]{5,80}$")


def _canonicalize(url: str) -> tuple[str, str]:
    parsed = urlsplit(url)
    parts = [part for part in parsed.path.split("/") if part]
    query = dict(pair.split("=", 1) for pair in parsed.query.split("&") if "=" in pair)
    if parsed.path.rstrip("/") == "/watch" and query.get("v"):
        media_id = query["v"]
        kind = "video"
    elif len(parts) >= 2 and parts[0].lower() in {"videos", "reel", "reels"}:
        media_id = parts[1]
        kind = "reel" if parts[0].lower() in {"reel", "reels"} else "video"
    elif len(parts) >= 2 and parts[0].lower() == "watch" and parts[1].lower() == "?v":
        media_id = query.get("v", "")
        kind = "video"
    else:
        # Public posts can be embedded even when they do not expose a stable numeric ID.
        media_id = parts[-1] if parts else ""
        kind = "post"
    if not media_id or not _ID_RE.match(media_id):
        raise InvalidUrlError(
            "Unsupported Facebook URL format.",
            detail="Use a public Facebook video, Reel, or post URL. Short fb.watch links are resolved automatically.",
        )
    host = "www.facebook.com"
    clean_path = parsed.path.rstrip("/") or "/"
    canonical = f"https://{host}{clean_path}"
    if query.get("v"):
        canonical += f"?v={query['v']}"
    return canonical, kind


def _og_metadata(html: str) -> tuple[Optional[str], Optional[str], Optional[str]]:
    soup = BeautifulSoup(html, "html.parser")
    def meta(*names: str) -> Optional[str]:
        for name in names:
            tag = soup.find("meta", attrs={"property": name}) or soup.find("meta", attrs={"name": name})
            if tag and tag.get("content"):
                value = str(tag["content"]).strip()
                if value:
                    return value
        return None
    return (meta("og:title", "twitter:title"), meta("og:image", "twitter:image"), meta("og:description"))


async def inspect_facebook_media(
    client: httpx.AsyncClient, normalized_url: str, settings: Settings, *, verify_dns: bool = True
) -> MediaInspectResponse:
    """Return public Facebook metadata and an official embed; no private media extraction."""
    resolved_url = normalized_url
    host = (urlsplit(normalized_url).hostname or "").lower()
    if host == "fb.watch" or "/share/" in urlsplit(normalized_url).path:
        _, resolved_url = await safe_fetch(
            client, normalized_url, allowed_host_check=lambda h: h in FACEBOOK_HOSTS,
            max_redirects=settings.max_redirects, verify_dns=verify_dns, platform=PlatformName.FACEBOOK.value,
        )
    canonical_url, kind = _canonicalize(resolved_url)
    title = "Facebook Reel" if kind == "reel" else ("Facebook Video" if kind == "video" else "Facebook Post")
    thumbnail_url: Optional[str] = None
    metadata_source = "Facebook Public Page Metadata"

    # Meta oEmbed is optional and requires an app access token.
    access_token = settings.facebook_access_token.strip()
    if access_token:
        endpoint = "https://graph.facebook.com/v21.0/" + ("oembed_video" if kind in {"video", "reel"} else "oembed_post")
        query = urlencode({"url": canonical_url, "access_token": access_token})
        response, _ = await safe_fetch(
            client, f"{endpoint}?{query}", allowed_host_check=lambda h: h in _GRAPH_HOSTS,
            max_redirects=settings.max_redirects, verify_dns=verify_dns, platform=PlatformName.FACEBOOK.value,
        )
        if response.status_code == 200:
            try:
                data = response.json()
                title = (data.get("title") or title).strip()
                thumbnail_url = data.get("thumbnail_url") or None
                metadata_source = "Meta Graph oEmbed API"
            except ValueError:
                pass

    # Public page metadata fallback. Redirects remain restricted to Facebook-owned hosts.
    if not thumbnail_url or title.startswith("Facebook "):
        page, _ = await safe_fetch(
            client, canonical_url, allowed_host_check=lambda h: h in FACEBOOK_HOSTS,
            max_redirects=settings.max_redirects, verify_dns=verify_dns, platform=PlatformName.FACEBOOK.value,
        )
        if page.status_code in (401, 403, 404):
            raise MediaUnavailableError(
                "This Facebook media is unavailable or requires sign-in.",
                platform=PlatformName.FACEBOOK.value,
                detail="DOWNLY only inspects public Facebook pages and does not access private or login-gated media.",
                status_code=404 if page.status_code == 404 else 403,
            )
        if page.status_code == 200 and "text/html" in page.headers.get("content-type", ""):
            og_title, og_image, _description = _og_metadata(page.text)
            if og_title:
                title = og_title[:180]
            if og_image:
                thumbnail_url = og_image
            if og_title or og_image:
                metadata_source = "Facebook Public OpenGraph Metadata"

    embed_kind = "video" if kind in {"video", "reel"} else "post"
    embed_url = f"https://www.facebook.com/plugins/{embed_kind}.php?{urlencode({'href': canonical_url, 'show_text': 'false', 'width': '500'})}"
    return MediaInspectResponse(
        platform=PlatformName.FACEBOOK, platform_display_name="Facebook",
        original_url=normalized_url, canonical_url=canonical_url, media_id=None,
        title=title, creator_name=None, creator_url=None, thumbnail_url=thumbnail_url,
        embed_url=embed_url, media_type=embed_kind, formats=[],
        download_capability=DownloadCapability.UNAVAILABLE,
        limitation_reason=(
            "Facebook's basic preview exposes public metadata and embed previews through its "
            "official endpoints, not direct media files. Available public formats can be "
            "downloaded through the optional extraction engine when enabled on this server. "
            "DOWNLY never accesses private or login-gated content."
        ),
        authorized_alternative_label="Open on Facebook", authorized_alternative_url=canonical_url,
        metadata_source=metadata_source,
    )
