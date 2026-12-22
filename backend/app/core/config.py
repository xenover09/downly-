"""Application configuration backed by environment variables."""

from __future__ import annotations

import os
import secrets
from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.version import APP_VERSION


class Settings(BaseSettings):
    """Runtime settings for the DOWNLY backend service."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: str = Field(default="development")
    app_name: str = Field(default="DOWNLY")
    app_version: str = Field(default=APP_VERSION)
    log_level: str = Field(default="INFO")

    # Signing secret for short-lived, stateless download authorization tokens.
    downly_signing_secret: str = Field(default_factory=lambda: secrets.token_hex(32))
    download_token_ttl_seconds: int = Field(default=600, ge=60, le=3600)

    # CORS configuration
    cors_origins: str = Field(default="http://localhost:5173,http://127.0.0.1:5173")

    # Rate limiting & safety limits
    rate_limit_requests: int = Field(default=30, ge=1, le=1000)
    rate_limit_window_seconds: int = Field(default=60, ge=1, le=3600)
    request_timeout_seconds: float = Field(default=12.0, ge=2.0, le=60.0)
    max_request_body_bytes: int = Field(default=16384, ge=1024, le=1048576)
    max_download_size_mb: int = Field(default=200, ge=1, le=8192)
    max_redirects: int = Field(default=5, ge=0, le=10)
    trust_proxy_headers: bool = Field(default=False)

    # Extraction engine, FFmpeg, and background download jobs.
    # Engine routes are opt-in in production (local learning/desktop only) so a
    # public preview deployment never exposes yt-dlp download endpoints.
    enable_engine_api: bool = Field(default=False)
    ffmpeg_location: str = Field(default="")
    ffprobe_location: str = Field(default="")
    max_concurrent_downloads: int = Field(default=3, ge=1, le=8)
    job_ttl_seconds: int = Field(default=900, ge=60, le=7200)
    max_active_jobs: int = Field(default=25, ge=1, le=200)
    # Cache extracted media info so a download job does not repeat yt-dlp extraction.
    info_cache_ttl_seconds: int = Field(default=300, ge=0, le=1800)

    # Optional official platform API credentials
    youtube_api_key: str = Field(default="")
    instagram_access_token: str = Field(default="")
    pinterest_access_token: str = Field(default="")
    facebook_access_token: str = Field(default="")

    # Local desktop library. In the packaged desktop app (desktop_mode=True) completed
    # downloads can be saved into a real folder on the user's PC and managed in-app.
    desktop_mode: bool = Field(default=False)
    downloads_dir: str = Field(default="")
    library_data_dir: str = Field("")

    @field_validator("downly_signing_secret")
    @classmethod
    def ensure_non_empty_secret(cls, value: str) -> str:
        cleaned = (value or "").strip()
        if not cleaned or cleaned == "change-me-to-a-long-random-secret-in-production":
            return secrets.token_hex(32)
        return cleaned

    @property
    def cors_origin_list(self) -> List[str]:
        """Return parsed, deduplicated CORS origins."""
        origins = [item.strip().rstrip("/") for item in self.cors_origins.split(",") if item.strip()]
        return list(dict.fromkeys(origins))

    @property
    def engine_api_enabled(self) -> bool:
        """Engine endpoints are available in dev/test and opt-in in production."""
        return self.app_env != "production" or self.enable_engine_api

    @property
    def max_download_bytes(self) -> int:
        return self.max_download_size_mb * 1024 * 1024

    @property
    def downloads_directory(self) -> Path:
        """Folder where recent desktop downloads are stored on the local PC."""
        configured = self.downloads_dir.strip()
        if configured:
            return Path(configured).expanduser()
        return Path.home() / "Downloads" / "DOWNLY"

    @property
    def library_index_directory(self) -> Path:
        """Folder for the desktop library index (metadata only, never source URLs)."""
        configured = self.library_data_dir.strip()
        if configured:
            return Path(configured).expanduser()
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".downly")
        return Path(base) / self.app_name

    @property
    def desktop_features_allowed(self) -> bool:
        """Local desktop file actions are enabled in the desktop app and local dev only."""
        return self.desktop_mode or self.app_env != "production"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
