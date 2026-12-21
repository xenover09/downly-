"""Instagram platform service using official Meta Graph oEmbed API or public OpenGraph metadata."""

from __future__ import annotations

import re
from typing import Optional, Tuple
from urllib.parse import urlencode, urlsplit

import httpx
from bs4 import BeautifulSoup

from app.core.config import Settings
from app.core.exceptions import InvalidUrlError, MediaUnavailableError
from app.core.security import (
    create_download_token,
    is_allowed_media_cdn_host,
    sanitize_and_validate_url,
    sanitize_filename,
)
from app.schemas.media import (
    DownloadCapability,
    MediaInspectResponse,
    PlatformName,
)
from app.services.http_client import safe_fetch

_SHORTCODE_RE = re.compile(r"^[A-Za-z0-9_-]{5,32}$")
META_GRAPH_ALLOWED_HOSTS = frozenset({"graph.facebook.com"})
INSTAGRAM_PUBLIC_ALLOWED_HOSTS = frozenset({"www.instagram.com", "instagram.com"})


def _build_preview_token(
    thumbnail_url: Optional[str],
    title: str,
    shortcode: str,
    settings: Settings,
) -> Optional[str]:
    if not thumbnail_url:
        return None
    try:
        sanitized = sanitize_and_validate_url(thumbnail_url)
        if not is_allowed_media_cdn_host(sanitized.hostname):
            return None
        return create_download_token(
            secret=settings.downly_signing_secret,
            media_url=sanitized.normalized,
            filename=sanitize_filename(f"{title}_{shortcode}_preview", "jpg"),
            mime_type="image/jpeg",
            platform=PlatformName.INSTAGRAM.value,
            ttl_seconds=settings.download_token_ttl_seconds,
        )
    except Exception:
        return None


def _extract_public_instagram_og(html: str) -> Tuple[Optional[str], Optional[str], Optional[str], Optional[str]]:
    """Extract public OpenGraph preview metadata from an unauthenticated Instagram page."""
    soup = BeautifulSoup(html, "html.parser")

    def meta_val(prop: str) -> Optional[str]:
        tag = soup.find("meta", attrs={"property": prop}) or soup.find("meta", attrs={"name": prop})
        if tag and tag.get("content"):
            val = str(tag["content"]).strip()
            return val or None
        return None

    og_title = meta_val("og:title")
    twitter_title = meta_val("twitter:title")
    og_image = meta_val("og:image") or meta_val("twitter:image")
    og_url = meta_val("og:url")

    creator_handle: Optional[str] = None
    if twitter_title:
        m = re.search(r"\(@([A-Za-z0-9._]+)\)", twitter_title)
        if m:
            creator_handle = f"@{m.group(1)}"
    if not creator_handle and og_url:
        parts = [p for p in urlsplit(og_url).path.split("/") if p]
        if parts and parts[0] not in ("p", "reel", "reels", "tv"):
            creator_handle = f"@{parts[0]}"

    clean_title = og_title or twitter_title
    if clean_title:
        clean_title = clean_title.replace("\n", " ").strip()
        if len(clean_title) > 140:
            clean_title = clean_title[:137].rstrip() + "..."

    creator_url = f"https://www.instagram.com/{creator_handle.lstrip('@')}/" if creator_handle else None
    return clean_title, og_image, creator_handle, creator_url


def parse_instagram_target(url: str) -> Tuple[str, str]:
    """Extract (media_kind, shortcode) from supported public Instagram URLs."""
    parsed = urlsplit(url)
    parts = [part for part in parsed.path.split("/") if part]

    if parts and parts[0].lower() == "stories":
        raise MediaUnavailableError(
            "Instagram Stories require authentication and are not supported.",
            platform=PlatformName.INSTAGRAM.value,
            detail="DOWNLY never bypasses login walls or accesses private/expiring account content.",
            status_code=403,
        )

    # Support /p/<id>, /reel/<id>, /reels/<id>, /tv/<id>
    # Also handle /<username>/p/<id> or /<username>/reel/<id>
    kind = None
    shortcode = None
    for idx, part in enumerate(parts):
        lower = part.lower()
        if lower in ("p", "reel", "reels", "tv") and idx + 1 < len(parts):
            kind = "reel" if lower == "reels" else lower
            shortcode = parts[idx + 1]
            break

    if not kind or not shortcode or not _SHORTCODE_RE.match(shortcode):
        raise InvalidUrlError(
            "Unsupported Instagram URL format.",
            detail="Please provide a public Instagram Post (/p/...), Reel (/reel/...), or Video (/tv/...) URL.",
        )

    return kind, shortcode


async def inspect_instagram_media(
    client: httpx.AsyncClient,
    normalized_url: str,
    settings: Settings,
    *,
    verify_dns: bool = True,
) -> MediaInspectResponse:
    """Inspect a public Instagram post/reel using official Meta Graph oEmbed when configured."""
    kind, shortcode = parse_instagram_target(normalized_url)
    canonical_url = f"https://www.instagram.com/{kind}/{shortcode}/"
    kind_label = "Reel" if kind == "reel" else ("IGTV Video" if kind == "tv" else "Post")

    token = settings.instagram_access_token.strip()
    if not token:
        title = f"Instagram {kind_label} ({shortcode})"
        creator_name: Optional[str] = None
        creator_url: Optional[str] = None
        thumbnail_url: Optional[str] = None
        metadata_source = "URL Validation (Public Preview)"

        try:
            pub_resp, _ = await safe_fetch(
                client,
                canonical_url,
                allowed_host_check=lambda h: h in INSTAGRAM_PUBLIC_ALLOWED_HOSTS,
                max_redirects=settings.max_redirects,
                verify_dns=verify_dns,
                platform=PlatformName.INSTAGRAM.value,
            )
            if pub_resp.status_code == 200 and "text/html" in pub_resp.headers.get("content-type", ""):
                og_title, og_image, og_creator, og_creator_url = _extract_public_instagram_og(
                    pub_resp.text
                )
                if og_title:
                    title = og_title
                if og_image:
                    thumbnail_url = og_image
                if og_creator:
                    creator_name = og_creator
                if og_creator_url:
                    creator_url = og_creator_url
                if og_title or og_image:
                    metadata_source = "Instagram Public OpenGraph Preview"
        except Exception:
            pass

        preview_token = _build_preview_token(thumbnail_url, title, shortcode, settings)

        return MediaInspectResponse(
            platform=PlatformName.INSTAGRAM,
            platform_display_name="Instagram",
            original_url=normalized_url,
            canonical_url=canonical_url,
            media_id=shortcode,
            title=title,
            creator_name=creator_name,
            creator_url=creator_url,
            thumbnail_url=thumbnail_url,
            preview_token=preview_token,
            embed_url=f"https://www.instagram.com/{kind}/{shortcode}/embed/",
            media_type="video" if kind in ("reel", "tv") else "post",
            formats=[],
            download_capability=DownloadCapability.UNAVAILABLE,
            limitation_reason=(
                "DOWNLY previews only public metadata exposed by Instagram's public page. "
                "Instagram's official Meta Graph oEmbed API requires an authorized App Access Token "
                "(INSTAGRAM_ACCESS_TOKEN) for full API metadata. Login walls are never bypassed; "
                "open the Reel directly on Instagram."
            ),
            authorized_alternative_label="Open on Instagram",
            authorized_alternative_url=canonical_url,
            metadata_source=metadata_source,
        )

    oembed_query = urlencode({"url": canonical_url, "access_token": token})
    oembed_url = f"https://graph.facebook.com/v21.0/instagram_oembed?{oembed_query}"
    resp, _ = await safe_fetch(
        client,
        oembed_url,
        allowed_host_check=lambda h: h in META_GRAPH_ALLOWED_HOSTS,
        max_redirects=settings.max_redirects,
        verify_dns=verify_dns,
        platform=PlatformName.INSTAGRAM.value,
    )

    if resp.status_code in (400, 401, 403, 404):
        raise MediaUnavailableError(
            "Instagram media metadata could not be retrieved via the Meta Graph API.",
            platform=PlatformName.INSTAGRAM.value,
            detail="The post may be private, deleted, age-restricted, or the Meta oEmbed token lacks permissions.",
            status_code=403 if resp.status_code in (401, 403) else 404,
        )

    if resp.status_code >= 400:
        raise MediaUnavailableError(
            f"Meta Graph API returned status {resp.status_code}.",
            platform=PlatformName.INSTAGRAM.value,
            status_code=502,
        )

    try:
        data = resp.json()
    except ValueError as exc:
        raise MediaUnavailableError(
            "Instagram oEmbed returned an unexpected response format.",
            platform=PlatformName.INSTAGRAM.value,
            status_code=502,
        ) from exc

    title = (data.get("title") or f"Instagram {kind_label} ({shortcode})").strip()
    creator_name = data.get("author_name")
    thumbnail_url = data.get("thumbnail_url")
    preview_token = _build_preview_token(thumbnail_url, title, shortcode, settings)

    return MediaInspectResponse(
        platform=PlatformName.INSTAGRAM,
        platform_display_name="Instagram",
        original_url=normalized_url,
        canonical_url=canonical_url,
        media_id=shortcode,
        title=title,
        creator_name=f"@{creator_name}" if creator_name and not creator_name.startswith("@") else creator_name,
        creator_url=(f"https://www.instagram.com/{creator_name.lstrip('@')}/" if creator_name else None),
        thumbnail_url=thumbnail_url,
        preview_token=preview_token,
        embed_url=f"https://www.instagram.com/{kind}/{shortcode}/embed/",
        media_type="video" if kind in ("reel", "tv") else "post",
        formats=[],
        download_capability=DownloadCapability.UNAVAILABLE,
        limitation_reason=(
            "Instagram's official Graph API provides authorized preview metadata only on this "
            "basic endpoint. Available public formats can be downloaded through the optional "
            "extraction engine when enabled on this server."
        ),
        authorized_alternative_label="Open on Instagram",
        authorized_alternative_url=canonical_url,
        metadata_source="Meta Graph Instagram oEmbed API",
    )
