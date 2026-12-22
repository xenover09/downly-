export type PlatformName = "youtube" | "instagram" | "pinterest" | "facebook" | "tiktok";

export type DownloadCapability = "available" | "partial" | "unavailable";

export type DownloaderState =
  | "idle"
  | "url_entered"
  | "platform_detected"
  | "validating"
  | "loading"
  | "media_found"
  | "unsupported_url"
  | "invalid_url"
  | "download_unavailable"
  | "downloading"
  | "download_completed"
  | "network_error"
  | "server_error";

export interface MediaFormatOption {
  id: string;
  label: string;
  format: string;
  quality: string;
  mime_type: string;
  file_size_bytes?: number | null;
  downloadable: boolean;
  download_token?: string | null;
  source_note?: string | null;
}

export interface MediaInspectResponse {
  platform: PlatformName;
  platform_display_name: string;
  original_url: string;
  canonical_url: string;
  media_id?: string | null;
  title: string;
  creator_name?: string | null;
  creator_url?: string | null;
  thumbnail_url?: string | null;
  thumbnail_download_token?: string | null;
  preview_token?: string | null;
  embed_url?: string | null;
  duration_seconds?: number | null;
  duration_formatted?: string | null;
  media_type: string;
  formats: MediaFormatOption[];
  download_capability: DownloadCapability;
  limitation_reason?: string | null;
  authorized_alternative_label: string;
  authorized_alternative_url: string;
  metadata_source: string;
}

export interface PlatformCapabilityInfo {
  platform: PlatformName;
  display_name: string;
  supported_domains: string[];
  official_api_configured: boolean;
  capability_summary: string;
  limitations: string;
}

export interface ApiErrorPayload {
  code: string;
  message: string;
  detail?: string | null;
  platform?: string | null;
  request_id?: string | null;
}

export type DownloadJobState =
  | "queued"
  | "running"
  | "paused"
  | "completed"
  | "failed"
  | "cancelled";

export interface DownloadJobError {
  code: string;
  message: string;
  detail?: string | null;
}

export interface DownloadJobStatus {
  job_id: string;
  status: DownloadJobState;
  stage: string;
  progress: number;
  status_text: string;
  filename?: string | null;
  mime_type?: string | null;
  file_size_bytes?: number | null;
  downloaded_bytes?: number | null;
  total_bytes?: number | null;
  speed_bytes_per_sec?: number | null;
  eta_seconds?: number | null;
  error?: DownloadJobError | null;
  created_at: number;
  updated_at: number;
  expires_at: number;
  download_url?: string | null;
}

export interface DownloadProgressInfo {
  percent: number | null;
  stage: string;
  statusText: string;
  downloadedBytes?: number | null;
  totalBytes?: number | null;
  speedBytesPerSec?: number | null;
  etaSeconds?: number | null;
}

export interface DownloadErrorInfo {
  code: string;
  message: string;
  detail?: string | null;
}

export interface ToastMessage {
  id: string;
  type: "success" | "error" | "info";
  title: string;
  description?: string;
}

export type DefaultFormatPreference = "best" | "audio" | "smallest";

/** A file saved in the local DOWNLY Downloads folder (desktop library). */
export interface LibraryEntry {
  id: string;
  filename: string;
  title: string;
  platform: string;
  mime_type: string;
  size_bytes: number;
  saved_at: number;
  path: string;
}

export interface LibraryListResponse {
  downloads_dir: string;
  entries: LibraryEntry[];
  total_bytes?: number;
  /** Present on folder-change responses: whether a folder was chosen. */
  selected?: boolean;
  /** Present on folder-change responses: whether the folder actually changed. */
  changed?: boolean;
}

/** Local library summary (rendered inside Settings). */
export interface LocalLibrarySummary {
  downloadsDir: string;
  fileCount: number;
  totalBytes: number;
  latestFilename: string | null;
}
