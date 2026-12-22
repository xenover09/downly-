"""REST API endpoints for DOWNLY."""

from __future__ import annotations

import logging
import os
import tempfile
from typing import AsyncIterator, Optional

import httpx
from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import StreamingResponse
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from app.core.config import Settings, get_settings
from app.core.exceptions import DownlyError, MediaUnavailableError, SsrfBlockedError, UpstreamApiError
from app.core.logging import sanitize_url_for_log
from app.core.security import (
    ALLOWED_DOWNLOAD_MIME_PREFIXES,
    create_download_token,
    is_allowed_media_cdn_host,
    sanitize_and_validate_url,
    sanitize_filename,
    verify_download_token,
    verify_public_dns_resolution,
)
from app.schemas.media import (
    DownloadJobCreateRequest,
    DownloadJobStatus,
    MediaInspectRequest,
    MediaInspectResponse,
    PlatformCapabilityInfo,
    PlatformName,
    PlatformsStatusResponse,
    SaveLibraryJobRequest,
    SetLibraryFolderRequest,
)
from app.services.desktop_library import (
    choose_downloads_directory,
    delete_library_entry,
    ensure_library_access,
    list_library,
    open_library_entry,
    open_library_folder,
    reveal_library_entry,
    save_downloaded_file,
    set_downloads_directory,
)
from app.services.detector import detect_platform
from app.services.download_jobs import JobManager
from app.services.facebook.service import inspect_facebook_media
from app.services.instagram.service import inspect_instagram_media
from app.services.pinterest.service import inspect_pinterest_media
from app.services.tiktok.service import inspect_tiktok_media
from app.services.youtube.service import inspect_youtube_media
from app.services.ytdlp_engine import (
    download_with_ytdlp,
    get_engine_diagnostics,
    inspect_with_ytdlp,
)

logger = logging.getLogger("downly.api")
router = APIRouter(prefix="/api/v1", tags=["media"])


def get_http_client(request: Request) -> httpx.AsyncClient:
    return request.app.state.http_client


def get_verify_dns(request: Request) -> bool:
    return getattr(request.app.state, "verify_dns", True)


def get_job_manager(request: Request) -> JobManager:
    return request.app.state.job_manager


@router.get("/health")
async def health_check(settings: Settings = Depends(get_settings)) -> dict:
    """Liveness and readiness check endpoint with engine diagnostics."""
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.app_version,
        "engine": get_engine_diagnostics(settings),
    }


@router.get("/platforms", response_model=PlatformsStatusResponse)
async def get_platforms_status(
    settings: Settings = Depends(get_settings),
) -> PlatformsStatusResponse:
    """Report supported platforms, domains, and current preview + download capabilities."""
    return PlatformsStatusResponse(
        platforms=[
            PlatformCapabilityInfo(
                platform=PlatformName.YOUTUBE,
                display_name="YouTube",
                supported_domains=["youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"],
                official_api_configured=bool(settings.youtube_api_key.strip()),
                capability_summary="Previews public video metadata and offers available video/audio download formats through the extraction engine when enabled.",
                limitations="Private, age-restricted, removed, or embedding-disabled videos are unavailable. Merging high-quality streams and MP3 conversion need FFmpeg on the backend host.",
            ),
            PlatformCapabilityInfo(
                platform=PlatformName.INSTAGRAM,
                display_name="Instagram",
                supported_domains=["instagram.com", "www.instagram.com"],
                official_api_configured=bool(settings.instagram_access_token.strip()),
                capability_summary="Previews public Post/Reel details and offers downloadable public formats through the extraction engine when enabled.",
                limitations="Some public links require login or are rate-limited; private, login-gated, or DRM-protected content is unsupported.",
            ),
            PlatformCapabilityInfo(
                platform=PlatformName.PINTEREST,
                display_name="Pinterest",
                supported_domains=["pinterest.com", "www.pinterest.com", "pin.it"],
                official_api_configured=bool(settings.pinterest_access_token.strip()),
                capability_summary="Resolves pin.it links safely and previews or downloads public Pin images and video covers when the platform exposes them.",
                limitations="Private boards, login-gated Pins, and protected video streams cannot be accessed.",
            ),
            PlatformCapabilityInfo(
                platform=PlatformName.FACEBOOK,
                display_name="Facebook",
                supported_domains=["facebook.com", "www.facebook.com", "m.facebook.com", "web.facebook.com", "fb.watch"],
                official_api_configured=bool(settings.facebook_access_token.strip()),
                capability_summary="Previews public Facebook video/Reel metadata and offers downloadable formats through the extraction engine when publicly accessible.",
                limitations="Some links are login-gated, region-restricted, or unavailable; private content is never bypassed.",
            ),
            PlatformCapabilityInfo(
                platform=PlatformName.TIKTOK,
                display_name="TikTok",
                supported_domains=["tiktok.com", "www.tiktok.com", "m.tiktok.com", "vm.tiktok.com", "vt.tiktok.com"],
                official_api_configured=False,
                capability_summary="Resolves share links safely and previews public TikTok video and photo posts via TikTok's official oEmbed metadata, with downloadable formats through the extraction engine when enabled.",
                limitations="Private, login-gated, removed, or region-restricted posts are unavailable. Watermark-free downloads depend on what TikTok exposes publicly and the extraction engine's health.",
            ),
        ]
    )


_THUMBNAIL_MIME_TYPES = {
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
    "gif": "image/gif",
    "avif": "image/avif",
}


def _attach_thumbnail_download_token(
    response: MediaInspectResponse,
    settings: Settings,
) -> MediaInspectResponse:
    """Add a short-lived signed token so the public preview thumbnail can be saved directly."""
    if response.thumbnail_download_token or not response.thumbnail_url:
        return response
    try:
        sanitized = sanitize_and_validate_url(response.thumbnail_url)
        if not is_allowed_media_cdn_host(sanitized.hostname):
            return response
        ext = sanitized.path.rsplit(".", 1)[-1].lower() if "." in sanitized.path.rsplit("/", 1)[-1] else "jpg"
        if ext not in _THUMBNAIL_MIME_TYPES:
            ext = "jpg"
        filename = sanitize_filename(f"{response.title}_thumbnail", ext)
        token = create_download_token(
            secret=settings.downly_signing_secret,
            media_url=sanitized.normalized,
            filename=filename,
            mime_type=_THUMBNAIL_MIME_TYPES[ext],
            platform=response.platform.value,
            ttl_seconds=settings.download_token_ttl_seconds,
        )
        return response.model_copy(update={"thumbnail_download_token": token})
    except Exception:
        logger.debug("Could not attach a thumbnail download token for %s.", response.platform.value)
        return response


@router.post("/media/inspect", response_model=MediaInspectResponse)
async def inspect_media(
    payload: MediaInspectRequest,
    request: Request,
    settings: Settings = Depends(get_settings),
    client: httpx.AsyncClient = Depends(get_http_client),
    verify_dns: bool = Depends(get_verify_dns),
) -> MediaInspectResponse:
    """Validate URL, detect platform, and return authorized media metadata and formats."""
    detected = detect_platform(payload.url)
    logger.info(
        "Inspecting %s URL: %s",
        detected.platform.value,
        sanitize_url_for_log(detected.sanitized_url.normalized),
    )

    response: Optional[MediaInspectResponse] = None
    if detected.platform == PlatformName.YOUTUBE:
        response = await inspect_youtube_media(
            client, detected.sanitized_url.normalized, settings, verify_dns=verify_dns
        )
    elif detected.platform == PlatformName.INSTAGRAM:
        response = await inspect_instagram_media(
            client, detected.sanitized_url.normalized, settings, verify_dns=verify_dns
        )
    elif detected.platform == PlatformName.PINTEREST:
        response = await inspect_pinterest_media(
            client, detected.sanitized_url.normalized, settings, verify_dns=verify_dns
        )
    elif detected.platform == PlatformName.FACEBOOK:
        response = await inspect_facebook_media(
            client, detected.sanitized_url.normalized, settings, verify_dns=verify_dns
        )
    elif detected.platform == PlatformName.TIKTOK:
        response = await inspect_tiktok_media(
            client, detected.sanitized_url.normalized, settings, verify_dns=verify_dns
        )

    if response is None:
        raise DownlyError("Unsupported platform.", code="unsupported_platform", status_code=422)
    return _attach_thumbnail_download_token(response, settings)


def _cleanup_temp_file(path: str) -> None:
    try:
        if os.path.exists(path):
            os.unlink(path)
    except OSError:
        logger.warning("Failed to remove temporary download file.")


async def _iter_temp_file(path: str, chunk_size: int = 65536) -> AsyncIterator[bytes]:
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(chunk_size)
            if not chunk:
                break
            yield chunk


async def _serve_signed_media(
    *,
    token: str,
    disposition: str,
    settings: Settings,
    client: httpx.AsyncClient,
    verify_dns: bool,
) -> StreamingResponse:
    """Verify signed token, buffer with size/type checks, and stream media safely."""
    media_url, filename, declared_mime, platform = verify_download_token(
        token, settings.downly_signing_secret
    )
    sanitized = sanitize_and_validate_url(media_url)

    if not is_allowed_media_cdn_host(sanitized.hostname):
        raise SsrfBlockedError("Media host is not permitted for downloading.")

    if verify_dns:
        verify_public_dns_resolution(sanitized.hostname)

    temp_fd, temp_path = tempfile.mkstemp(prefix="downly_", suffix=".tmp")
    os.close(temp_fd)
    total_bytes = 0

    try:
        async with client.stream(
            "GET",
            sanitized.normalized,
            headers={"User-Agent": "DOWNLY-MediaDownloader/1.0"},
            follow_redirects=False,
        ) as upstream:
            if upstream.status_code in (301, 302, 303, 307, 308):
                raise SsrfBlockedError("Unexpected redirect from verified media CDN.")

            if upstream.status_code >= 400:
                raise MediaUnavailableError(
                    "The upstream media CDN declined the download request.",
                    platform=platform,
                    detail=f"CDN returned HTTP {upstream.status_code}.",
                    status_code=502 if upstream.status_code >= 500 else 404,
                )

            content_type = upstream.headers.get("content-type", declared_mime).split(";")[0].strip().lower()
            if not any(content_type.startswith(prefix) for prefix in ALLOWED_DOWNLOAD_MIME_PREFIXES):
                raise MediaUnavailableError(
                    "Upstream resource did not return a valid media file.",
                    platform=platform,
                    detail=f"Unexpected content type '{content_type}'.",
                    status_code=422,
                )

            content_length_hdr = upstream.headers.get("content-length")
            if content_length_hdr and content_length_hdr.isdigit():
                if int(content_length_hdr) > settings.max_download_bytes:
                    raise DownlyError(
                        "Media file exceeds the server's maximum download size limit.",
                        code="file_too_large",
                        status_code=413,
                        platform=platform,
                        detail=f"Maximum allowed file size is {settings.max_download_size_mb} MB.",
                    )

            with open(temp_path, "wb") as tmp_out:
                async for chunk in upstream.aiter_bytes(chunk_size=65536):
                    total_bytes += len(chunk)
                    if total_bytes > settings.max_download_bytes:
                        raise DownlyError(
                            "Media file exceeds the server's maximum download size limit.",
                            code="file_too_large",
                            status_code=413,
                            platform=platform,
                            detail=f"Maximum allowed file size is {settings.max_download_size_mb} MB.",
                        )
                    tmp_out.write(chunk)

        if total_bytes == 0:
            raise MediaUnavailableError(
                "Downloaded media stream was empty.",
                platform=platform,
                status_code=502,
            )

        safe_name = sanitize_filename(filename, filename.rsplit(".", 1)[-1] if "." in filename else "bin")
        headers = {
            "Content-Disposition": f'{disposition}; filename="{safe_name}"',
            "Content-Length": str(total_bytes),
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, max-age=300" if disposition == "inline" else "no-store",
        }
        return StreamingResponse(
            _iter_temp_file(temp_path),
            media_type=content_type or declared_mime,
            headers=headers,
            background=BackgroundTask(_cleanup_temp_file, temp_path),
        )
    except httpx.TimeoutException as exc:
        _cleanup_temp_file(temp_path)
        raise UpstreamApiError(
            "Timed out while downloading media from upstream CDN.",
            platform=platform,
            status_code=504,
        ) from exc
    except httpx.HTTPError as exc:
        _cleanup_temp_file(temp_path)
        raise UpstreamApiError(
            "Network error while fetching media from upstream CDN.",
            platform=platform,
            status_code=502,
        ) from exc
    except Exception:
        _cleanup_temp_file(temp_path)
        raise


@router.post("/media/engine/inspect", response_model=MediaInspectResponse)
async def inspect_media_with_engine(
    payload: MediaInspectRequest,
    settings: Settings = Depends(get_settings),
) -> MediaInspectResponse:
    """Inspect a supported public media URL with the yt-dlp extraction engine."""
    response = await run_in_threadpool(inspect_with_ytdlp, payload.url, settings)
    return _attach_thumbnail_download_token(response, settings)


def _cleanup_extractor_job(file_path: str) -> None:
    import shutil
    parent = os.path.dirname(file_path)
    shutil.rmtree(parent, ignore_errors=True)


@router.get("/media/engine/download")
async def download_media_with_engine(
    token: str = Query(..., min_length=10, max_length=8192),
    settings: Settings = Depends(get_settings),
) -> StreamingResponse:
    """Extract and stream the selected media format using yt-dlp (legacy synchronous flow)."""
    file_path, filename, mime_type = await run_in_threadpool(download_with_ytdlp, token, settings)
    file_size = os.path.getsize(file_path)
    return StreamingResponse(
        _iter_temp_file(file_path),
        media_type=mime_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Content-Length": str(file_size),
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
        background=BackgroundTask(_cleanup_extractor_job, file_path),
    )


@router.post(
    "/media/engine/jobs",
    response_model=DownloadJobStatus,
    status_code=status.HTTP_202_ACCEPTED,
)
async def create_engine_download_job(
    payload: DownloadJobCreateRequest,
    job_manager: JobManager = Depends(get_job_manager),
) -> DownloadJobStatus:
    """Create a background download job from a signed format token."""
    job = await run_in_threadpool(job_manager.create_job, payload.token)
    return DownloadJobStatus(**job)


@router.get("/media/engine/jobs/{job_id}", response_model=DownloadJobStatus)
async def get_engine_download_job(
    job_id: str,
    job_manager: JobManager = Depends(get_job_manager),
) -> DownloadJobStatus:
    """Return live status, progress, and diagnostics for a download job."""
    job = await run_in_threadpool(job_manager.get_job, job_id)
    return DownloadJobStatus(**job)


@router.post(
    "/media/engine/jobs/{job_id}/retry",
    response_model=DownloadJobStatus,
    status_code=status.HTTP_202_ACCEPTED,
)
async def retry_engine_download_job(
    job_id: str,
    job_manager: JobManager = Depends(get_job_manager),
) -> DownloadJobStatus:
    """Retry a failed or cancelled download job with the same signed format selection."""
    job = await run_in_threadpool(job_manager.retry_job, job_id)
    return DownloadJobStatus(**job)


@router.delete("/media/engine/jobs/{job_id}", response_model=DownloadJobStatus)
async def cancel_engine_download_job(
    job_id: str,
    job_manager: JobManager = Depends(get_job_manager),
) -> DownloadJobStatus:
    """Cancel an active download job and remove any temporary files."""
    job = await run_in_threadpool(job_manager.cancel_job, job_id)
    return DownloadJobStatus(**job)


@router.post(
    "/media/engine/jobs/{job_id}/pause",
    response_model=DownloadJobStatus,
    status_code=status.HTTP_202_ACCEPTED,
)
async def pause_engine_download_job(
    job_id: str,
    job_manager: JobManager = Depends(get_job_manager),
) -> DownloadJobStatus:
    """Pause an active download job, preserving partial files for resume."""
    job = await run_in_threadpool(job_manager.pause_job, job_id)
    return DownloadJobStatus(**job)


@router.post(
    "/media/engine/jobs/{job_id}/resume",
    response_model=DownloadJobStatus,
    status_code=status.HTTP_202_ACCEPTED,
)
async def resume_engine_download_job(
    job_id: str,
    job_manager: JobManager = Depends(get_job_manager),
) -> DownloadJobStatus:
    """Resume a paused download job from its preserved partial files."""
    job = await run_in_threadpool(job_manager.resume_job, job_id)
    return DownloadJobStatus(**job)


@router.get("/media/engine/jobs/{job_id}/file")
async def stream_engine_download_job_file(
    job_id: str,
    job_manager: JobManager = Depends(get_job_manager),
) -> StreamingResponse:
    """Stream a completed job's media file and clean up job storage afterwards."""
    job, file_path = await run_in_threadpool(job_manager.get_file, job_id)
    file_size = os.path.getsize(file_path)
    filename = job.get("filename") or "downly_media.bin"
    mime_type = job.get("mime_type") or "application/octet-stream"
    return StreamingResponse(
        _iter_temp_file(file_path),
        media_type=mime_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Content-Length": str(file_size),
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
        background=BackgroundTask(job_manager.cleanup_after_delivery, job_id),
    )


@router.post("/media/engine/jobs/{job_id}/save")
async def save_engine_download_job_to_library(
    job_id: str,
    payload: Optional[SaveLibraryJobRequest] = None,
    job_manager: JobManager = Depends(get_job_manager),
    settings: Settings = Depends(get_settings),
) -> dict:
    """Move a completed job's file into the local DOWNLY downloads folder."""
    ensure_library_access(settings)
    job, file_path = await run_in_threadpool(job_manager.get_file, job_id)
    entry = await run_in_threadpool(
        save_downloaded_file,
        file_path,
        job.get("filename") or "downly_media.bin",
        job.get("mime_type") or "application/octet-stream",
        title=(payload.title if payload else None) or "Downloaded media",
        platform=(payload.platform if payload else None) or "unknown",
        settings=settings,
    )
    await run_in_threadpool(job_manager.cleanup_after_delivery, job_id)
    return entry


@router.get("/desktop/library")
async def get_desktop_library(
    settings: Settings = Depends(get_settings),
) -> dict:
    """List files saved in the local DOWNLY downloads folder (newest first)."""
    ensure_library_access(settings)
    return await run_in_threadpool(list_library, settings)


@router.delete("/desktop/library/{entry_id}")
async def delete_desktop_library_entry(
    entry_id: str,
    settings: Settings = Depends(get_settings),
) -> dict:
    """Delete a saved media file from the local DOWNLY downloads folder."""
    ensure_library_access(settings)
    return await run_in_threadpool(delete_library_entry, entry_id, settings)


@router.post("/desktop/library/folder")
async def set_desktop_library_folder(
    payload: SetLibraryFolderRequest,
    settings: Settings = Depends(get_settings),
) -> dict:
    """Set a custom folder where future downloads are saved (persisted on this PC)."""
    ensure_library_access(settings)
    return await run_in_threadpool(set_downloads_directory, settings, payload.path)


@router.post("/desktop/library/choose-folder")
async def choose_desktop_library_folder(
    settings: Settings = Depends(get_settings),
) -> dict:
    """Open the native folder picker and save downloads to the chosen folder."""
    ensure_library_access(settings)
    return await run_in_threadpool(choose_downloads_directory, settings)


@router.post("/desktop/library/open-folder")
async def open_desktop_library_folder(
    settings: Settings = Depends(get_settings),
) -> dict:
    """Open the local DOWNLY downloads folder in the system file manager."""
    ensure_library_access(settings)
    return await run_in_threadpool(open_library_folder, settings)


@router.post("/desktop/library/{entry_id}/open")
async def open_desktop_library_entry(
    entry_id: str,
    settings: Settings = Depends(get_settings),
) -> dict:
    """Open a saved media file with the system's default application."""
    ensure_library_access(settings)
    return await run_in_threadpool(open_library_entry, entry_id, settings)


@router.post("/desktop/library/{entry_id}/reveal")
async def reveal_desktop_library_entry(
    entry_id: str,
    settings: Settings = Depends(get_settings),
) -> dict:
    """Reveal a saved media file in the system file manager."""
    ensure_library_access(settings)
    return await run_in_threadpool(reveal_library_entry, entry_id, settings)


@router.get("/media/preview")
async def preview_media(
    token: str = Query(..., min_length=10, max_length=4096),
    settings: Settings = Depends(get_settings),
    client: httpx.AsyncClient = Depends(get_http_client),
    verify_dns: bool = Depends(get_verify_dns),
) -> StreamingResponse:
    """Safely stream an inline image or video preview using a signed media token."""
    return await _serve_signed_media(
        token=token,
        disposition="inline",
        settings=settings,
        client=client,
        verify_dns=verify_dns,
    )


@router.get("/media/download")
async def download_media(
    token: str = Query(..., min_length=10, max_length=4096),
    settings: Settings = Depends(get_settings),
    client: httpx.AsyncClient = Depends(get_http_client),
    verify_dns: bool = Depends(get_verify_dns),
) -> StreamingResponse:
    """Securely verify a signed download token, buffer with size/type checks, and stream file."""
    return await _serve_signed_media(
        token=token,
        disposition="attachment",
        settings=settings,
        client=client,
        verify_dns=verify_dns,
    )
