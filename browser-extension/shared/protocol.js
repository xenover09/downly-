/* Shared constants, validation helpers and UI formatting for DOWNLY.
 * Loaded as a classic script by the service worker, content scripts, popup,
 * settings page and Node unit tests (via module.exports).
 */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  } else {
    root.DownlyProtocol = api;
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const HOST_NAME = "com.downly.engine";
  const PROTOCOL_VERSION = 1;
  const APP_NAME = "DOWNLY";
  const RELEASES_URL = "https://github.com/xenover09/downly-/releases";
  const HELP_URL = "https://github.com/xenover09/downly-#browser-extension";

  const BUTTON_POSITIONS = Object.freeze([
    "top-right",
    "top-left",
    "bottom-right",
    "bottom-left",
  ]);

  const DEFAULT_SETTINGS = Object.freeze({
    floatingButtonEnabled: true,
    buttonPosition: "top-right",
    autoStartDesktop: true,
  });

  const ACTIVE_STATUSES = Object.freeze(["queued", "running", "paused"]);
  const TERMINAL_STATUSES = Object.freeze(["completed", "failed", "cancelled"]);
  const JOB_STATUSES = Object.freeze([
    "queued",
    "running",
    "paused",
    "completed",
    "failed",
    "cancelled",
  ]);

  // Client-side timeout (ms) per native host operation. inspect_media can
  // include a cold start of DOWNLY Desktop plus a slow yt-dlp retry cycle, so
  // it gets the largest budget (host HTTP timeout is 240s + margin).
  const OP_TIMEOUTS_MS = Object.freeze({
    get_status: 8000,
    start_desktop: 50000,
    inspect_media: 260000,
    start_download: 30000,
    get_download_status: 15000,
    pause_download: 20000,
    resume_download: 20000,
    cancel_download: 20000,
    retry_download: 20000,
    get_download_history: 10000,
    open_file: 20000,
    reveal_file: 20000,
    open_downloads_folder: 20000,
  });

  const ERROR_COPY = Object.freeze({
    native_host_missing: {
      message: "DOWNLY Desktop helper was not found.",
      hint: "Install or repair DOWNLY for Windows, then reload this page and try again.",
    },
    native_host_forbidden: {
      message: "This extension is not allowed to talk to the DOWNLY Desktop helper.",
      hint: "Re-run the DOWNLY installer (or Repair) so the native host registration includes this extension, then reload the page.",
    },
    native_host_disconnected: {
      message: "The DOWNLY Desktop helper closed the connection.",
      hint: "Click Retry. If it keeps happening, restart the browser or reinstall DOWNLY for Windows.",
    },
    native_timeout: {
      message: "DOWNLY Desktop took too long to respond.",
      hint: "Click Retry. If DOWNLY was starting, give it a moment and try again.",
    },
    native_error: {
      message: "Could not start the DOWNLY Desktop helper.",
      hint: "Reinstall DOWNLY for Windows, then reload this page and try again.",
    },
    host_error: {
      message: "The DOWNLY Desktop helper could not complete the request.",
      hint: "Click Retry. If it keeps happening, reinstall DOWNLY for Windows.",
    },
    desktop_not_installed: {
      message: "DOWNLY Desktop is not installed on this PC.",
      hint: "Install DOWNLY for Windows, open it once, then click Retry.",
    },
    desktop_not_running: {
      message: "DOWNLY Desktop is not running.",
      hint: "Click Retry to let DOWNLY start automatically, or open DOWNLY manually.",
    },
    desktop_start_failed: {
      message: "DOWNLY Desktop could not be started.",
      hint: "Open DOWNLY manually to check for an error, then click Retry.",
    },
    desktop_unreachable: {
      message: "Could not reach DOWNLY Desktop on this PC.",
      hint: "Open DOWNLY or click Retry.",
    },
    desktop_timeout: {
      message: "DOWNLY Desktop took too long to respond.",
      hint: "Click Retry. If DOWNLY was still starting or the page is slow to read, give it a moment and try again.",
    },
    unsupported_platform: {
      message: "This link is not supported by DOWNLY.",
      hint: "Use a YouTube, Instagram, Facebook, TikTok or Pinterest media page.",
    },
    invalid_params: {
      message: "DOWNLY could not understand that request.",
      hint: "Reload the page and try again.",
    },
    invalid_request: {
      message: "DOWNLY could not understand that request.",
      hint: "Reload the page and try again.",
    },
    rate_limited: {
      message: "Too many DOWNLY requests in a short time.",
      hint: "Wait about a minute, then try again.",
    },
    rate_limit_exceeded: {
      message: "Too many DOWNLY requests in a short time.",
      hint: "Wait about a minute, then try again.",
    },
    download_token_expired: {
      message: "This download link expired.",
      hint: "Refresh the media details, then start the download again.",
    },
    invalid_token: {
      message: "This download link is no longer valid.",
      hint: "Refresh the media details, then start the download again.",
    },
    invalid_download_token: {
      message: "This download link is no longer valid.",
      hint: "Refresh the media details, then start the download again.",
    },
    media_unavailable: {
      message: "This media could not be loaded right now.",
      hint: "Make sure the post is public, then click Retry. Private, login-only or restricted content is not supported.",
    },
    job_not_found: {
      message: "This download is no longer available.",
      hint: "Start the download again from the page.",
    },
    job_expired: {
      message: "This download was lost when DOWNLY Desktop restarted.",
      hint: "Start it again from the page.",
    },
    job_not_active: {
      message: "This download has already finished.",
      hint: "Open Recent downloads to see its result.",
    },
    job_file_expired: {
      message: "The downloaded file is no longer available.",
      hint: "Start the download again.",
    },
    file_not_ready: {
      message: "The download has not finished yet.",
      hint: "Wait for it to complete, then try again.",
    },
    file_not_available: {
      message: "No saved file is available for this download.",
      hint: "Finish the download first, or start it again from the page.",
    },
    server_busy: {
      message: "DOWNLY is busy with other downloads.",
      hint: "Wait for an active download to finish, then try again.",
    },
  });

  function normalizeSettings(raw) {
    const input = raw && typeof raw === "object" ? raw : {};
    return {
      floatingButtonEnabled:
        typeof input.floatingButtonEnabled === "boolean"
          ? input.floatingButtonEnabled
          : DEFAULT_SETTINGS.floatingButtonEnabled,
      buttonPosition: BUTTON_POSITIONS.includes(input.buttonPosition)
        ? input.buttonPosition
        : DEFAULT_SETTINGS.buttonPosition,
      autoStartDesktop:
        typeof input.autoStartDesktop === "boolean"
          ? input.autoStartDesktop
          : DEFAULT_SETTINGS.autoStartDesktop,
    };
  }

  function timeoutFor(op) {
    return OP_TIMEOUTS_MS[op] || 15000;
  }

  function isActiveStatus(status) {
    return ACTIVE_STATUSES.includes(status);
  }

  function isTerminalStatus(status) {
    return TERMINAL_STATUSES.includes(status);
  }

  /** Human-friendly byte size (matching the DOWNLY desktop formatting). */
  function formatBytes(bytes) {
    if (bytes == null || !Number.isFinite(Number(bytes)) || Number(bytes) <= 0) return "";
    const units = ["B", "KB", "MB", "GB", "TB"];
    let value = Number(bytes);
    let unitIndex = 0;
    while (value >= 1024 && unitIndex < units.length - 1) {
      value /= 1024;
      unitIndex += 1;
    }
    return `${value >= 100 || unitIndex === 0 ? Math.round(value) : value.toFixed(1)} ${units[unitIndex]}`;
  }

  function formatSpeed(bytesPerSecond) {
    const base = formatBytes(bytesPerSecond);
    return base ? `${base}/s` : "";
  }

  function formatEta(seconds) {
    if (seconds == null || !Number.isFinite(Number(seconds)) || Number(seconds) < 0) return "";
    const value = Number(seconds);
    if (value < 60) return `${Math.max(1, Math.round(value))}s left`;
    const minutes = Math.floor(value / 60);
    const remaining = Math.round(value % 60);
    if (minutes >= 60) {
      const hours = Math.floor(minutes / 60);
      return `${hours}h ${minutes % 60}m left`;
    }
    return `${minutes}m ${remaining}s left`;
  }

  function formatDuration(seconds) {
    if (seconds == null || !Number.isFinite(Number(seconds)) || Number(seconds) < 0) return "";
    const total = Math.round(Number(seconds));
    const hours = Math.floor(total / 3600);
    const minutes = Math.floor((total % 3600) / 60);
    const secs = total % 60;
    if (hours > 0) return `${hours}:${String(minutes).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
    return `${minutes}:${String(secs).padStart(2, "0")}`;
  }

  function clampProgress(progress) {
    if (!Number.isFinite(Number(progress))) return 0;
    return Math.min(100, Math.max(0, Number(progress)));
  }

  /** Map engine job statuses onto the panel's user-facing status labels. */
  function statusLabel(job) {
    if (!job || typeof job !== "object") return "";
    switch (job.status) {
      case "queued":
        return "Queued";
      case "running": {
        const stage = String(job.stage || "").toLowerCase();
        const text = String(job.status_text || "").toLowerCase();
        if (stage === "starting" || stage === "queued" || text.includes("starting")) return "Starting\u2026";
        return "Downloading";
      }
      case "paused":
        return "Paused";
      case "completed":
        return "Completed";
      case "failed":
        return "Failed";
      case "cancelled":
        return "Cancelled";
      default:
        return String(job.status || "");
    }
  }

  /**
   * Build the format dropdown label using only real engine fields. The
   * container comes from format.format and is never guessed from the label.
   */
  function formatOptionLabel(format) {
    if (!format || typeof format !== "object") return "";
    const container = String(format.format || "").toUpperCase();
    const label = String(format.label || format.id || "").trim();
    const size = formatBytes(format.file_size_bytes);
    let text = container ? `${container} \u00b7 ${label}` : label;
    if (size) text += ` \u00b7 ${size}`;
    if (format.downloadable === false) text += " (unavailable)";
    return text;
  }

  function describeError(error, fallback) {
    const err = error && typeof error === "object" ? error : {};
    const code = typeof err.code === "string" ? err.code : "";
    const copy = ERROR_COPY[code];
    if (copy) {
      return {
        code: code || "error",
        message: err.message && shouldPreferServerMessage(code) ? String(err.message) : copy.message,
        hint: copy.hint,
        detail: err.detail ? String(err.detail) : "",
      };
    }
    return {
      code: code || "error",
      message: String(err.message || fallback || "Something went wrong."),
      hint: String(err.detail || ""),
      detail: "",
    };
  }

  function shouldPreferServerMessage(code) {
    return (
      code === "rate_limited" ||
      code === "rate_limit_exceeded" ||
      code === "desktop_start_failed" ||
      code === "desktop_unreachable" ||
      code === "desktop_not_installed" ||
      code === "backend_error" ||
      code === "download_token_expired" ||
      code === "unsupported_platform"
    );
  }

  function normalizeJob(job) {
    if (!job || typeof job !== "object") return null;
    const progress = clampProgress(job.progress);
    const numberOrNull = (value) => {
      if (value == null || typeof value === "boolean") return null;
      const number = Number(value);
      return Number.isFinite(number) && number >= 0 ? number : null;
    };
    return {
      job_id: typeof job.job_id === "string" ? job.job_id : "",
      title: typeof job.title === "string" ? job.title : "Downloaded media",
      platform: typeof job.platform === "string" ? job.platform : "unknown",
      format: typeof job.format === "string" ? job.format : "",
      format_label: typeof job.format_label === "string" ? job.format_label : "",
      status: JOB_STATUSES.includes(job.status) ? job.status : "failed",
      stage: typeof job.stage === "string" ? job.stage : "",
      progress,
      status_text: typeof job.status_text === "string" ? job.status_text : "",
      filename: typeof job.filename === "string" ? job.filename : "",
      mime_type: typeof job.mime_type === "string" ? job.mime_type : "",
      file_size_bytes: numberOrNull(job.file_size_bytes),
      downloaded_bytes: numberOrNull(job.downloaded_bytes),
      total_bytes: numberOrNull(job.total_bytes),
      speed_bytes_per_sec: numberOrNull(job.speed_bytes_per_sec),
      eta_seconds: numberOrNull(job.eta_seconds),
      error: job.error && typeof job.error === "object" ? job.error : null,
      saved: job.saved && typeof job.saved === "object" ? job.saved : null,
      save_error: job.save_error && typeof job.save_error === "object" ? job.save_error : null,
      created_at: typeof job.created_at === "string" ? job.created_at : "",
      updated_at: typeof job.updated_at === "string" ? job.updated_at : "",
    };
  }

  /** Progress detail line: bytes, speed and ETA only when the engine sent them. */
  function progressDetails(job) {
    if (!job) return "";
    const parts = [];
    const downloaded = Number.isFinite(job.downloaded_bytes) ? job.downloaded_bytes : null;
    const total = Number.isFinite(job.total_bytes) && job.total_bytes > 0 ? job.total_bytes : null;
    if (downloaded != null && downloaded > 0) {
      parts.push(total != null ? `${formatBytes(downloaded)} / ${formatBytes(total)}` : formatBytes(downloaded));
    } else if (total != null) {
      parts.push(formatBytes(total));
    }
    const speed = formatSpeed(job.speed_bytes_per_sec);
    if (speed) parts.push(speed);
    const eta = formatEta(job.eta_seconds);
    if (eta) parts.push(eta);
    return parts.join(" \u00b7 ");
  }

  function formatWhen(value) {
    if (!value) return "";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "";
    try {
      return date.toLocaleString(undefined, {
        month: "short",
        day: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      });
    } catch (_error) {
      return date.toISOString();
    }
  }

  return {
    HOST_NAME,
    PROTOCOL_VERSION,
    APP_NAME,
    RELEASES_URL,
    HELP_URL,
    BUTTON_POSITIONS,
    DEFAULT_SETTINGS,
    ACTIVE_STATUSES,
    TERMINAL_STATUSES,
    JOB_STATUSES,
    OP_TIMEOUTS_MS,
    ERROR_COPY,
    normalizeSettings,
    timeoutFor,
    isActiveStatus,
    isTerminalStatus,
    formatBytes,
    formatSpeed,
    formatEta,
    formatDuration,
    clampProgress,
    statusLabel,
    formatOptionLabel,
    describeError,
    normalizeJob,
    progressDetails,
    formatWhen,
  };
});
