"""Public-media extraction engine backed by yt-dlp.

Only URLs already classified as one of DOWNLY's supported platforms are accepted.
No browser cookies, login sessions, or DRM workarounds are configured.
"""
from __future__ import annotations

import base64
import copy
import glob
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable, Optional

from app.core.config import Settings
from app.core.exceptions import DownlyError, MediaUnavailableError, UpstreamApiError
from app.core.security import sanitize_filename
from app.schemas.media import (
    DownloadCapability,
    MediaFormatOption,
    MediaInspectResponse,
    PlatformName,
)
from app.services.detector import detect_platform

logger = logging.getLogger("downly.ytdlp")

PLATFORM_LABELS = {
    PlatformName.YOUTUBE: "YouTube",
    PlatformName.INSTAGRAM: "Instagram",
    PlatformName.PINTEREST: "Pinterest",
    PlatformName.FACEBOOK: "Facebook",
    PlatformName.TIKTOK: "TikTok",
}

IMAGE_EXTENSIONS = frozenset({"jpg", "jpeg", "png", "webp", "gif", "avif"})
MIME_BY_EXTENSION = {
    ".mp3": "audio/mpeg",
    ".mp4": "video/mp4",
    ".mkv": "video/x-matroska",
    ".webm": "video/webm",
    ".mov": "video/quicktime",
    ".m4v": "video/x-m4v",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".avif": "image/avif",
}

# "Best" is capped at Full HD (width/height <= 1920): 4K and 1440p streams are
# hundreds of MB, slow to download/merge, and often exceed the max file size limit.
# Higher resolutions stay available as explicit quality options below.
LEGACY_BEST_SELECTOR = "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/bestvideo*+bestaudio/best"
# Prefer H.264 (avc1) video + AAC (mp4a) audio explicitly: an .mp4 extension alone
# does not guarantee compatible codecs (YouTube serves AV1 inside .mp4, and the
# generic fallback can merge VP9/Opus into an MP4 container), which is exactly
# what made some downloads refuse to play in VLC and other players.
BEST_SELECTOR = (
    "bestvideo[width<=1920][height<=1920][ext=mp4][vcodec^=avc1]+bestaudio[ext=m4a][acodec^=mp4a]"
    "/bestvideo[width<=1920][height<=1920][ext=mp4][vcodec^=avc1]+bestaudio[ext=m4a]"
    "/best[width<=1920][height<=1920][ext=mp4][vcodec^=avc1]"
    "/bestvideo[width<=1920][height<=1920][ext=mp4]+bestaudio[ext=m4a]"
    "/best[width<=1920][height<=1920][ext=mp4]"
    "/bestvideo[width<=1920][height<=1920]+bestaudio"
    "/best[width<=1920][height<=1920]/best"
)
AUDIO_SELECTOR = "bestaudio/best"
# Used when FFmpeg is unavailable: pick a single-file stream so yt-dlp never needs to merge.
# Without FFmpeg there is no merge and no codec validation, so the selector
# itself must guarantee a single-file H.264+AAC MP4. No generic fallbacks:
# "/best[ext=mp4]" can be AV1-in-MP4, which is exactly what VLC refused.
PROGRESSIVE_BEST_SELECTOR = "best[width<=1920][height<=1920][ext=mp4][vcodec^=avc1][acodec^=mp4a]"
_HEIGHT_SELECTOR_RE = re.compile(
    r"^bestvideo\[height<=(\d+)\]\[ext=mp4\]\[vcodec\^=avc1\]\+bestaudio\[ext=m4a\]\[acodec\^=mp4a\]"
    r"/bestvideo\[height<=\1\]\[ext=mp4\]\[vcodec\^=avc1\]\+bestaudio\[ext=m4a\]"
    r"/best\[height<=\1\]\[ext=mp4\]\[vcodec\^=avc1\]"
    r"/bestvideo\[height<=\1\]\[ext=mp4\]\+bestaudio\[ext=m4a\]"
    r"/best\[height<=\1\]\[ext=mp4\]"
    r"/bestvideo\[height<=\1\]\+bestaudio"
    r"/best\[height<=\1\]/best$"
)
_PROGRESSIVE_HEIGHT_SELECTOR_RE = re.compile(
    r"^best\[height<=(\d+)\]\[ext=mp4\]\[vcodec\^=avc1\]\[acodec\^=mp4a\]$"
)

ProgressCallback = Callable[[dict[str, Any]], None]

_INFO_CACHE_MAX_ENTRIES = 24
_INSPECT_CACHE_MAX_ENTRIES = 48
_INSPECT_CACHE_TTL_SECONDS = 90
_info_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_info_cache_lock = threading.Lock()
_inspect_cache: dict[tuple[str, str], tuple[float, Any]] = {}
_inspect_cache_lock = threading.Lock()


def _purge_expired(cache: dict[Any, tuple[float, Any]], now: float) -> None:
    expired = [key for key, (expires, _) in cache.items() if expires <= now]
    for key in expired:
        cache.pop(key, None)


def _store_info(info: dict[str, Any], settings: Settings) -> Optional[str]:
    ttl = settings.info_cache_ttl_seconds
    if ttl <= 0 or settings.app_env == "test":
        return None
    cache_id = secrets.token_urlsafe(12)
    now = time.time()
    with _info_cache_lock:
        _purge_expired(_info_cache, now)
        while len(_info_cache) >= _INFO_CACHE_MAX_ENTRIES:
            oldest = min(_info_cache.items(), key=lambda item: item[1][0])[0]
            _info_cache.pop(oldest, None)
        # Store a bounded subset of fields needed for downloading.
        _info_cache[cache_id] = (now + ttl, copy.deepcopy(info))
    return cache_id


def _get_cached_info(cache_id: str) -> Optional[dict[str, Any]]:
    if not cache_id:
        return None
    now = time.time()
    with _info_cache_lock:
        _purge_expired(_info_cache, now)
        entry = _info_cache.get(cache_id)
        if entry is None:
            return None
        return copy.deepcopy(entry[1])


# Top-level keys that extract_info() copies from the initially selected format.
# They must be stripped before re-processing cached info, otherwise yt-dlp would
# download the stale previously-selected format (e.g. a video stream) instead of
# the user's requested format.
_PROCESSED_FORMAT_KEYS = frozenset(
    {
        "url",
        "format",
        "format_id",
        "format_note",
        "ext",
        "protocol",
        "acodec",
        "vcodec",
        "width",
        "height",
        "fps",
        "rows",
        "columns",
        "aspect_ratio",
        "resolution",
        "dynamic_range",
        "video_ext",
        "audio_ext",
        "vbr",
        "abr",
        "tbr",
        "asr",
        "audio_channels",
        "filesize",
        "filesize_approx",
        "container",
        "quality",
        "source_preference",
        "preference",
        "language_preference",
        "http_headers",
        "downloader_options",
        "fragments",
        "manifest_url",
        "fragment_base_url",
        "has_drm",
        "_has_drm",
        "_format_sort_fields",
        "requested_formats",
        "requested_downloads",
        "requested_subtitles",
        "__postprocessors",
        "__pending_error",
    }
)


def _prepare_cached_info(info: dict[str, Any]) -> dict[str, Any]:
    cleaned = copy.deepcopy(info)
    for key in _PROCESSED_FORMAT_KEYS:
        cleaned.pop(key, None)
    return cleaned


def _get_cached_inspect(secret: str, normalized_url: str, settings: Settings) -> Optional[MediaInspectResponse]:
    if settings.app_env == "test" or settings.info_cache_ttl_seconds <= 0:
        return None
    now = time.time()
    key = (secret, normalized_url)
    with _inspect_cache_lock:
        _purge_expired(_inspect_cache, now)
        entry = _inspect_cache.get(key)
        return entry[1] if entry is not None else None


def _store_cached_inspect(
    secret: str, normalized_url: str, response: MediaInspectResponse, settings: Settings
) -> None:
    if settings.app_env == "test" or settings.info_cache_ttl_seconds <= 0:
        return
    ttl = min(_INSPECT_CACHE_TTL_SECONDS, settings.download_token_ttl_seconds // 2, settings.info_cache_ttl_seconds)
    if ttl <= 0:
        return
    now = time.time()
    with _inspect_cache_lock:
        _purge_expired(_inspect_cache, now)
        while len(_inspect_cache) >= _INSPECT_CACHE_MAX_ENTRIES:
            oldest = min(_inspect_cache.items(), key=lambda item: item[1][0])[0]
            _inspect_cache.pop(oldest, None)
        _inspect_cache[(secret, normalized_url)] = (now + ttl, response)


class DownloadCancelledError(Exception):
    """Raised internally when a user cancels an in-flight download job."""


class DownloadPausedError(Exception):
    """Raised internally when a user pauses an in-flight download job.

    Partial ``.part`` files are preserved in ``work_dir`` so the job can be
    resumed later with the same output template.
    """

    def __init__(self, work_dir: Optional[str] = None) -> None:
        super().__init__("Download paused.")
        self.work_dir = work_dir


class _DebugLogger:
    """Route yt-dlp's noisy logging through DOWNLY's logger at debug level."""

    def debug(self, msg: str) -> None:
        if msg:
            logger.debug("yt-dlp: %s", msg)

    def info(self, msg: str) -> None:
        if msg:
            logger.debug("yt-dlp: %s", msg)

    def warning(self, msg: str) -> None:
        if msg:
            logger.debug("yt-dlp warning: %s", msg)

    def error(self, msg: str) -> None:
        if msg:
            logger.debug("yt-dlp error: %s", msg)


def _youtube_dl_class():
    try:
        from yt_dlp import YoutubeDL
        return YoutubeDL
    except ImportError as exc:  # pragma: no cover - depends on deployment install
        raise UpstreamApiError(
            "The media extraction engine is not installed on this server.",
            detail="Install backend requirements and restart the backend.",
            status_code=503,
        ) from exc


def _resolve_executable(candidate: Optional[str], name: str = "ffmpeg") -> Optional[str]:
    """Resolve an explicit file, or a directory containing ``name``."""
    if not candidate:
        return None
    path = Path(candidate).expanduser()
    if path.is_dir():
        names = (f"{name}.exe", name) if os.name == "nt" else (name,)
        for binary_name in names:
            nested = path / binary_name
            if nested.is_file():
                return str(nested)
        return None
    if path.is_file():
        return str(path)
    return None


def _bundled_bin_dirs() -> list[Path]:
    """Directories that may contain bundled ffmpeg/node binaries.

    Packaged (PyInstaller one-directory) layout: DOWNLY.exe next to
    _internal/bin/ffmpeg.exe + node.exe, with sys._MEIPASS == _internal.
    The engine must find them by itself -- relying on the launcher having
    set FFMPEG_PATH/PATH first meant a partial install (or antivirus
    quarantine of one file) silently lost FFmpeg and validation.
    """
    dirs: list[Path] = []
    env_bin = os.environ.get("DOWNLY_BIN_DIR")
    if env_bin:
        dirs.append(Path(env_bin))
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        dirs.append(Path(meipass) / "bin")
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        dirs.extend([exe_dir / "_internal" / "bin", exe_dir / "bin"])
    here = Path(__file__).resolve()
    for root in here.parents[:4]:
        dirs.extend([root / "vendor" / "bin", root / "vendor" / "ffmpeg" / "bin", root / "bin"])
    try:
        cwd = Path.cwd().resolve()
        for root in list(cwd.parents[:3]) + [cwd]:
            dirs.append(root / "vendor" / "bin")
    except OSError:  # pragma: no cover - cwd may be unavailable
        pass
    seen: set[str] = set()
    unique: list[Path] = []
    for d in dirs:
        key = str(d)
        if key not in seen:
            seen.add(key)
            unique.append(d)
    return unique


def _bundled_binary(name: str) -> Optional[str]:
    names = (f"{name}.exe", name) if os.name == "nt" else (name,)
    for base in _bundled_bin_dirs():
        for candidate_name in names:
            candidate = base / candidate_name
            if candidate.is_file():
                return str(candidate)
    return None


def _bundled_binary_candidates(name: str) -> list[str]:
    """Binary shipped alongside the project (vendor/bin) or the packaged desktop app."""
    names = (f"{name}.exe", name) if os.name == "nt" else (name,)
    return [str(base / binary_name) for base in _bundled_bin_dirs() for binary_name in names]


def _bundled_ffmpeg_candidates() -> list[str]:
    """FFmpeg shipped alongside the project (vendor/bin) or the packaged desktop app."""
    return _bundled_binary_candidates("ffmpeg")


def _resolve_bundled_tool(
    name: str,
    explicit: str,
    env_vars: tuple[str, ...],
    extra_candidates: Optional[list[Optional[str]]] = None,
) -> Optional[str]:
    """Locate a binary from config, env, bundled dirs, PATH, or common install dirs."""
    candidates: list[Optional[str]] = [explicit or None]
    candidates.extend(os.environ.get(var) for var in env_vars)
    candidates.extend(extra_candidates or [])
    candidates.extend(_bundled_binary_candidates(name))
    candidates.append(shutil.which(name))
    if os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            winget_link = Path(local_app_data) / "Microsoft" / "WinGet" / "Links" / f"{name}.exe"
            candidates.append(str(winget_link))
            for match in glob.glob(
                str(Path(local_app_data) / "Microsoft" / "WinGet" / "Packages" / "*FFmpeg*" / "**" / "bin" / f"{name}.exe"),
                recursive=True,
            ):
                candidates.append(match)
        candidates.extend(
            [
                rf"C:\ffmpeg\bin\{name}.exe",
                rf"C:\ProgramData\chocolatey\bin\{name}.exe",
                rf"C:\Program Files\ffmpeg\bin\{name}.exe",
            ]
        )
    else:
        candidates.extend(
            [
                f"/usr/bin/{name}",
                f"/usr/local/bin/{name}",
                f"/opt/homebrew/bin/{name}",
                f"/snap/bin/{name}",
            ]
        )

    for candidate in candidates:
        resolved = _resolve_executable(candidate, name)
        if resolved:
            return resolved
    return None


def resolve_ffmpeg_path(settings: Settings) -> Optional[str]:
    """Locate an FFmpeg binary from config, env, bundled vendor bin, PATH, or common dirs."""
    resolved = _resolve_bundled_tool(
        "ffmpeg",
        getattr(settings, "ffmpeg_location", "") or "",
        ("FFMPEG_PATH", "FFMPEG_LOCATION", "FFMPEG_BINARY"),
    )
    if resolved:
        return resolved

    # Optional pure-Python fallback if the imageio-ffmpeg wheel is installed.
    try:  # pragma: no cover - optional dependency
        import imageio_ffmpeg  # type: ignore

        resolved = _resolve_executable(imageio_ffmpeg.get_ffmpeg_exe(), "ffmpeg")
        if resolved:
            return resolved
    except Exception:
        pass
    return None


def _sibling_probe_candidate(ffmpeg_path: Optional[str]) -> Optional[str]:
    if not ffmpeg_path:
        return None
    sibling = Path(ffmpeg_path).with_name("ffprobe.exe" if os.name == "nt" else "ffprobe")
    return str(sibling) if sibling.is_file() else None


def resolve_ffprobe_path(settings: Settings) -> Optional[str]:
    """Locate FFprobe for strict container/stream validation.

    Packaged builds bundle ffprobe.exe next to ffmpeg.exe. If a custom FFmpeg
    directory is configured, its sibling ffprobe is preferred before PATH.
    """
    ffmpeg_path = resolve_ffmpeg_path(settings)
    return _resolve_bundled_tool(
        "ffprobe",
        getattr(settings, "ffprobe_location", "") or "",
        ("FFPROBE_PATH", "FFPROBE_LOCATION", "FFPROBE_BINARY"),
        extra_candidates=[_sibling_probe_candidate(ffmpeg_path)],
    )


def resolve_node_path() -> Optional[str]:
    """Bundled node.exe first (packaged app), then PATH. Explicit path so
    yt-dlp's JS challenge solver works even if PATH was never prepared."""
    return _bundled_binary("node") or shutil.which("node")


def _js_runtimes() -> Optional[dict[str, dict[str, Any]]]:
    """Enable a JavaScript runtime for YouTube challenge solving when available."""
    node = resolve_node_path()
    if node:
        return {"node": {"path": node}}
    for runtime in ("deno", "bun"):
        found = shutil.which(runtime)
        if found:
            return {runtime: {"path": found}}
    return None


def _ejs_installed() -> bool:
    try:
        import yt_dlp_ejs  # noqa: F401

        return True
    except Exception:
        return False


def get_engine_diagnostics(settings: Settings) -> dict[str, Any]:
    """Report availability of optional engine components for diagnostics."""
    ffmpeg_path = resolve_ffmpeg_path(settings)
    ffprobe_path = resolve_ffprobe_path(settings)
    try:
        from yt_dlp import version as yt_dlp_version

        ytdlp_version = yt_dlp_version.__version__
    except Exception:  # pragma: no cover - depends on deployment install
        ytdlp_version = None
    node_path = resolve_node_path()
    js_runtime = "node" if node_path else next((rt for rt in ("deno", "bun") if shutil.which(rt)), None)
    return {
        "yt_dlp_installed": ytdlp_version is not None,
        "yt_dlp_version": ytdlp_version,
        "ffmpeg_available": bool(ffmpeg_path),
        "ffmpeg_path": ffmpeg_path,
        "ffprobe_available": bool(ffprobe_path),
        "ffprobe_path": ffprobe_path,
        "ejs_installed": _ejs_installed(),
        "js_runtime": js_runtime,
        "js_runtime_path": node_path or (shutil.which(js_runtime) if js_runtime else None),
    }


def _ytdlp_cache_dir() -> Optional[str]:
    """Writable cache dir so yt-dlp does not re-download its JS challenge
    solver component (and player JS) from GitHub on every single extraction,
    which made every inspect/download slow and fragile."""
    try:
        cache_dir = Path(tempfile.gettempdir()) / "downly-yt-dlp-cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        return str(cache_dir)
    except OSError:
        return None


def _base_options(settings: Settings) -> dict[str, Any]:
    options: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "ignoreerrors": False,
        # 12s (the old derived value) was too short for slow connections and
        # caused spurious timeouts; media CDNs need more headroom.
        "socket_timeout": 30,
        # Low retry counts turned brief network hiccups into failed downloads.
        "retries": 10,
        "fragment_retries": 10,
        "max_filesize": settings.max_download_bytes,
        "enable_file_urls": False,
        "restrictfilenames": True,
        "extractor_retries": 3,
        "skip_unavailable_fragments": False,
        # Keep partial .part files so a paused job can resume where it stopped.
        "continuedl": True,
        "noprogress": True,
        "logger": _DebugLogger(),
        # Parallel DASH/HLS fragments + 10 MB HTTP chunks: YouTube throttles a
        # single connection hard, chunked requests keep the pipe full.
        "concurrent_fragment_downloads": 8,
        "http_chunk_size": 10485760,
    }
    cache_dir = _ytdlp_cache_dir()
    if cache_dir:
        options["cachedir"] = cache_dir
    # yt-dlp-ejs is bundled with the app; only allow downloading the solver
    # component from GitHub when the local package is missing. Forcing the
    # remote component made first-run inspection fail/slow on machines
    # where GitHub is blocked or antivirus interferes.
    if not _ejs_installed():
        options["remote_components"] = {"ejs:github"}
    js_runtimes = _js_runtimes()
    if js_runtimes:
        options["js_runtimes"] = js_runtimes
    ffmpeg_path = resolve_ffmpeg_path(settings)
    if ffmpeg_path:
        options["ffmpeg_location"] = ffmpeg_path
    return options


def _sanitize_error_message(message: str) -> str:
    cleaned = re.sub(r"https?://\S+", "[url]", message or "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:400] or "Unknown extractor error."


def _is_ffmpeg_error(message: str) -> bool:
    lowered = message.lower()
    return (
        "ffmpeg is not installed" in lowered
        or "ffmpeg not installed" in lowered
        or "ffmpeg not found" in lowered
        or "ffprobe" in lowered
        or "postprocessing" in lowered and "ffmpeg" in lowered
    )


def _map_extractor_exception(exc: Exception) -> DownlyError:
    message = str(exc)
    lowered = message.lower()
    if any(marker in lowered for marker in (
        "challenge solver", "js runtime", "javascript runtime", "no supported javascript",
        "ejs", "remote component", "signature solving", "n challenge",
    )):
        return DownlyError(
            "YouTube verification could not run on this PC.",
            code="solver_unavailable",
            status_code=503,
            detail=(
                "DOWNLY could not run its bundled JavaScript solver (node). "
                "Reinstall DOWNLY, make sure antivirus did not quarantine files "
                "in the DOWNLY folder, then try again."
            ),
        )
    if _is_ffmpeg_error(message):
        return DownlyError(
            "FFmpeg is required to merge video/audio or convert MP3 on the server.",
            code="ffmpeg_missing",
            status_code=503,
            detail="Install FFmpeg on the backend host (and expose it on PATH or set FFMPEG_LOCATION), then restart the backend.",
        )
    if "larger than max-filesize" in lowered or "max-filesize" in lowered or "file is larger than" in lowered:
        return DownlyError(
            "Media file exceeds the server's maximum download size limit.",
            code="file_too_large",
            status_code=413,
            detail="Choose a lower quality option or increase MAX_DOWNLOAD_SIZE_MB on the server.",
        )
    if any(word in lowered for word in ("private", "login", "sign in", "not available", "unavailable", "removed", "deleted")):
        return MediaUnavailableError(
            "This media is private, unavailable, or requires an account.",
            detail="DOWNLY only processes media accessible without bypassing account or access controls.",
            status_code=403,
        )
    if "requested format is not available" in lowered:
        return MediaUnavailableError(
            "The selected quality is no longer available for this media.",
            detail="Fetch the media again to refresh the available format list.",
            status_code=409,
        )
    if "unsupported url" in lowered:
        return MediaUnavailableError(
            "The extractor does not support this URL.",
            detail="Make sure the link points directly to a public media post or video.",
            status_code=422,
        )
    if "http error 403" in lowered or "403: forbidden" in lowered or "failed to download" in lowered and "403" in lowered:
        return MediaUnavailableError(
            "The platform declined the media download request (HTTP 403).",
            detail="Try a different quality option or re-fetch the link later; platform access tokens may have expired.",
            status_code=502,
        )
    if "timed out" in lowered or "timeout" in lowered:
        return UpstreamApiError(
            "Timed out while downloading media from the platform.",
            detail="The platform did not respond in time. Try again or choose a lower quality.",
            status_code=504,
        )
    return MediaUnavailableError(
        "The extractor could not download this media.",
        detail=_sanitize_error_message(message),
        status_code=502,
    )


def _is_youtube_url(url: str) -> bool:
    lowered = (url or "").lower()
    return "youtube.com" in lowered or "youtu.be" in lowered


_DEFINITIVE_UNAVAILABLE_MARKERS = (
    "private video",
    "video unavailable",
    "this video is unavailable",
    "this video is not available",
    "has been removed",
    "was deleted",
    "removed by the uploader",
    "members-only",
    "age-restricted",
    "not available in your country",
    "account associated with this video has been terminated",
)


def _is_definitive_unavailable(message: str) -> bool:
    """True only when the media itself is gone/private (not a client-specific failure).

    Errors such as "No video formats found" or "Requested format is not available"
    are client/extractor hiccups and must still try the fallback clients.
    """
    lowered = (message or "").lower()
    if "no video formats found" in lowered or "requested format is not available" in lowered:
        return False
    return any(marker in lowered for marker in _DEFINITIVE_UNAVAILABLE_MARKERS)


def _raise_extraction_error(exc: Exception) -> None:
    logger.info("yt-dlp inspection failed (%s): %s", type(exc).__name__, _sanitize_error_message(str(exc)))
    mapped = _map_extractor_exception(exc)
    if isinstance(mapped, DownlyError) and mapped.code in ("media_unavailable",):
        raise mapped from exc
    raise MediaUnavailableError(
        "DOWNLY could not extract media from this link.",
        detail=mapped.message
        if mapped.message
        else "The platform may have changed its page, rate-limited the request, or made this media unavailable. Try again later.",
        status_code=422,
    ) from exc


def _extract_info(url: str, settings: Settings) -> dict[str, Any]:
    YoutubeDL = _youtube_dl_class()
    base_options = _base_options(settings)
    base_options["skip_download"] = True
    is_youtube = _is_youtube_url(url)

    attempt_options: list[dict[str, Any]] = []
    if is_youtube:
        # visionos alone returns the full format list in ~3s vs ~10s for the default
        # multi-client extraction. Fall back to yt-dlp's default clients if it fails.
        fast_options = dict(base_options)
        fast_options["extractor_args"] = {"youtube": {"player_client": ["visionos"]}}
        attempt_options.append(fast_options)
    attempt_options.append(base_options)

    last_exc: Optional[Exception] = None
    for index, options in enumerate(attempt_options):
        try:
            with YoutubeDL(options) as ydl:
                info = ydl.extract_info(url, download=False)
            if isinstance(info, dict) and (info.get("formats") or info.get("url")):
                return info
            last_exc = MediaUnavailableError("No downloadable media was found at this URL.", status_code=404)
        except DownlyError:
            raise
        except Exception as exc:
            last_exc = exc
            # Don't retry links that are definitively private/unavailable.
            if _is_definitive_unavailable(str(exc)):
                _raise_extraction_error(exc)
            if index + 1 < len(attempt_options):
                logger.info(
                    "Fast YouTube client failed (%s); retrying with default clients.",
                    _sanitize_error_message(str(exc)),
                )
                continue
            _raise_extraction_error(exc)

    if isinstance(last_exc, DownlyError):
        raise last_exc
    if last_exc is not None:
        _raise_extraction_error(last_exc)
    raise MediaUnavailableError("No downloadable media was found at this URL.", status_code=404)


def _sign_payload(payload: dict[str, Any], secret: str) -> str:
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
    encoded = base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")
    signature = hmac.new(secret.encode(), encoded.encode("ascii"), hashlib.sha256).digest()
    return encoded + "." + base64.urlsafe_b64encode(signature).rstrip(b"=").decode("ascii")


def _verify_payload(token: str, secret: str) -> dict[str, Any]:
    if not token or len(token) > 8192 or "." not in token:
        raise DownlyError("Invalid download token.", code="invalid_download_token", status_code=400)
    encoded, signature = token.split(".", 1)
    expected = hmac.new(secret.encode(), encoded.encode("ascii"), hashlib.sha256).digest()
    expected_text = base64.urlsafe_b64encode(expected).rstrip(b"=").decode("ascii")
    if not hmac.compare_digest(signature, expected_text):
        raise DownlyError("Invalid download token.", code="invalid_download_token", status_code=403)
    try:
        padding = "=" * (-len(encoded) % 4)
        payload = json.loads(base64.urlsafe_b64decode(encoded + padding))
    except Exception as exc:
        raise DownlyError("Invalid download token.", code="invalid_download_token", status_code=400) from exc
    if not isinstance(payload, dict):
        raise DownlyError("Invalid download token.", code="invalid_download_token", status_code=400)
    if int(payload.get("exp", 0)) < int(time.time()):
        raise DownlyError("Download link expired. Inspect the URL again.", code="download_token_expired", status_code=410)
    return payload


def _format_selector(key: str, height: Optional[int] = None) -> str:
    if key == "best":
        return BEST_SELECTOR
    if key == "mp3":
        return AUDIO_SELECTOR
    if key.startswith("height_") and height:
        return (
            f"bestvideo[height<={height}][ext=mp4][vcodec^=avc1]+bestaudio[ext=m4a][acodec^=mp4a]"
            f"/bestvideo[height<={height}][ext=mp4][vcodec^=avc1]+bestaudio[ext=m4a]"
            f"/best[height<={height}][ext=mp4][vcodec^=avc1]"
            f"/bestvideo[height<={height}][ext=mp4]+bestaudio[ext=m4a]"
            f"/best[height<={height}][ext=mp4]"
            f"/bestvideo[height<={height}]+bestaudio"
            f"/best[height<={height}]/best"
        )
    raise DownlyError("Unsupported format selection.", code="invalid_format", status_code=400)


def _progressive_video_selector(key: str, height: Optional[int] = None) -> str:
    """Single-file selectors for machines without FFmpeg (no merging required)."""
    if key == "best":
        return PROGRESSIVE_BEST_SELECTOR
    if key.startswith("height_") and height:
        return f"best[height<={height}][ext=mp4][vcodec^=avc1][acodec^=mp4a]"
    raise DownlyError("Unsupported format selection.", code="invalid_format", status_code=400)


def _is_allowed_selector(selector: str) -> bool:
    if selector in (BEST_SELECTOR, LEGACY_BEST_SELECTOR, AUDIO_SELECTOR, PROGRESSIVE_BEST_SELECTOR):
        return True
    return bool(_HEIGHT_SELECTOR_RE.match(selector) or _PROGRESSIVE_HEIGHT_SELECTOR_RE.match(selector))


def validate_download_payload(payload: dict[str, Any]) -> tuple[Any, str, str]:
    """Validate the signed token payload's URL, platform, and format selection."""
    url = str(payload.get("url") or "")
    target = detect_platform(url)
    if target.platform.value != payload.get("platform"):
        raise DownlyError("Download token platform mismatch.", code="invalid_download_token", status_code=403)
    selector = str(payload.get("selector") or "")
    requested_ext = str(payload.get("ext") or "").lower()
    is_image = requested_ext in IMAGE_EXTENSIONS and selector == "best"
    if not _is_allowed_selector(selector) and not is_image:
        raise DownlyError("Invalid format selection.", code="invalid_format", status_code=400)
    if not is_image and requested_ext not in ("mp4", "mp3"):
        raise DownlyError("Invalid format selection.", code="invalid_format", status_code=400)
    ext = requested_ext if is_image else ("mp3" if requested_ext == "mp3" else "mp4")
    return target, selector, ext


def parse_and_validate_token(token: str, settings: Settings) -> dict[str, Any]:
    payload = _verify_payload(token, settings.downly_signing_secret)
    validate_download_payload(payload)
    return payload


def _format_size(fmt: dict[str, Any]) -> Optional[int]:
    for key in ("filesize", "filesize_approx"):
        value = fmt.get(key)
        if isinstance(value, (int, float)) and value > 0:
            return int(value)
    return None


def _estimate_video_size(formats_data: list[Any], height: Optional[int]) -> Optional[int]:
    """Estimate the merged MP4 size for a quality option.

    ``height=None`` estimates the "best" option, which is capped at Full HD
    (width/height <= 1920) to match ``BEST_SELECTOR``.
    """
    videos: list[dict[str, Any]] = []
    for fmt in formats_data:
        if not isinstance(fmt, dict):
            continue
        if fmt.get("vcodec") in (None, "none") or not fmt.get("height"):
            continue
        if height is not None:
            if int(fmt.get("height") or 0) != height:
                continue
        else:
            width = fmt.get("width")
            if int(fmt.get("height") or 0) > 1920 or (width and int(width) > 1920):
                continue
        videos.append(fmt)
    if not videos:
        return None
    if height is None:
        videos.sort(
            key=lambda f: (1 if str(f.get("ext")) == "mp4" else 0, int(f.get("height") or 0)),
            reverse=True,
        )
    else:
        videos.sort(key=lambda f: 1 if str(f.get("ext")) == "mp4" else 0, reverse=True)
    sized = [f for f in videos if _format_size(f)]
    if not sized:
        return None
    video_size = max(_format_size(f) or 0 for f in sized)
    audio_sizes = [
        _format_size(f)
        for f in formats_data
        if isinstance(f, dict)
        and f.get("acodec") not in (None, "none")
        and f.get("vcodec") in (None, "none")
        and _format_size(f)
    ]
    audio_size = min(audio_sizes) if audio_sizes else 0
    # If the chosen video already contains audio, don't add a separate audio track.
    chosen = videos[0]
    if chosen.get("acodec") not in (None, "none"):
        audio_size = 0
    total = video_size + audio_size
    return total if total > 0 else None


def inspect_with_ytdlp(url: str, settings: Settings) -> MediaInspectResponse:
    target = detect_platform(url)
    normalized_url = target.sanitized_url.normalized
    cached_inspect = _get_cached_inspect(settings.downly_signing_secret, normalized_url, settings)
    if cached_inspect is not None:
        return cached_inspect
    info = _extract_info(normalized_url, settings)
    cache_id = _store_info(info, settings)
    platform = target.platform
    title = str(info.get("title") or f"{PLATFORM_LABELS[platform]} media")[:240]
    extractor = str(info.get("extractor_key") or info.get("extractor") or "yt-dlp")
    webpage_url = str(info.get("webpage_url") or target.sanitized_url.normalized)
    duration = info.get("duration")
    duration_seconds = int(duration) if isinstance(duration, (int, float)) and duration > 0 else None
    thumb = info.get("thumbnail") if isinstance(info.get("thumbnail"), str) else None
    uploader = info.get("uploader") or info.get("channel") or info.get("creator")
    uploader_url = info.get("uploader_url") or info.get("channel_url")
    formats_data = info.get("formats") or []
    if not isinstance(formats_data, list):
        formats_data = []
    has_audio = any(f.get("acodec") not in (None, "none") for f in formats_data if isinstance(f, dict))
    has_video = any(f.get("vcodec") not in (None, "none") for f in formats_data if isinstance(f, dict))
    if not formats_data and info.get("vcodec") not in (None, "none"):
        has_video = True
    if not formats_data and info.get("acodec") not in (None, "none"):
        has_audio = True
    image_ext = str(info.get("ext") or "").lower()
    if image_ext not in IMAGE_EXTENSIONS:
        image_ext = next(
            (
                str(f.get("ext")).lower()
                for f in formats_data
                if isinstance(f, dict) and str(f.get("ext") or "").lower() in IMAGE_EXTENSIONS
            ),
            "",
        )
    has_image = bool(image_ext) and not has_video and not has_audio
    if not formats_data and not info.get("url"):
        raise MediaUnavailableError("The platform did not provide downloadable media formats.", status_code=404)

    ffmpeg_available = bool(resolve_ffmpeg_path(settings))
    formats: list[MediaFormatOption] = []
    common = {
        "url": webpage_url,
        "platform": platform.value,
        "title": title,
        "exp": int(time.time()) + settings.download_token_ttl_seconds,
    }
    if cache_id:
        common["cache_id"] = cache_id

    if has_video:
        heights = sorted(
            {
                int(f.get("height"))
                for f in formats_data
                if isinstance(f, dict)
                and f.get("height")
                and f.get("vcodec") not in (None, "none")
                and 0 < int(f.get("height")) <= 2160
            }
        )
        preferred = [h for h in (2160, 1440, 1080, 720, 480, 360, 240, 144) if h in heights]
        if not preferred:
            preferred = sorted(heights, reverse=True)
        max_estimated_bytes = int(settings.max_download_bytes * 1.02)

        def _video_format(
            key: str,
            label: str,
            quality: str,
            height: Optional[int],
            estimated: Optional[int],
        ) -> MediaFormatOption:
            selector = (
                _format_selector(key, height)
                if ffmpeg_available
                else _progressive_video_selector(key, height)
            )
            token = _sign_payload(
                {**common, "selector": selector, "ext": "mp4", "audio_only": False},
                settings.downly_signing_secret,
            )
            return MediaFormatOption(
                id=key,
                label=label,
                format="mp4",
                quality=quality,
                mime_type="video/mp4",
                file_size_bytes=estimated,
                downloadable=True,
                download_token=token,
                source_note=(
                    "Merged MP4 (video + audio) using FFmpeg."
                    if ffmpeg_available
                    else "Single-file MP4 (FFmpeg not found, so merging is skipped)."
                ),
            )

        best_estimated = _estimate_video_size(formats_data, None)
        if best_estimated is None:
            direct = _format_size(info)
            best_estimated = direct if direct and direct > 0 else None
        formats.append(
            _video_format(
                "best",
                "Best quality (up to 1080p)",
                "Best",
                None,
                best_estimated,
            )
        )

        # Offer up to 6 explicit heights (highest that fit first), skipping any
        # quality guaranteed to exceed the max download size (e.g. 4K streams).
        chosen_heights: list[tuple[int, Optional[int]]] = []
        for height in sorted(preferred, reverse=True):
            if len(chosen_heights) >= 6:
                break
            estimated = _estimate_video_size(formats_data, height)
            if estimated is not None and estimated > max_estimated_bytes:
                continue
            chosen_heights.append((height, estimated))
        for height, estimated in sorted(chosen_heights):
            formats.append(
                _video_format(
                    f"height_{height}",
                    f"Up to {height}p",
                    f"{height}p",
                    height,
                    estimated,
                )
            )

    if has_audio or info.get("acodec") not in (None, "none") or has_video:
        token = _sign_payload(
            {**common, "selector": _format_selector("mp3"), "ext": "mp3", "audio_only": True},
            settings.downly_signing_secret,
        )
        formats.append(
            MediaFormatOption(
                id="audio_mp3",
                label="Audio (MP3)",
                format="mp3",
                quality="192 kbps",
                mime_type="audio/mpeg",
                file_size_bytes=None,
                # MP3 extraction always needs FFmpeg; keep the option visible but disabled without it.
                downloadable=ffmpeg_available,
                download_token=token,
                source_note=(
                    "Extracted and converted to MP3 with FFmpeg."
                    if ffmpeg_available
                    else "Requires FFmpeg for MP3 conversion."
                ),
            )
        )

    if has_image:
        mime_by_ext = {
            "jpg": "image/jpeg",
            "jpeg": "image/jpeg",
            "png": "image/png",
            "webp": "image/webp",
            "gif": "image/gif",
            "avif": "image/avif",
        }
        token = _sign_payload(
            {**common, "selector": "best", "ext": image_ext, "audio_only": False},
            settings.downly_signing_secret,
        )
        formats.append(
            MediaFormatOption(
                id="image_original",
                label="Original image",
                format=image_ext,
                quality="Original",
                mime_type=mime_by_ext[image_ext],
                file_size_bytes=_format_size(info) if isinstance(info, dict) else None,
                downloadable=True,
                download_token=token,
                source_note="Original image file extracted from the public media page.",
            )
        )

    if not formats:
        raise MediaUnavailableError("No supported audio or video formats were returned for this media.", status_code=404)

    duration_text = None
    if duration_seconds:
        mins, secs = divmod(duration_seconds, 60)
        hrs, mins = divmod(mins, 60)
        duration_text = f"{hrs}:{mins:02d}:{secs:02d}" if hrs else f"{mins}:{secs:02d}"

    limitation_reason = None
    if not ffmpeg_available and (has_video or has_audio):
        limitation_reason = (
            "FFmpeg was not found on this backend, so downloads use single-file formats and "
            "MP3 audio conversion is unavailable. The packaged DOWNLY desktop app includes FFmpeg."
        )

    response = MediaInspectResponse(
        platform=platform,
        platform_display_name=PLATFORM_LABELS[platform],
        original_url=url,
        canonical_url=webpage_url,
        media_id=str(info.get("id")) if info.get("id") is not None else None,
        title=title,
        creator_name=str(uploader) if uploader else None,
        creator_url=str(uploader_url) if uploader_url else None,
        thumbnail_url=thumb,
        duration_seconds=duration_seconds,
        duration_formatted=duration_text,
        media_type="video" if has_video else ("image" if has_image else "audio"),
        formats=formats,
        download_capability=DownloadCapability.AVAILABLE,
        limitation_reason=limitation_reason,
        authorized_alternative_url=webpage_url,
        metadata_source=f"yt-dlp ({extractor})",
    )
    _store_cached_inspect(settings.downly_signing_secret, normalized_url, response, settings)
    return response


def _check_control_flags(
    cancel_event: Optional[threading.Event], pause_event: Optional[threading.Event]
) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise DownloadCancelledError()
    if pause_event is not None and pause_event.is_set():
        raise DownloadPausedError()


def _make_progress_hooks(
    progress_callback: Optional[ProgressCallback],
    cancel_event: Optional[threading.Event],
    pause_event: Optional[threading.Event] = None,
) -> tuple[Callable[[dict[str, Any]], None], Callable[[dict[str, Any]], None]]:
    state: dict[str, Any] = {"streams": [], "max_progress": 4}

    def emit(payload: dict[str, Any]) -> None:
        if progress_callback is not None:
            try:
                progress_callback(payload)
            except Exception:  # pragma: no cover - progress updates must never break downloads
                logger.debug("Progress callback raised an error", exc_info=True)

    def progress_hook(data: dict[str, Any]) -> None:
        _check_control_flags(cancel_event, pause_event)
        status = data.get("status")
        info_dict = data.get("info_dict") or {}
        format_id = str(info_dict.get("format_id") or data.get("format_id") or "media")
        requested = info_dict.get("requested_downloads") or []
        total_streams = len(requested) if isinstance(requested, list) and requested else 1
        total_streams = max(1, min(int(total_streams), 4))
        if status == "downloading":
            if format_id not in state["streams"]:
                state["streams"].append(format_id)
            segment = min(state["streams"].index(format_id), total_streams - 1)
            total_bytes = data.get("total_bytes") or data.get("total_bytes_estimate")
            downloaded = data.get("downloaded_bytes") or 0
            ratio = (downloaded / total_bytes) if total_bytes else 0.0
            overall = 8 + int(((segment + min(ratio, 1.0)) / total_streams) * 82)
            overall = max(state["max_progress"], min(overall, 90))
            state["max_progress"] = overall
            emit(
                {
                    "stage": "downloading",
                    "progress": overall,
                    "status_text": f"Downloading media from {PLATFORM_LABELS.get(_platform_from_payload(info_dict), 'source')}…",
                    "downloaded_bytes": int(downloaded) if downloaded else None,
                    "total_bytes": int(total_bytes) if total_bytes else None,
                    "speed_bytes_per_sec": data.get("speed"),
                    "eta_seconds": data.get("eta"),
                }
            )
        elif status == "finished":
            overall = max(state["max_progress"], 90)
            state["max_progress"] = overall
            emit(
                {
                    "stage": "processing",
                    "progress": overall,
                    "status_text": "Finalizing downloaded file…",
                    "downloaded_bytes": data.get("downloaded_bytes"),
                    "total_bytes": data.get("total_bytes") or data.get("total_bytes_estimate"),
                    "speed_bytes_per_sec": None,
                    "eta_seconds": None,
                }
            )

    def postprocessor_hook(data: dict[str, Any]) -> None:
        _check_control_flags(cancel_event, pause_event)
        status = data.get("status")
        pp = str(data.get("postprocessor") or "")
        if status == "started":
            emit(
                {
                    "stage": "processing",
                    "progress": max(state["max_progress"], 92),
                    "status_text": "Converting media with FFmpeg…",
                }
            )
        elif status == "finished":
            emit(
                {
                    "stage": "processing",
                    "progress": max(state["max_progress"], 98),
                    "status_text": "Finalizing media file…",
                }
            )

    return progress_hook, postprocessor_hook


def _platform_from_payload(info_dict: dict[str, Any]) -> Optional[PlatformName]:
    extractor = str(info_dict.get("extractor_key") or info_dict.get("extractor") or "").lower()
    if "youtube" in extractor:
        return PlatformName.YOUTUBE
    if "instagram" in extractor:
        return PlatformName.INSTAGRAM
    if "pinterest" in extractor:
        return PlatformName.PINTEREST
    if "facebook" in extractor:
        return PlatformName.FACEBOOK
    if "tiktok" in extractor:
        return PlatformName.TIKTOK
    return None


class _InvalidMediaError(DownlyError):
    """The downloaded file failed validation (corrupt or player-incompatible).

    Raised instead of delivering a file VLC cannot open; the caller retries
    once with a single-file progressive format before surfacing an error.
    """

    def __init__(self, detail: str) -> None:
        super().__init__(
            "The downloaded file was corrupt or incompatible with media players.",
            code="invalid_media_file",
            status_code=502,
            detail=detail,
        )


def _run_subprocess(executable: str, args: list[str], timeout: int = 600):
    """Run a bundled CLI tool safely from the windowed packaged app.

    stdin must be DEVNULL and no console window may be created: inheriting
    the invalid stdin handle of a --windowed PyInstaller process makes
    subprocess calls fail on Windows, which previously let validation
    silently pass broken files through.
    """
    import subprocess

    kwargs: dict[str, Any] = {
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "timeout": timeout,
        "stdin": subprocess.DEVNULL,
    }
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run([executable, *args], **kwargs)


def _run_ffmpeg(ffmpeg_path: str, args: list[str], timeout: int = 600):
    return _run_subprocess(ffmpeg_path, args, timeout=timeout)


def _run_ffprobe(ffprobe_path: str, args: list[str], timeout: int = 120):
    return _run_subprocess(ffprobe_path, args, timeout=timeout)


def _as_float(value: Any) -> Optional[float]:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if parsed != parsed or parsed in (float("inf"), float("-inf")):
        return None
    return parsed


def _empty_probe() -> dict[str, Any]:
    return {
        "ok": False,
        "tool": None,
        "video": None,
        "audio": None,
        "pix_fmt": None,
        "profile": None,
        "duration": None,
        "video_duration": None,
        "audio_duration": None,
        "video_start": None,
        "audio_start": None,
        "width": None,
        "height": None,
        "format_name": None,
        "has_video": False,
        "has_audio": False,
    }


def _probe_with_ffprobe(ffprobe_path: str, file_path: Path) -> dict[str, Any]:
    """Probe container and streams with FFprobe's JSON output."""
    probe = _empty_probe()
    probe["tool"] = "ffprobe"
    try:
        result = _run_ffprobe(
            ffprobe_path,
            ["-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(file_path)],
            timeout=120,
        )
    except Exception as exc:
        logger.warning("FFprobe could not run for %s: %s", file_path.name, exc)
        return probe
    if result.returncode != 0 or not (result.stdout or "").strip():
        logger.warning(
            "FFprobe could not read %s: %s",
            file_path.name,
            _sanitize_error_message((result.stderr or "").strip()[-300:]),
        )
        return probe
    try:
        data = json.loads(result.stdout)
    except ValueError as exc:
        logger.warning("FFprobe returned invalid JSON for %s: %s", file_path.name, exc)
        return probe
    streams = data.get("streams") if isinstance(data, dict) else None
    fmt = data.get("format") if isinstance(data, dict) else None
    streams = streams if isinstance(streams, list) else []
    fmt = fmt if isinstance(fmt, dict) else {}
    fmt_duration = _as_float(fmt.get("duration"))
    probe["duration"] = fmt_duration
    probe["format_name"] = str(fmt.get("format_name") or "").lower() or None
    for stream in streams:
        if not isinstance(stream, dict):
            continue
        codec_type = stream.get("codec_type")
        disposition = stream.get("disposition") if isinstance(stream.get("disposition"), dict) else {}
        if codec_type == "video" and not disposition.get("attached_pic"):
            probe["has_video"] = True
            probe["video"] = str(stream.get("codec_name") or "").lower() or None
            probe["pix_fmt"] = str(stream.get("pix_fmt") or "").lower() or None
            probe["profile"] = str(stream.get("profile") or "") or None
            probe["width"] = stream.get("width") if isinstance(stream.get("width"), int) else None
            probe["height"] = stream.get("height") if isinstance(stream.get("height"), int) else None
            probe["video_duration"] = _as_float(stream.get("duration")) or fmt_duration
            probe["video_start"] = _as_float(stream.get("start_time"))
        elif codec_type == "audio" and not probe["has_audio"]:
            probe["has_audio"] = True
            probe["audio"] = str(stream.get("codec_name") or "").lower() or None
            probe["audio_duration"] = _as_float(stream.get("duration")) or fmt_duration
            probe["audio_start"] = _as_float(stream.get("start_time"))
    probe["ok"] = bool(probe["has_video"] or probe["has_audio"])
    if not probe["ok"]:
        logger.warning(
            "FFprobe found no media streams in %s: %s",
            file_path.name,
            _sanitize_error_message((result.stderr or "").strip()[-300:]),
        )
    return probe


_FFMPEG_PIX_FMT_RE = re.compile(r"Video: \w+.*?,\s*([a-z0-9_]+)(?:\(|,|\s|$)")


def _probe_with_ffmpeg(ffmpeg_path: str, file_path: Path) -> dict[str, Any]:
    """Fallback probe for development hosts where ffprobe is not installed."""
    probe = _empty_probe()
    probe["tool"] = "ffmpeg"
    try:
        result = _run_ffmpeg(ffmpeg_path, ["-hide_banner", "-i", str(file_path)], timeout=60)
    except Exception as exc:
        logger.warning("FFmpeg probe could not run for %s: %s", file_path.name, exc)
        return probe
    output = (result.stderr or "") + (result.stdout or "")
    fmt_match = re.search(r"Input #0, ([^ ]+?),? from", output)
    if fmt_match:
        probe["format_name"] = fmt_match.group(1).strip(",").lower() or None
    duration = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", output)
    if duration:
        probe["duration"] = (
            int(duration.group(1)) * 3600 + int(duration.group(2)) * 60 + float(duration.group(3))
        )
    for line in output.splitlines():
        if "Stream #" not in line:
            continue
        video = re.search(r"Stream #\d+:\d+.*?: Video: (\w+)(.*)", line)
        if video and "attached pic" not in line:
            probe["has_video"] = True
            probe["video"] = video.group(1).lower()
            pix = _FFMPEG_PIX_FMT_RE.search(line)
            if pix:
                probe["pix_fmt"] = pix.group(1).lower()
            continue
        audio = re.search(r"Stream #\d+:\d+.*?: Audio: (\w+)", line)
        if audio and not probe["has_audio"]:
            probe["has_audio"] = True
            probe["audio"] = audio.group(1).lower()
    probe["ok"] = bool(probe["has_video"] or probe["has_audio"])
    if not probe["ok"]:
        logger.warning(
            "FFmpeg probe found no media streams in %s: %s",
            file_path.name,
            _sanitize_error_message(output[-300:]),
        )
    return probe


def _probe_file(
    ffmpeg_path: Optional[str], ffprobe_path: Optional[str], file_path: Path
) -> dict[str, Any]:
    """Probe with FFprobe when available; fall back to parsing FFmpeg's banner."""
    if ffprobe_path and Path(ffprobe_path).is_file():
        probe = _probe_with_ffprobe(ffprobe_path, file_path)
        if probe["ok"]:
            return probe
    if ffmpeg_path and Path(ffmpeg_path).is_file():
        return _probe_with_ffmpeg(ffmpeg_path, file_path)
    return _empty_probe()


def _probe_media(tool_path: Optional[str], file_path: Path) -> dict[str, Any]:
    """Probe a file with an FFprobe or FFmpeg executable path (test helper)."""
    if not tool_path or not Path(tool_path).is_file():
        return _empty_probe()
    tool_name = Path(tool_path).name.lower()
    if "ffprobe" in tool_name:
        return _probe_with_ffprobe(tool_path, file_path)
    if "ffmpeg" in tool_name:
        return _probe_file(tool_path, _sibling_probe_candidate(tool_path), file_path)
    return _empty_probe()


def _probe_codecs(ffmpeg_path: Optional[str], file_path: Path) -> tuple[Optional[str], Optional[str]]:
    probe = _probe_file(ffmpeg_path, _sibling_probe_candidate(ffmpeg_path), file_path)
    return probe["video"], probe["audio"]


def _decode_timeout(duration: Optional[float]) -> int:
    if not duration or duration <= 0:
        return 300
    return int(min(1800, max(180, duration * 2.5 + 120)))


def _decode_check(
    ffmpeg_path: str,
    file_path: Path,
    seconds: Optional[int] = None,
    timeout: Optional[int] = None,
) -> bool:
    """Decode the whole file (or the first ``seconds``) to catch truncation/corruption.

    FFmpeg is run with ``-xerror`` and its stderr must stay empty: a header
    that parses in FFprobe is not proof that the body decodes cleanly.
    """
    args = ["-v", "error", "-xerror", "-nostdin", "-i", str(file_path)]
    if seconds is not None:
        args += ["-t", str(seconds)]
    args += ["-map", "0:v:0?", "-map", "0:a:0?", "-f", "null", "-"]
    try:
        result = _run_ffmpeg(ffmpeg_path, args, timeout=timeout or 300)
    except Exception as exc:
        logger.warning("FFmpeg decode check could not run for %s: %s", file_path.name, exc)
        return False
    stderr = (result.stderr or "").strip()
    if result.returncode != 0 or stderr:
        logger.warning(
            "Decode check failed for %s (rc=%s): %s",
            file_path.name,
            result.returncode,
            _sanitize_error_message(stderr[-300:]),
        )
        return False
    return True


def _remux(
    ffmpeg_path: str,
    source: Path,
    destination: Path,
    extra: list[str],
    timeout: int = 1800,
) -> bool:
    destination.unlink(missing_ok=True)
    try:
        result = _run_ffmpeg(
            ffmpeg_path,
            [
                "-y", "-v", "error", "-nostdin", "-i", str(source),
                "-map", "0:v:0?", "-map", "0:a:0?", "-c", "copy",
                "-max_muxing_queue_size", "2048", *extra, str(destination),
            ],
            timeout=timeout,
        )
    except Exception as exc:
        logger.warning("FFmpeg remux %s -> %s failed to run: %s", source.name, destination.name, exc)
        return False
    if result.returncode != 0:
        logger.warning(
            "FFmpeg remux %s -> %s failed: %s",
            source.name,
            destination.name,
            _sanitize_error_message((result.stderr or "")[-300:]),
        )
        return False
    return destination.is_file() and destination.stat().st_size > 0


def _encode_media(
    ffmpeg_path: str,
    source: Path,
    destination: Path,
    extra: list[str],
    timeout: int = 3600,
) -> bool:
    """Transcode/remux into a new validated output without touching the source."""
    destination.unlink(missing_ok=True)
    try:
        result = _run_ffmpeg(
            ffmpeg_path,
            [
                "-y", "-v", "error", "-nostdin", "-i", str(source),
                "-map", "0:v:0", "-map", "0:a:0?", "-max_muxing_queue_size", "2048",
                *extra, str(destination),
            ],
            timeout=timeout,
        )
    except Exception as exc:
        logger.warning("FFmpeg encode %s -> %s failed to run: %s", source.name, destination.name, exc)
        destination.unlink(missing_ok=True)
        return False
    if result.returncode != 0:
        logger.warning(
            "FFmpeg encode %s -> %s failed: %s",
            source.name,
            destination.name,
            _sanitize_error_message((result.stderr or "")[-300:]),
        )
        destination.unlink(missing_ok=True)
        return False
    return destination.is_file() and destination.stat().st_size > 0


_MP4_CONTAINER_TOKENS = frozenset({"mp4", "mov", "m4a", "m4v", "3gp", "3g2", "mj2", "ismv"})


def _container_is_mp4(probe: dict[str, Any]) -> bool:
    tokens = {
        token.strip()
        for token in str(probe.get("format_name") or "").lower().split(",")
        if token.strip()
    }
    return "mp4" in tokens


def _av_sync_problem(probe: dict[str, Any]) -> Optional[str]:
    """Detect real audio/video duration or timestamp-offset mismatches."""
    if not (probe.get("has_video") and probe.get("has_audio")):
        return None
    video_start = probe.get("video_start")
    audio_start = probe.get("audio_start")
    if isinstance(video_start, (int, float)) and isinstance(audio_start, (int, float)):
        if abs(float(video_start) - float(audio_start)) > 0.75:
            return f"audio/video start offset mismatch ({video_start:.2f}s vs {audio_start:.2f}s)"
    fmt_duration = probe.get("duration")
    video_duration = probe.get("video_duration") or fmt_duration
    audio_duration = probe.get("audio_duration") or fmt_duration
    if isinstance(video_duration, (int, float)) and isinstance(audio_duration, (int, float)):
        tolerance = min(2.0, max(0.5, 0.03 * max(float(video_duration), float(audio_duration))))
        if abs(float(video_duration) - float(audio_duration)) > tolerance:
            return (
                f"audio/video duration mismatch ({float(video_duration):.2f}s vs {float(audio_duration):.2f}s)"
            )
    return None


def _video_compat_problems(probe: dict[str, Any]) -> list[str]:
    """Return everything that blocks VLC-friendly MP4 (H.264/AAC/yuv420p) delivery."""
    problems: list[str] = []
    if not probe.get("has_video") or probe.get("video") is None:
        problems.append("no video stream")
    elif probe.get("video") != "h264":
        problems.append(f"video codec is {probe.get('video')}, expected H.264/AVC")
    pix_fmt = str(probe.get("pix_fmt") or "").lower()
    if probe.get("has_video") and pix_fmt != "yuv420p":
        problems.append(f"pixel format is {pix_fmt or 'unknown'}, expected yuv420p")
    audio = probe.get("audio")
    if audio is not None and audio != "aac":
        problems.append(f"audio codec is {audio}, expected AAC")
    if not _container_is_mp4(probe):
        problems.append(f"container is {probe.get('format_name') or 'unknown'}, expected MP4")
    sync_problem = _av_sync_problem(probe)
    if sync_problem:
        problems.append(sync_problem)
    return problems


def _validate_image_file(file_path: Path, ext: str) -> None:
    try:
        with file_path.open("rb") as handle:
            header = handle.read(16)
    except OSError as exc:
        raise _InvalidMediaError("The downloaded image could not be read.") from exc
    kind = ext.lower()
    valid = True
    if kind in ("jpg", "jpeg"):
        valid = header.startswith(b"\xff\xd8\xff")
    elif kind == "png":
        valid = header.startswith(b"\x89PNG\r\n\x1a\n")
    elif kind == "gif":
        valid = header.startswith((b"GIF87a", b"GIF89a"))
    elif kind == "webp":
        valid = len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP"
    elif kind == "avif":
        valid = (
            len(header) >= 12
            and header[4:8] == b"ftyp"
            and header[8:12] in (b"avif", b"avis", b"mif1", b"msf1")
        )
    if not valid:
        raise _InvalidMediaError("The downloaded image file is corrupt or not a real image.")


def _validate_and_finalize(
    ffmpeg_path: Optional[str],
    file_path: Path,
    ext: str,
    ffprobe_path: Optional[str] = None,
) -> Path:
    """Validate the downloaded file before it is delivered to the user.

    A file that VLC cannot open must never be reported as a successful
    download. Video output must be a real MP4 container with H.264/AVC
    video, AAC audio (when present), yuv420p pixels, sane A/V sync and a
    full decode pass. FFmpeg remuxes losslessly when only the container or
    audio codec differs, and transcodes only when the video itself is not
    compatible. Converted output is always validated in a temporary file
    before the source is replaced, so a failed conversion never destroys
    the only copy. MP3 output is probed and fully decoded before delivery.
    """
    if not file_path.is_file() or file_path.stat().st_size <= 0:
        raise _InvalidMediaError("The downloaded file is missing or empty.")
    if ext in IMAGE_EXTENSIONS:
        _validate_image_file(file_path, ext)
        return file_path

    if ffmpeg_path and not Path(ffmpeg_path).is_file():
        logger.warning("Configured FFmpeg does not exist: %s", ffmpeg_path)
        ffmpeg_path = None
    if ffprobe_path and not Path(ffprobe_path).is_file():
        ffprobe_path = None
    if ffmpeg_path and not ffprobe_path:
        ffprobe_path = _sibling_probe_candidate(ffmpeg_path)
    if ffprobe_path is None:
        env_probe = os.environ.get("FFPROBE_PATH")
        if env_probe and Path(env_probe).is_file():
            ffprobe_path = env_probe

    if not ffmpeg_path:
        # No FFmpeg (development only; packaged builds bundle it): the selector
        # already forced a single-file H.264/AAC MP4. Only a container magic
        # check is possible, so never claim validation beyond that.
        if ext == "mp4":
            with file_path.open("rb") as handle:
                header = handle.read(12)
            if len(header) < 12 or header[4:8] not in (b"ftyp", b"styp", b"moov", b"mdat", b"free"):
                raise _InvalidMediaError("The downloaded file is not a valid MP4 file.")
        logger.warning(
            "FFmpeg unavailable; delivered %s with file-signature check only.", file_path.name
        )
        return file_path

    probe = _probe_file(ffmpeg_path, ffprobe_path, file_path)
    logger.info(
        "Validating %s: tool=%s container=%s video=%s pix_fmt=%s audio=%s duration=%s size=%s",
        file_path.name,
        probe.get("tool"),
        probe.get("format_name"),
        probe["video"],
        probe.get("pix_fmt"),
        probe["audio"],
        probe["duration"],
        file_path.stat().st_size,
    )
    if not probe["ok"]:
        raise _InvalidMediaError("FFprobe could not read any media streams from the downloaded file.")
    if probe["duration"] is not None and probe["duration"] <= 0:
        raise _InvalidMediaError("The downloaded media has zero duration.")

    if ext == "mp3":
        return _finalize_mp3(ffmpeg_path, ffprobe_path, file_path, probe)
    return _finalize_video(ffmpeg_path, ffprobe_path, file_path, probe)


def _finalize_mp3(
    ffmpeg_path: str,
    ffprobe_path: Optional[str],
    file_path: Path,
    probe: dict[str, Any],
) -> Path:
    if probe.get("audio") is None:
        raise _InvalidMediaError("The downloaded file contains no audio stream for MP3.")
    timeout = _decode_timeout(probe.get("duration"))
    already_mp3 = probe.get("audio") == "mp3" and "mp3" in str(probe.get("format_name") or "").lower()
    if already_mp3:
        if not _decode_check(ffmpeg_path, file_path, timeout=timeout):
            raise _InvalidMediaError("The downloaded MP3 failed the decode check.")
        return file_path

    converted = file_path.with_name(file_path.stem + ".converted.mp3")
    converted.unlink(missing_ok=True)
    ok = False
    try:
        result = _run_ffmpeg(
            ffmpeg_path,
            [
                "-y", "-v", "error", "-nostdin", "-i", str(file_path),
                "-vn", "-map", "0:a:0", "-c:a", "libmp3lame", "-b:a", "192k",
                "-id3v2_version", "3", str(converted),
            ],
            timeout=1800,
        )
        ok = result.returncode == 0
        if not ok:
            logger.warning(
                "MP3 conversion failed for %s: %s",
                file_path.name,
                _sanitize_error_message((result.stderr or "")[-300:]),
            )
    except Exception as exc:
        logger.warning("MP3 conversion could not run for %s: %s", file_path.name, exc)
        ok = False
    if not ok or not converted.is_file() or converted.stat().st_size <= 0:
        converted.unlink(missing_ok=True)
        raise _InvalidMediaError("The downloaded audio could not be converted to MP3.")
    out_probe = _probe_file(ffmpeg_path, ffprobe_path, converted)
    mp3_ok = (
        out_probe.get("ok")
        and out_probe.get("audio") == "mp3"
        and "mp3" in str(out_probe.get("format_name") or "").lower()
        and (out_probe.get("duration") or 0) > 0
        and _decode_check(ffmpeg_path, converted, timeout=_decode_timeout(out_probe.get("duration")))
    )
    if not mp3_ok:
        converted.unlink(missing_ok=True)
        raise _InvalidMediaError("The converted MP3 failed validation.")
    final_path = file_path.with_suffix(".mp3")
    if final_path.resolve() == file_path.resolve():
        os.replace(converted, file_path)
    else:
        os.replace(converted, final_path)
        file_path.unlink(missing_ok=True)
    logger.info("Converted %s to a validated MP3.", file_path.name)
    return final_path


def _finalize_video(
    ffmpeg_path: str,
    ffprobe_path: Optional[str],
    file_path: Path,
    probe: dict[str, Any],
) -> Path:
    if not probe.get("has_video") or probe.get("video") is None:
        raise _InvalidMediaError("The downloaded file contains no video stream.")
    if probe["duration"] is not None and probe["duration"] <= 0:
        raise _InvalidMediaError("The downloaded media has zero duration.")

    timeout = _decode_timeout(probe.get("duration"))
    suffix = file_path.suffix.lower()
    problems = _video_compat_problems(probe)
    if not problems and suffix in (".mp4", ".m4v", ".mov"):
        # Already H.264/AAC/yuv420p in an MP4-family container: full decode,
        # then lossless faststart remux so the moov atom is at the front.
        if not _decode_check(ffmpeg_path, file_path, timeout=timeout):
            raise _InvalidMediaError("The downloaded video failed the decode check (corrupt or truncated).")
        final_path = file_path.with_suffix(".mp4") if suffix != ".mp4" else file_path
        faststart_tmp = file_path.with_name(file_path.stem + ".faststart.mp4")
        if _remux(ffmpeg_path, file_path, faststart_tmp, ["-movflags", "+faststart"]):
            fast_probe = _probe_file(ffmpeg_path, ffprobe_path, faststart_tmp)
            if not _video_compat_problems(fast_probe) and _decode_check(
                ffmpeg_path, faststart_tmp, timeout=_decode_timeout(fast_probe.get("duration"))
            ):
                if final_path.resolve() == file_path.resolve():
                    os.replace(faststart_tmp, file_path)
                else:
                    os.replace(faststart_tmp, final_path)
                    file_path.unlink(missing_ok=True)
                logger.info("Validated %s with faststart MP4 remux.", final_path.name)
                return final_path
            faststart_tmp.unlink(missing_ok=True)
        else:
            faststart_tmp.unlink(missing_ok=True)
        if final_path.resolve() != file_path.resolve():
            raise _InvalidMediaError("The MP4 faststart remux failed for the downloaded video.")
        # Source itself already passed probe + full decode; a failed optional
        # rewrite alone must not fail the download when it is already .mp4.
        logger.warning("Faststart remux failed for %s; delivering validated original.", file_path.name)
        return file_path

    # Wrong container/codecs: remux when only container/audio differs, transcode
    # video only when it is not H.264/yuv420p. Output is validated before swap.
    video_ok = probe.get("video") == "h264" and str(probe.get("pix_fmt") or "").lower() == "yuv420p"
    audio = probe.get("audio")
    audio_ok = audio in (None, "aac")
    if video_ok and audio_ok:
        extra = ["-c", "copy", "-movflags", "+faststart"]
        mode = "remuxed"
    elif video_ok:
        extra = ["-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart"]
        mode = "remuxed video with AAC audio"
    else:
        extra = [
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-pix_fmt", "yuv420p", "-profile:v", "high",
        ]
        if audio is None:
            extra += ["-an"]
        elif audio == "aac":
            extra += ["-c:a", "copy"]
        else:
            extra += ["-c:a", "aac", "-b:a", "192k"]
        extra += ["-movflags", "+faststart"]
        mode = "transcoded"

    converted = file_path.with_name(file_path.stem + ".compat.mp4")
    converted.unlink(missing_ok=True)
    if not _encode_media(ffmpeg_path, file_path, converted, extra):
        converted.unlink(missing_ok=True)
        raise _InvalidMediaError(
            f"The downloaded media ({probe.get('video')}/{probe.get('audio')}, "
            f"{probe.get('format_name')}, {probe.get('pix_fmt')}) could not be converted to H.264/AAC MP4."
        )
    out_probe = _probe_file(ffmpeg_path, ffprobe_path, converted)
    out_problems = _video_compat_problems(out_probe)
    decoded = not out_problems and _decode_check(
        ffmpeg_path, converted, timeout=_decode_timeout(out_probe.get("duration"))
    )
    duration_ok = True
    if probe.get("duration") and out_probe.get("duration"):
        source_duration = float(probe["duration"])
        if abs(source_duration - float(out_probe["duration"])) > max(2.0, 0.05 * source_duration):
            duration_ok = False
    if out_problems or not decoded or not duration_ok:
        converted.unlink(missing_ok=True)
        detail = "; ".join(out_problems) or (
            "output duration does not match source" if not duration_ok else "output failed full decode"
        )
        raise _InvalidMediaError(f"The converted MP4 failed validation: {detail}.")

    final_path = file_path.with_suffix(".mp4")
    if final_path.resolve() == file_path.resolve():
        os.replace(converted, file_path)
    else:
        os.replace(converted, final_path)
        file_path.unlink(missing_ok=True)
    logger.info(
        "Validated %s (%s/%s/%s -> MP4 H.264/AAC yuv420p, %s).",
        final_path.name,
        probe.get("video"),
        probe.get("audio"),
        probe.get("pix_fmt"),
        mode,
    )
    return final_path


def _ensure_playable_container(
    ffmpeg_path: Optional[str], file_path: Path, ext: str, ffprobe_path: Optional[str] = None
) -> Path:
    """Backward-compatible wrapper around _validate_and_finalize."""
    if ffprobe_path is None:
        # Keep the historical 3-argument call shape (tests and callers stub it).
        return _validate_and_finalize(ffmpeg_path, file_path, ext)
    return _validate_and_finalize(ffmpeg_path, file_path, ext, ffprobe_path)


def _perform_download_once(
    payload: dict[str, Any],
    settings: Settings,
    *,
    progress_callback: Optional[ProgressCallback] = None,
    cancel_event: Optional[threading.Event] = None,
    pause_event: Optional[threading.Event] = None,
    work_dir: Optional[str] = None,
) -> tuple[str, str, str]:
    target, selector, ext = validate_download_payload(payload)
    url = target.sanitized_url.normalized
    if int(payload.get("exp", 0)) < int(time.time()):
        raise DownlyError("Download link expired. Inspect the URL again.", code="download_token_expired", status_code=410)

    ffmpeg_path = resolve_ffmpeg_path(settings)
    ffprobe_path = resolve_ffprobe_path(settings) if ffmpeg_path else None
    if ext == "mp3" and not ffmpeg_path:
        raise DownlyError(
            "FFmpeg is required for MP3 conversion on the server.",
            code="ffmpeg_missing",
            status_code=503,
            detail="Install FFmpeg on the backend host (and expose it on PATH or set FFMPEG_LOCATION), then restart the backend.",
        )
    if ext == "mp4" and not ffmpeg_path:
        # Safety net for tokens issued on a host that had FFmpeg: only single-file streams work.
        if selector in (BEST_SELECTOR, LEGACY_BEST_SELECTOR):
            selector = PROGRESSIVE_BEST_SELECTOR
        else:
            height_match = _HEIGHT_SELECTOR_RE.match(selector)
            if height_match:
                height = height_match.group(1)
                selector = f"best[height<={height}][ext=mp4][vcodec^=avc1][acodec^=mp4a]"

    YoutubeDL = _youtube_dl_class()
    if work_dir:
        # Resuming a paused job: keep yt-dlp's .part/.ytdl files, drop anything
        # else left over from the interrupted attempt (partial merges/thumbnails).
        temp_dir = Path(work_dir)
        temp_dir.mkdir(parents=True, exist_ok=True)
        for stale in temp_dir.iterdir():
            if stale.is_file() and not stale.name.endswith((".part", ".ytdl")):
                try:
                    stale.unlink()
                except OSError:
                    pass
    else:
        temp_dir = Path(tempfile.mkdtemp(prefix="downly_job_"))
    _check_control_flags(cancel_event, pause_event)
    output_template = str(temp_dir / "media.%(ext)s")
    options = _base_options(settings)
    progress_hook, postprocessor_hook = _make_progress_hooks(progress_callback, cancel_event, pause_event)
    options.update(
        {
            "format": selector,
            "outtmpl": output_template,
            "overwrites": True,
            "progress_hooks": [progress_hook],
            "postprocessor_hooks": [postprocessor_hook],
        }
    )
    if ext == "mp4":
        options["merge_output_format"] = "mp4"
    if ext == "mp3":
        options["postprocessors"] = [
            {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}
        ]

    cached_info = _get_cached_info(str(payload.get("cache_id") or ""))
    if progress_callback is not None:
        try:
            progress_callback(
                {
                    "stage": "starting",
                    "progress": 8 if cached_info is not None else 4,
                    "status_text": (
                        "Preparing media download…"
                        if cached_info is not None
                        else "Extracting media information…"
                    ),
                }
            )
        except Exception:
            logger.debug("Progress callback raised an error", exc_info=True)
    try:
        downloaded = False
        if cached_info is not None:
            try:
                with YoutubeDL(options) as ydl:
                    if hasattr(ydl, "process_ie_result"):
                        ydl.process_ie_result(_prepare_cached_info(cached_info), download=True)
                    else:
                        ydl.download([url])
                downloaded = True
            except DownloadCancelledError:
                raise
            except DownloadPausedError:
                raise
            except Exception as cached_exc:
                if cancel_event is not None and cancel_event.is_set():
                    raise DownloadCancelledError() from cached_exc
                if pause_event is not None and pause_event.is_set():
                    raise DownloadPausedError(str(temp_dir)) from cached_exc
                logger.info(
                    "Cached extraction download failed (%s); re-extracting fresh.",
                    _sanitize_error_message(str(cached_exc)),
                )
                # Remove any partial files before falling back to a fresh extraction.
                for stale in Path(temp_dir).glob("*"):
                    try:
                        if stale.is_file():
                            stale.unlink()
                    except OSError:
                        pass
        if not downloaded:
            if progress_callback is not None and cached_info is not None:
                try:
                    progress_callback(
                        {"stage": "starting", "progress": 6, "status_text": "Re-extracting media information…"}
                    )
                except Exception:
                    logger.debug("Progress callback raised an error", exc_info=True)
            fresh_attempts: list[dict[str, Any]] = []
            if _is_youtube_url(url):
                # Same fast client preference as inspection so a cache miss does not
                # fall back to yt-dlp's slow multi-client extraction.
                fast_options = dict(options)
                fast_options["extractor_args"] = {"youtube": {"player_client": ["visionos"]}}
                fresh_attempts.append(fast_options)
            fresh_attempts.append(options)
            fresh_error: Optional[Exception] = None
            for attempt_index, attempt_options in enumerate(fresh_attempts):
                try:
                    with YoutubeDL(attempt_options) as ydl:
                        ydl.download([url])
                    fresh_error = None
                    break
                except Exception as fresh_exc:
                    fresh_message = str(fresh_exc).lower()
                    if isinstance(fresh_exc, DownloadCancelledError) or (
                        cancel_event is not None and cancel_event.is_set()
                    ) or "cancelled" in fresh_message or "canceled" in fresh_message:
                        raise DownloadCancelledError() from fresh_exc
                    if isinstance(fresh_exc, DownloadPausedError) or (
                        pause_event is not None and pause_event.is_set()
                    ):
                        raise DownloadPausedError(str(temp_dir)) from fresh_exc
                    fresh_error = fresh_exc
                    if _is_definitive_unavailable(fresh_message):
                        break
                    if attempt_index + 1 < len(fresh_attempts):
                        logger.info(
                            "Fast YouTube download attempt failed (%s); retrying with default clients.",
                            _sanitize_error_message(str(fresh_exc)),
                        )
                    # Remove any partial files before the next attempt.
                    for stale in Path(temp_dir).glob("*"):
                        try:
                            if stale.is_file():
                                stale.unlink()
                        except OSError:
                            pass
            if fresh_error is not None:
                raise fresh_error
        if cancel_event is not None and cancel_event.is_set():
            raise DownloadCancelledError()
        if pause_event is not None and pause_event.is_set():
            raise DownloadPausedError(str(temp_dir))
        suffixes = (f".{ext}",) if ext in IMAGE_EXTENSIONS or ext == "mp3" else (".mp4", ".mkv", ".webm", ".mov", ".m4v")
        candidates = [
            p
            for p in Path(temp_dir).glob("*")
            if p.is_file()
            and p.suffix.lower() in suffixes
            # Never deliver an unmerged yt-dlp fragment (media.f137.mp4) or a
            # partial download: those are exactly the files players refuse.
            and not re.search(r"\.f\d+\.", p.name)
            and not p.name.endswith(".part")
        ]
        if not candidates:
            raise MediaUnavailableError("The extractor completed but did not produce a media file.", status_code=502)
        merged = [p for p in candidates if p.stem == "media"]
        file_path = max(merged or candidates, key=lambda p: p.stat().st_size)
        if file_path.stat().st_size <= 0:
            raise MediaUnavailableError("The downloaded media file is empty.", status_code=502)
        if file_path.stat().st_size > settings.max_download_bytes:
            raise DownlyError(
                "Media file exceeds the server's maximum download size limit.",
                code="file_too_large",
                status_code=413,
            )
        if cancel_event is not None and cancel_event.is_set():
            raise DownloadCancelledError()
        file_path = _ensure_playable_container(ffmpeg_path, file_path, ext)
        if cancel_event is not None and cancel_event.is_set():
            shutil.rmtree(temp_dir, ignore_errors=True)
            raise DownloadCancelledError()
        final_name = sanitize_filename(str(payload.get("title") or "downly_media"), file_path.suffix.lstrip("."))
        mime = MIME_BY_EXTENSION.get(file_path.suffix.lower(), "application/octet-stream")
        return str(file_path), final_name, mime
    except DownloadPausedError as exc:
        # Preserve .part/.ytdl files: the job manager keeps work_dir so the
        # user can resume where the transfer stopped.
        raise DownloadPausedError(exc.work_dir or str(temp_dir)) from exc
    except DownloadCancelledError:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise
    except DownlyError:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise
    except Exception as exc:
        if cancel_event is not None and cancel_event.is_set():
            shutil.rmtree(temp_dir, ignore_errors=True)
            raise DownloadCancelledError() from exc
        if pause_event is not None and pause_event.is_set():
            raise DownloadPausedError(str(temp_dir)) from exc
        shutil.rmtree(temp_dir, ignore_errors=True)
        logger.info("yt-dlp download failed (%s): %s", type(exc).__name__, _sanitize_error_message(str(exc)))
        message = str(exc).lower()
        if isinstance(exc, DownloadCancelledError) or "cancelled" in message or "canceled" in message:
            raise DownloadCancelledError() from exc
        raise _map_extractor_exception(exc) from exc


def _perform_download(
    payload: dict[str, Any],
    settings: Settings,
    *,
    progress_callback: Optional[ProgressCallback] = None,
    cancel_event: Optional[threading.Event] = None,
    pause_event: Optional[threading.Event] = None,
    work_dir: Optional[str] = None,
) -> tuple[str, str, str]:
    """Download, validate, and if the file is unplayable retry once with a
    single-file progressive H.264 format instead of delivering a broken file."""
    try:
        return _perform_download_once(
            payload,
            settings,
            progress_callback=progress_callback,
            cancel_event=cancel_event,
            pause_event=pause_event,
            work_dir=work_dir,
        )
    except _InvalidMediaError as first_error:
        target, selector, ext = validate_download_payload(payload)
        if ext != "mp4":
            raise
        height_match = _HEIGHT_SELECTOR_RE.match(selector)
        if selector in (BEST_SELECTOR, LEGACY_BEST_SELECTOR):
            fallback_selector = PROGRESSIVE_BEST_SELECTOR
        elif height_match:
            fallback_selector = _progressive_video_selector(
                f"height_{height_match.group(1)}", int(height_match.group(1))
            )
        else:
            raise
        if fallback_selector == selector:
            raise
        logger.warning(
            "Downloaded file failed validation (%s); retrying with progressive format.",
            first_error.detail,
        )
        if progress_callback is not None:
            try:
                progress_callback(
                    {
                        "stage": "downloading",
                        "progress": 10,
                        "status_text": "First file was incompatible; downloading a compatible format…",
                    }
                )
            except Exception:
                logger.debug("Progress callback raised an error", exc_info=True)
        retry_payload = dict(payload)
        retry_payload["selector"] = fallback_selector
        try:
            return _perform_download_once(
                retry_payload,
                settings,
                progress_callback=progress_callback,
                cancel_event=cancel_event,
                pause_event=pause_event,
                work_dir=work_dir,
            )
        except _InvalidMediaError as second_error:
            raise DownlyError(
                "The downloaded video could not be made playable in media players.",
                code="invalid_media_file",
                status_code=502,
                detail=(
                    "Both the merged and the single-file format failed validation. "
                    f"First: {first_error.detail} Retry: {second_error.detail} "
                    "Try a lower quality option."
                ),
            ) from second_error


def download_with_ytdlp(token: str, settings: Settings) -> tuple[str, str, str]:
    payload = parse_and_validate_token(token, settings)
    return _perform_download(payload, settings)


def download_from_payload(
    payload: dict[str, Any],
    settings: Settings,
    *,
    progress_callback: Optional[ProgressCallback] = None,
    cancel_event: Optional[threading.Event] = None,
    pause_event: Optional[threading.Event] = None,
    work_dir: Optional[str] = None,
) -> tuple[str, str, str]:
    return _perform_download(
        payload,
        settings,
        progress_callback=progress_callback,
        cancel_event=cancel_event,
        pause_event=pause_event,
        work_dir=work_dir,
    )
