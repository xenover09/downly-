"""Pinterest platform service supporting pinterest.com and safe pin.it redirect resolution."""

from __future__ import annotations

import json
import re
from typing import List, Optional, Tuple
from urllib.parse import urlencode, urlsplit

import httpx
from bs4 import BeautifulSoup

from app.core.config import Settings
from app.core.exceptions import InvalidUrlError, MediaUnavailableError
from app.core.security import (
    create_download_token,
    is_allowed_media_cdn_host,
    is_allowed_pinterest_host,
    is_allowed_pinterest_redirect_host,
    sanitize_and_validate_url,
    sanitize_filename,
)
from app.schemas.media import (
    DownloadCapability,
    MediaFormatOption,
    MediaInspectResponse,
    PlatformName,
)
from app.services.http_client import safe_fetch
from app.services.youtube.service import format_duration, parse_iso8601_duration

_PIN_PATH_RE = re.compile(r"^/pin/(?:[^/]+--)?(?P<pin_id>\d{5,30})/?")
PINTEREST_API_HOSTS = frozenset({"api.pinterest.com"})


def extract_pinterest_pin_id(url: str) -> Optional[str]:
    parsed = urlsplit(url)
    match = _PIN_PATH_RE.match(parsed.path)
    if match:
        return match.group("pin_id")
    return None


def _extract_opengraph_media(
    html: str,
) -> Tuple[Optional[str], Optional[str], Optional[str], Optional[int]]:
    """Extract standard public OpenGraph and Schema.org metadata from a public Pin page."""
    soup = BeautifulSoup(html, "html.parser")

    def meta_content(prop: str) -> Optional[str]:
        tag = soup.find("meta", attrs={"property": prop}) or soup.find("meta", attrs={"name": prop})
        if tag and tag.get("content"):
            val = str(tag["content"]).strip()
            return val or None
        return None

    og_title = meta_content("og:title") or meta_content("twitter:title")
    og_image = meta_content("og:image") or meta_content("twitter:image:src")
    og_video = meta_content("og:video:secure_url") or meta_content("og:video")
    duration_seconds: Optional[int] = None

    for script_tag in soup.find_all("script", attrs={"type": "application/ld+json"}):
        raw_json = script_tag.string
        if not raw_json:
            continue
        try:
            ld_data = json.loads(raw_json)
        except ValueError:
            continue
        if isinstance(ld_data, dict) and ld_data.get("@type") == "VideoObject":
            if not og_title and isinstance(ld_data.get("name"), str):
                og_title = ld_data["name"].strip() or og_title
            if not og_image and isinstance(ld_data.get("thumbnailUrl"), str):
                og_image = ld_data["thumbnailUrl"].strip() or og_image
            if not og_video and isinstance(ld_data.get("contentUrl"), str):
                content_url = ld_data["contentUrl"].strip()
                if content_url.lower().endswith(".mp4"):
                    og_video = content_url
            if isinstance(ld_data.get("duration"), str):
                duration_seconds = parse_iso8601_duration(ld_data["duration"])

    return og_title, og_image, og_video, duration_seconds


def _guess_image_ext_and_mime(url: str) -> Tuple[str, str]:
    lower = urlsplit(url).path.lower()
    if lower.endswith(".png"):
        return "png", "image/png"
    if lower.endswith(".webp"):
        return "webp", "image/webp"
    return "jpg", "image/jpeg"


async def inspect_pinterest_media(
    client: httpx.AsyncClient,
    normalized_url: str,
    settings: Settings,
    *,
    verify_dns: bool = True,
) -> MediaInspectResponse:
    """Resolve pin.it redirects securely and retrieve permitted Pinterest metadata/media."""
    parsed = urlsplit(normalized_url)
    host = (parsed.hostname or "").lower().rstrip(".")
    resolved_url = normalized_url

    # Resolve pin.it short URLs safely hop-by-hop within Pinterest's redirect allowlist
    if host == "pin.it":
        resp, resolved_url = await safe_fetch(
            client,
            normalized_url,
            allowed_host_check=is_allowed_pinterest_redirect_host,
            max_redirects=settings.max_redirects,
            verify_dns=verify_dns,
            platform=PlatformName.PINTEREST.value,
        )
        if resp.status_code >= 400:
            raise MediaUnavailableError(
                "Could not resolve this pin.it short link.",
                platform=PlatformName.PINTEREST.value,
                detail="The shortened Pinterest link may have expired or been removed.",
                status_code=404,
            )

    pin_id = extract_pinterest_pin_id(resolved_url)
    if not pin_id:
        raise InvalidUrlError(
            "Could not find a valid Pinterest Pin ID in this URL.",
            detail="Supported links include pinterest.com/pin/<id>/ and pin.it/<code>.",
        )

    canonical_url = f"https://www.pinterest.com/pin/{pin_id}/"
    default_title = f"Pinterest Pin ({pin_id})"
    title = default_title
    creator_name: Optional[str] = None
    creator_url: Optional[str] = None
    thumbnail_url: Optional[str] = None
    direct_image_url: Optional[str] = None
    direct_video_url: Optional[str] = None
    duration_seconds: Optional[int] = None
    metadata_source = "Pinterest Official oEmbed"

    # 1. Official Pinterest API v5 if token is configured
    token = settings.pinterest_access_token.strip()
    if token:
        api_url = f"https://api.pinterest.com/v5/pins/{pin_id}"
        api_resp, _ = await safe_fetch(
            client,
            api_url,
            allowed_host_check=lambda h: h in PINTEREST_API_HOSTS,
            max_redirects=settings.max_redirects,
            verify_dns=verify_dns,
            headers={"Authorization": f"Bearer {token}"},
            platform=PlatformName.PINTEREST.value,
        )
        if api_resp.status_code == 200:
            try:
                api_data = api_resp.json()
                title = (api_data.get("title") or api_data.get("description") or title).strip()
                media = api_data.get("media") or {}
                images = media.get("images") or {}
                for size_key in ("originals", "1200x", "600x", "400x300"):
                    img_url = (images.get(size_key) or {}).get("url")
                    if img_url:
                        direct_image_url = img_url
                        thumbnail_url = img_url
                        break
                metadata_source = "Pinterest Official API v5"
            except ValueError:
                pass

    # 2. Official Pinterest public oEmbed endpoint
    oembed_url = f"https://www.pinterest.com/oembed.json?{urlencode({'url': canonical_url})}"
    oembed_resp, _ = await safe_fetch(
        client,
        oembed_url,
        allowed_host_check=is_allowed_pinterest_host,
        max_redirects=settings.max_redirects,
        verify_dns=verify_dns,
        platform=PlatformName.PINTEREST.value,
    )

    if oembed_resp.status_code == 200:
        try:
            oembed_data = oembed_resp.json()
            oembed_title = (oembed_data.get("title") or "").strip()
            if oembed_title:
                title = oembed_title
            creator_name = oembed_data.get("author_name") or creator_name
            creator_url = oembed_data.get("author_url") or creator_url
            thumb = oembed_data.get("thumbnail_url")
            if thumb:
                thumbnail_url = thumbnail_url or thumb
                direct_image_url = direct_image_url or thumb
        except ValueError:
            pass

    # 3. Public OpenGraph / Schema.org metadata check (unauthenticated public page only)
    if not direct_image_url or title == default_title:
        pin_resp, _ = await safe_fetch(
            client,
            canonical_url,
            allowed_host_check=is_allowed_pinterest_host,
            max_redirects=settings.max_redirects,
            verify_dns=verify_dns,
            platform=PlatformName.PINTEREST.value,
        )
        if pin_resp.status_code == 200 and "text/html" in pin_resp.headers.get("content-type", ""):
            og_title, og_image, og_video, ld_duration = _extract_opengraph_media(pin_resp.text)
            if og_title and title == default_title:
                title = og_title
            if og_image:
                thumbnail_url = thumbnail_url or og_image
                direct_image_url = direct_image_url or og_image
            if og_video and og_video.lower().endswith(".mp4"):
                direct_video_url = og_video
            if ld_duration:
                duration_seconds = ld_duration
            metadata_source = "Pinterest Public Pin Metadata"
        elif pin_resp.status_code in (401, 403, 404) and oembed_resp.status_code >= 400:
            raise MediaUnavailableError(
                "This Pinterest Pin is unavailable, private, or requires sign-in.",
                platform=PlatformName.PINTEREST.value,
                detail="DOWNLY only accesses publicly available Pinterest metadata.",
                status_code=404 if pin_resp.status_code == 404 else 403,
            )

    formats: List[MediaFormatOption] = []
    preview_token: Optional[str] = None

    if direct_video_url:
        try:
            vid_sanitized = sanitize_and_validate_url(direct_video_url)
            if is_allowed_media_cdn_host(vid_sanitized.hostname):
                vid_name = sanitize_filename(f"{title}_{pin_id}", "mp4")
                vid_token = create_download_token(
                    secret=settings.downly_signing_secret,
                    media_url=vid_sanitized.normalized,
                    filename=vid_name,
                    mime_type="video/mp4",
                    platform=PlatformName.PINTEREST.value,
                    ttl_seconds=settings.download_token_ttl_seconds,
                )
                formats.append(
                    MediaFormatOption(
                        id="pin-video-mp4",
                        label="MP4 — Public Pin Video",
                        format="mp4",
                        quality="Public Source",
                        mime_type="video/mp4",
                        downloadable=True,
                        download_token=vid_token,
                        source_note="Direct public MP4 exposed by Pinterest CDN.",
                    )
                )
        except Exception:
            pass

    if direct_image_url:
        try:
            img_sanitized = sanitize_and_validate_url(direct_image_url)
            if is_allowed_media_cdn_host(img_sanitized.hostname):
                ext, mime = _guess_image_ext_and_mime(img_sanitized.normalized)
                img_name = sanitize_filename(f"{title}_{pin_id}", ext)
                img_token = create_download_token(
                    secret=settings.downly_signing_secret,
                    media_url=img_sanitized.normalized,
                    filename=img_name,
                    mime_type=mime,
                    platform=PlatformName.PINTEREST.value,
                    ttl_seconds=settings.download_token_ttl_seconds,
                )
                preview_token = img_token
                formats.append(
                    MediaFormatOption(
                        id=f"pin-image-{ext}",
                        label=f"{ext.upper()} — Pin Image",
                        format=ext,
                        quality="Official Public Asset",
                        mime_type=mime,
                        downloadable=True,
                        download_token=img_token,
                        source_note="Public image asset hosted on Pinterest's CDN.",
                    )
                )
        except Exception:
            pass

    if not formats and oembed_resp.status_code >= 400 and not thumbnail_url:
        raise MediaUnavailableError(
            "Unable to retrieve public metadata for this Pinterest Pin.",
            platform=PlatformName.PINTEREST.value,
            detail="The pin may be private, deleted, or restricted by Pinterest.",
            status_code=404,
        )

    limitation_reason: Optional[str] = None
    if not formats:
        limitation_reason = (
            "No public preview media was exposed for this Pin without authentication."
        )
    elif not direct_video_url:
        limitation_reason = (
            "Public Pin image previews are shown where Pinterest exposes them. Protected or "
            "login-gated video streams are not downloaded or bypassed."
        )

    return MediaInspectResponse(
        platform=PlatformName.PINTEREST,
        platform_display_name="Pinterest",
        original_url=normalized_url,
        canonical_url=canonical_url,
        media_id=pin_id,
        title=title,
        creator_name=creator_name,
        creator_url=creator_url,
        thumbnail_url=thumbnail_url,
        preview_token=preview_token,
        duration_seconds=duration_seconds,
        duration_formatted=format_duration(duration_seconds),
        media_type="video" if (direct_video_url or duration_seconds) else "image",
        formats=formats,
        download_capability=(
            DownloadCapability.AVAILABLE if formats else DownloadCapability.UNAVAILABLE
        ),
        limitation_reason=limitation_reason,
        authorized_alternative_label="Open on Pinterest",
        authorized_alternative_url=canonical_url,
        metadata_source=metadata_source,
    )
