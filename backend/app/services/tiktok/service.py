"""TikTok public metadata inspection via the official oEmbed endpoint."""

from __future__ import annotations

import re
from typing import List, Optional
from urllib.parse import urlencode, urlsplit

import httpx

from app.core.config import Settings
from app.core.exceptions import InvalidUrlError, MediaUnavailableError
from app.core.security import (
    TIKTOK_HOSTS,
    create_download_token,
    is_allowed_media_cdn_host,
    sanitize_and_validate_url,
    sanitize_filename,
    verify_allowed_host,
)
from app.schemas.media import (
    DownloadCapability,
    MediaFormatOption,
    MediaInspectResponse,
    PlatformName,
)
from app.services.http_client import safe_fetch
from app.services.youtube.service import format_duration

_TIKTOK_SHORT_HOSTS = frozenset({"vm.tiktok.com", "vt.tiktok.com"})
_TIKTOK_OEMBED_HOSTS = frozenset({"www.tiktok.com"})
_HANDLE_RE = re.compile(r"/@([A-Za-z0-9._]{1,64})/")
_MEDIA_PATH_RE = re.compile(r"/(video|photo)/(\d{6,25})")
_LEGACY_MEDIA_PATH_RE = re.compile(r"/v/(\d{6,25})")
_THUMBNAIL_TYPES = (
    ("jpeg", "image/jpeg"),
    ("jpg", "image/jpeg"),
    ("png", "image/png"),
    ("webp", "image/webp"),
    ("gif", "image/gif"),
)


def _parse_tiktok_target(url: str) -> tuple[str, Optional[str], str, Optional[str]]:
    """Return canonical URL, media ID, media kind, and creator handle when present."""
    parsed = urlsplit(url)
    path = parsed.path
    handle_match = _HANDLE_RE.search(path)
    handle = handle_match.group(1) if handle_match else None
    media_match = _MEDIA_PATH_RE.search(path)
    if media_match:
        kind, media_id = media_match.group(1), media_match.group(2)
    else:
        legacy_match = _LEGACY_MEDIA_PATH_RE.search(path)
        media_id = legacy_match.group(1) if legacy_match else None
        kind = "video"
    if handle and media_id:
        canonical_url = f"https://www.tiktok.com/@{handle}/{kind}/{media_id}"
        return canonical_url, media_id, kind, handle
    return f"{parsed.scheme}://{parsed.netloc}{path}", media_id, kind, handle


def _thumbnail_type(url: str) -> tuple[str, str]:
    path = urlsplit(url).path.lower()
    for ext, mime in _THUMBNAIL_TYPES:
        if path.endswith(f".{ext}"):
            return ext, mime
    return "jpg", "image/jpeg"


async def inspect_tiktok_media(
    client: httpx.AsyncClient,
    normalized_url: str,
    settings: Settings,
    *,
    verify_dns: bool = True,
) -> MediaInspectResponse:
    """Resolve short links safely and inspect public TikTok posts via official oEmbed."""
    parsed = urlsplit(normalized_url)
    host = (parsed.hostname or "").lower()
    resolved_url = normalized_url

    # Resolve vm.tiktok.com / vt.tiktok.com / tiktok.com/t/... share links within TikTok hosts only.
    if host in _TIKTOK_SHORT_HOSTS or parsed.path.startswith("/t/"):
        short_resp, resolved_url = await safe_fetch(
            client,
            normalized_url,
            allowed_host_check=lambda h: verify_allowed_host(h, TIKTOK_HOSTS),
            max_redirects=settings.max_redirects,
            verify_dns=verify_dns,
            platform=PlatformName.TIKTOK.value,
        )
        if short_resp.status_code in (401, 403, 404):
            raise MediaUnavailableError(
                "This TikTok short link could not be resolved.",
                platform=PlatformName.TIKTOK.value,
                detail="The share link may have expired or the post may have been removed.",
                status_code=404,
            )
        if short_resp.status_code >= 400:
            raise MediaUnavailableError(
                f"TikTok returned status {short_resp.status_code} while resolving this short link.",
                platform=PlatformName.TIKTOK.value,
                status_code=502,
            )

    canonical_url, media_id, kind, handle = _parse_tiktok_target(resolved_url)
    if not media_id:
        raise InvalidUrlError(
            "Could not locate a valid TikTok video or photo ID in this URL.",
            detail=(
                "Supported links include tiktok.com/@creator/video/<id>, "
                "tiktok.com/@creator/photo/<id>, vm.tiktok.com/..., and vt.tiktok.com/...."
            ),
        )

    oembed_url = f"https://www.tiktok.com/oembed?{urlencode({'url': canonical_url})}"
    oembed_resp, _ = await safe_fetch(
        client,
        oembed_url,
        allowed_host_check=lambda h: h in _TIKTOK_OEMBED_HOSTS,
        max_redirects=settings.max_redirects,
        verify_dns=verify_dns,
        platform=PlatformName.TIKTOK.value,
    )

    if oembed_resp.status_code in (401, 403):
        raise MediaUnavailableError(
            "This TikTok post is unavailable, private, or region-restricted.",
            platform=PlatformName.TIKTOK.value,
            detail="TikTok declined the public oEmbed metadata request for this post.",
            status_code=403,
        )
    if oembed_resp.status_code in (400, 404):
        raise MediaUnavailableError(
            "This TikTok post is unavailable or has been removed.",
            platform=PlatformName.TIKTOK.value,
            detail="Only public TikTok posts exposed by TikTok's official oEmbed endpoint can be inspected.",
            status_code=404,
        )
    if oembed_resp.status_code >= 400:
        raise MediaUnavailableError(
            f"TikTok returned status {oembed_resp.status_code} for this post.",
            platform=PlatformName.TIKTOK.value,
            status_code=502,
        )

    try:
        oembed_data = oembed_resp.json()
    except ValueError as exc:
        raise MediaUnavailableError(
            "TikTok returned an unexpected metadata response.",
            platform=PlatformName.TIKTOK.value,
            status_code=502,
        ) from exc

    fallback_title = f"TikTok {'Photo' if kind == 'photo' else 'Video'} ({media_id})"
    title = str(oembed_data.get("title") or fallback_title).strip()[:240] or fallback_title
    creator_name = oembed_data.get("author_name") or (f"@{handle}" if handle else None)
    creator_url = oembed_data.get("author_url") or (
        f"https://www.tiktok.com/@{handle}" if handle else None
    )
    thumbnail_url = oembed_data.get("thumbnail_url") or None

    formats: List[MediaFormatOption] = []
    preview_token: Optional[str] = None
    if thumbnail_url:
        try:
            thumb_sanitized = sanitize_and_validate_url(str(thumbnail_url))
            if is_allowed_media_cdn_host(thumb_sanitized.hostname):
                ext, mime = _thumbnail_type(thumb_sanitized.normalized)
                filename = sanitize_filename(f"{title}_{media_id}_thumbnail", ext)
                token = create_download_token(
                    secret=settings.downly_signing_secret,
                    media_url=thumb_sanitized.normalized,
                    filename=filename,
                    mime_type=mime,
                    platform=PlatformName.TIKTOK.value,
                    ttl_seconds=settings.download_token_ttl_seconds,
                )
                preview_token = token
                formats.append(
                    MediaFormatOption(
                        id=f"tiktok-thumb-{ext}",
                        label=f"{ext.upper()} — Public Post Cover",
                        format=ext,
                        quality="Official Preview",
                        mime_type=mime,
                        downloadable=True,
                        download_token=token,
                        source_note="Public cover image exposed by TikTok's official oEmbed response.",
                    )
                )
        except Exception:
            pass

    if formats:
        limitation_reason = (
            "Public TikTok metadata and cover image are taken from TikTok's official oEmbed "
            "response. Full video or photo downloads are offered through the extraction engine "
            "when enabled on this server. Private, login-gated, or region-restricted posts are unavailable."
        )
    else:
        limitation_reason = (
            "TikTok did not expose a public cover image for this post. Available public formats "
            "can be downloaded through the extraction engine when enabled on this server."
        )

    return MediaInspectResponse(
        platform=PlatformName.TIKTOK,
        platform_display_name="TikTok",
        original_url=normalized_url,
        canonical_url=canonical_url,
        media_id=media_id,
        title=title,
        creator_name=str(creator_name) if creator_name else None,
        creator_url=str(creator_url) if creator_url else None,
        thumbnail_url=str(thumbnail_url) if thumbnail_url else None,
        preview_token=preview_token,
        duration_seconds=None,
        duration_formatted=format_duration(None),
        media_type="image" if kind == "photo" else "video",
        formats=formats,
        download_capability=DownloadCapability.PARTIAL if formats else DownloadCapability.UNAVAILABLE,
        limitation_reason=limitation_reason,
        authorized_alternative_label="Open on TikTok",
        authorized_alternative_url=canonical_url,
        metadata_source="TikTok Official oEmbed API",
    )
