"""YouTube platform service using official oEmbed and optional Data API v3."""

from __future__ import annotations

import re
from typing import List, Optional
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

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
    MediaFormatOption,
    MediaInspectResponse,
    PlatformName,
)
from app.services.http_client import safe_fetch

_YOUTUBE_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_ISO_DURATION_RE = re.compile(
    r"^P(?:(?P<days>\d+)D)?(?:T(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+)S)?)?$"
)

YOUTUBE_API_ALLOWED_HOSTS = frozenset({"www.youtube.com", "youtube.com", "www.googleapis.com"})


def extract_youtube_video_id(url: str) -> str:
    """Extract and validate an 11-character YouTube video ID from supported URL patterns."""
    parsed = urlsplit(url)
    host = (parsed.hostname or "").lower().rstrip(".")
    path_parts = [part for part in parsed.path.split("/") if part]

    video_id: Optional[str] = None
    if host == "youtu.be":
        if path_parts:
            video_id = path_parts[0]
    elif host in ("youtube.com", "www.youtube.com", "m.youtube.com"):
        if parsed.path == "/watch":
            qs = parse_qs(parsed.query)
            video_id = qs.get("v", [None])[0]
        elif len(path_parts) >= 2 and path_parts[0] in ("shorts", "live", "embed", "v"):
            video_id = path_parts[1]

    if not video_id or not _YOUTUBE_VIDEO_ID_RE.match(video_id):
        raise InvalidUrlError(
            "Could not locate a valid YouTube video ID in this URL.",
            detail="Supported formats include youtube.com/watch?v=..., youtu.be/..., and youtube.com/shorts/....",
        )
    return video_id


def parse_iso8601_duration(raw_duration: str) -> Optional[int]:
    """Convert ISO 8601 duration (e.g. PT4M13S) into total seconds."""
    match = _ISO_DURATION_RE.match(raw_duration or "")
    if not match:
        return None
    days = int(match.group("days") or 0)
    hours = int(match.group("hours") or 0)
    minutes = int(match.group("minutes") or 0)
    seconds = int(match.group("seconds") or 0)
    total = days * 86400 + hours * 3600 + minutes * 60 + seconds
    return total if total > 0 else None


def format_duration(total_seconds: Optional[int]) -> Optional[str]:
    if total_seconds is None or total_seconds <= 0:
        return None
    hours, rem = divmod(total_seconds, 3600)
    minutes, seconds = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes}:{seconds:02d}"


async def inspect_youtube_media(
    client: httpx.AsyncClient,
    normalized_url: str,
    settings: Settings,
    *,
    verify_dns: bool = True,
) -> MediaInspectResponse:
    """Fetch permitted YouTube metadata via official oEmbed and optional Data API v3."""
    video_id = extract_youtube_video_id(normalized_url)
    canonical_url = f"https://www.youtube.com/watch?v={video_id}"

    oembed_url = f"https://www.youtube.com/oembed?{urlencode({'url': canonical_url, 'format': 'json'})}"
    oembed_resp, _ = await safe_fetch(
        client,
        oembed_url,
        allowed_host_check=lambda h: h in YOUTUBE_API_ALLOWED_HOSTS,
        max_redirects=settings.max_redirects,
        verify_dns=verify_dns,
        platform=PlatformName.YOUTUBE.value,
    )

    if oembed_resp.status_code in (401, 403, 404):
        raise MediaUnavailableError(
            "This YouTube video is unavailable, private, or embedding is disabled.",
            platform=PlatformName.YOUTUBE.value,
            detail="Only public YouTube videos with permitted metadata can be inspected.",
            status_code=404 if oembed_resp.status_code == 404 else 403,
        )

    if oembed_resp.status_code >= 400:
        raise MediaUnavailableError(
            f"YouTube returned status {oembed_resp.status_code} for this video.",
            platform=PlatformName.YOUTUBE.value,
            status_code=502,
        )

    try:
        oembed_data = oembed_resp.json()
    except ValueError as exc:
        raise MediaUnavailableError(
            "YouTube returned an unexpected metadata response.",
            platform=PlatformName.YOUTUBE.value,
            status_code=502,
        ) from exc

    title = (oembed_data.get("title") or f"YouTube Video ({video_id})").strip()
    creator_name = oembed_data.get("author_name")
    creator_url = oembed_data.get("author_url")
    thumbnail_url = oembed_data.get("thumbnail_url")
    duration_seconds: Optional[int] = None
    metadata_source = "YouTube Official oEmbed API"

    # Optional enrichment via YouTube Data API v3 if configured
    if settings.youtube_api_key.strip():
        api_params = urlencode(
            {
                "part": "snippet,contentDetails",
                "id": video_id,
                "key": settings.youtube_api_key.strip(),
            }
        )
        api_url = f"https://www.googleapis.com/youtube/v3/videos?{api_params}"
        api_resp, _ = await safe_fetch(
            client,
            api_url,
            allowed_host_check=lambda h: h in YOUTUBE_API_ALLOWED_HOSTS,
            max_redirects=settings.max_redirects,
            verify_dns=verify_dns,
            platform=PlatformName.YOUTUBE.value,
        )
        if api_resp.status_code == 200:
            try:
                api_json = api_resp.json()
                items = api_json.get("items") or []
                if items:
                    item = items[0]
                    snippet = item.get("snippet") or {}
                    details = item.get("contentDetails") or {}
                    title = (snippet.get("title") or title).strip()
                    creator_name = snippet.get("channelTitle") or creator_name
                    thumbs = snippet.get("thumbnails") or {}
                    for key in ("maxres", "standard", "high", "medium"):
                        if thumbs.get(key, {}).get("url"):
                            thumbnail_url = thumbs[key]["url"]
                            break
                    duration_seconds = parse_iso8601_duration(details.get("duration", ""))
                    metadata_source = "YouTube Data API v3 & Official oEmbed"
            except ValueError:
                pass

    formats: List[MediaFormatOption] = []
    preview_token: Optional[str] = None
    if thumbnail_url:
        try:
            thumb_sanitized = sanitize_and_validate_url(thumbnail_url)
            if is_allowed_media_cdn_host(thumb_sanitized.hostname):
                filename = sanitize_filename(f"{title}_{video_id}_thumbnail", "jpg")
                token = create_download_token(
                    secret=settings.downly_signing_secret,
                    media_url=thumb_sanitized.normalized,
                    filename=filename,
                    mime_type="image/jpeg",
                    platform=PlatformName.YOUTUBE.value,
                    ttl_seconds=settings.download_token_ttl_seconds,
                )
                preview_token = token
                formats.append(
                    MediaFormatOption(
                        id="yt-thumb-jpg",
                        label="JPG — Official Video Thumbnail",
                        format="jpg",
                        quality="Official Preview",
                        mime_type="image/jpeg",
                        downloadable=True,
                        download_token=token,
                        source_note="Permitted public thumbnail image from YouTube's CDN.",
                    )
                )
        except Exception:
            pass

    limitation_reason = (
        "This basic preview shows public video metadata and thumbnail from YouTube's official "
        "oEmbed response. Full video and audio formats are offered through the optional "
        "extraction engine when enabled on this server. YouTube's Terms of Service apply."
    )

    return MediaInspectResponse(
        platform=PlatformName.YOUTUBE,
        platform_display_name="YouTube",
        original_url=normalized_url,
        canonical_url=canonical_url,
        media_id=video_id,
        title=title,
        creator_name=creator_name,
        creator_url=creator_url,
        thumbnail_url=thumbnail_url,
        preview_token=preview_token,
        embed_url=f"https://www.youtube.com/embed/{video_id}",
        duration_seconds=duration_seconds,
        duration_formatted=format_duration(duration_seconds),
        media_type="video",
        formats=formats,
        download_capability=(
            DownloadCapability.PARTIAL if formats else DownloadCapability.UNAVAILABLE
        ),
        limitation_reason=limitation_reason,
        authorized_alternative_label="Watch on YouTube",
        authorized_alternative_url=canonical_url,
        metadata_source=metadata_source,
    )
