"""Pydantic schemas for DOWNLY API requests and responses."""

from __future__ import annotations

from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field


class PlatformName(str, Enum):
    YOUTUBE = "youtube"
    INSTAGRAM = "instagram"
    PINTEREST = "pinterest"
    FACEBOOK = "facebook"
    TIKTOK = "tiktok"


class DownloadCapability(str, Enum):
    AVAILABLE = "available"
    PARTIAL = "partial"
    UNAVAILABLE = "unavailable"


class MediaFormatOption(BaseModel):
    """Represents a single verified media format/quality option."""

    id: str
    label: str
    format: str
    quality: str
    mime_type: str
    file_size_bytes: Optional[int] = None
    downloadable: bool = False
    download_token: Optional[str] = None
    source_note: Optional[str] = None


class MediaInspectRequest(BaseModel):
    """Request payload for inspecting a supported social media URL."""

    url: str = Field(..., min_length=1, max_length=2048)


class MediaInspectResponse(BaseModel):
    """Structured metadata and authorized format options for a media URL."""

    platform: PlatformName
    platform_display_name: str
    original_url: str
    canonical_url: str
    media_id: Optional[str] = None
    title: str
    creator_name: Optional[str] = None
    creator_url: Optional[str] = None
    thumbnail_url: Optional[str] = None
    thumbnail_download_token: Optional[str] = None
    preview_token: Optional[str] = None
    embed_url: Optional[str] = None
    duration_seconds: Optional[int] = None
    duration_formatted: Optional[str] = None
    media_type: str = "video"
    formats: List[MediaFormatOption] = Field(default_factory=list)
    download_capability: DownloadCapability
    limitation_reason: Optional[str] = None
    authorized_alternative_label: str = "Open Original Media"
    authorized_alternative_url: str
    metadata_source: str


class PlatformCapabilityInfo(BaseModel):
    platform: PlatformName
    display_name: str
    supported_domains: List[str]
    official_api_configured: bool
    capability_summary: str
    limitations: str


class PlatformsStatusResponse(BaseModel):
    platforms: List[PlatformCapabilityInfo]


class DownloadJobCreateRequest(BaseModel):
    """Request payload containing a signed engine format token."""

    token: str = Field(..., min_length=10, max_length=8192)


class DownloadJobError(BaseModel):
    code: str
    message: str
    detail: Optional[str] = None


class DownloadJobStatus(BaseModel):
    job_id: str
    status: str
    stage: str
    progress: int = 0
    status_text: str
    filename: Optional[str] = None
    mime_type: Optional[str] = None
    file_size_bytes: Optional[int] = None
    downloaded_bytes: Optional[int] = None
    total_bytes: Optional[int] = None
    speed_bytes_per_sec: Optional[float] = None
    eta_seconds: Optional[float] = None
    error: Optional[DownloadJobError] = None
    created_at: int
    updated_at: int
    expires_at: int
    download_url: Optional[str] = None


class SaveLibraryJobRequest(BaseModel):
    """Optional display metadata sent when saving a completed download to the local library."""

    title: Optional[str] = Field(default=None, max_length=500)
    platform: Optional[str] = Field(default=None, max_length=40)


class SetLibraryFolderRequest(BaseModel):
    """Folder chosen by the user where future downloads should be saved."""

    path: str = Field(min_length=1, max_length=4096)


class ErrorResponse(BaseModel):
    code: str
    message: str
    detail: Optional[str] = None
    platform: Optional[str] = None
    request_id: Optional[str] = None
