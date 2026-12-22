import type {
  ApiErrorPayload,
  DownloadJobStatus,
  LibraryEntry,
  LibraryListResponse,
  MediaInspectResponse,
  PlatformCapabilityInfo,
} from "../types/media";

const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

export class ApiClientError extends Error {
  public readonly status: number;
  public readonly code: string;
  public readonly detail?: string | null;
  public readonly isNetworkError: boolean;

  constructor(
    message: string,
    options: {
      status: number;
      code: string;
      detail?: string | null;
      isNetworkError?: boolean;
    }
  ) {
    super(message);
    this.name = "ApiClientError";
    this.status = options.status;
    this.code = options.code;
    this.detail = options.detail;
    this.isNetworkError = Boolean(options.isNetworkError);
  }
}

async function parseErrorResponse(res: Response): Promise<ApiClientError> {
  const contentType = res.headers.get("content-type") || "";
  try {
    const body = (await res.json()) as ApiErrorPayload;
    return new ApiClientError(body.message || `Request failed (${res.status})`, {
      status: res.status,
      code: body.code || "server_error",
      detail: body.detail,
    });
  } catch {
    // A static-host SPA fallback (HTML) or missing route means the frontend has no
    // reachable backend API (e.g. VITE_API_BASE_URL was not set before the build).
    if (res.status === 404 || contentType.toLowerCase().includes("text/html")) {
      return new ApiClientError("The DOWNLY server is not connected.", {
        status: res.status,
        code: "backend_unavailable",
        detail:
          "This site could not reach its backend API. Deploy the DOWNLY backend and set VITE_API_BASE_URL for the frontend build, then redeploy.",
        isNetworkError: true,
      });
    }
    return new ApiClientError(`Server returned status ${res.status}.`, {
      status: res.status,
      code: "server_error",
    });
  }
}

function isAbortError(err: unknown): boolean {
  return err instanceof DOMException && err.name === "AbortError";
}

async function fetchWithNetworkError(
  input: string,
  init: RequestInit,
  message: string,
  detail: string
): Promise<Response> {
  try {
    return await fetch(input, init);
  } catch (err) {
    if (isAbortError(err)) {
      throw err;
    }
    throw new ApiClientError(message, {
      status: 0,
      code: "network_error",
      detail,
      isNetworkError: true,
    });
  }
}

/**
 * Inspect a supported media URL with the download extraction engine.
 * Returns public metadata plus real, signed download format choices.
 */
export async function inspectMediaWithEngine(
  url: string,
  signal?: AbortSignal
): Promise<MediaInspectResponse> {
  const response = await fetchWithNetworkError(
    `${API_BASE}/api/v1/media/engine/inspect`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
      },
      body: JSON.stringify({ url }),
      signal,
    },
    "Unable to reach the DOWNLY server.",
    "Check your internet connection or verify the backend API is running."
  );

  if (!response.ok) {
    throw await parseErrorResponse(response);
  }

  return (await response.json()) as MediaInspectResponse;
}

/**
 * Fetch public preview metadata from the official-API inspection endpoint.
 * Used as a graceful fallback when the extraction engine is unavailable.
 */
export async function inspectMediaUrl(
  url: string,
  signal?: AbortSignal
): Promise<MediaInspectResponse> {
  const response = await fetchWithNetworkError(
    `${API_BASE}/api/v1/media/inspect`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
      },
      body: JSON.stringify({ url }),
      signal,
    },
    "Unable to reach the DOWNLY server.",
    "Check your internet connection or verify the backend API is running."
  );

  if (!response.ok) {
    throw await parseErrorResponse(response);
  }

  return (await response.json()) as MediaInspectResponse;
}

export async function fetchPlatformsStatus(): Promise<PlatformCapabilityInfo[]> {
  const response = await fetch(`${API_BASE}/api/v1/platforms`, {
    headers: { Accept: "application/json" },
  });
  if (!response.ok) {
    throw await parseErrorResponse(response);
  }
  const data = (await response.json()) as { platforms: PlatformCapabilityInfo[] };
  return data.platforms;
}

export function getMediaPreviewUrl(token: string): string {
  return `${API_BASE}/api/v1/media/preview?token=${encodeURIComponent(token)}`;
}

/** Create a background download job for a signed format token. */
export async function createDownloadJob(
  token: string,
  signal?: AbortSignal
): Promise<DownloadJobStatus> {
  const response = await fetchWithNetworkError(
    `${API_BASE}/api/v1/media/engine/jobs`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
      },
      body: JSON.stringify({ token }),
      signal,
    },
    "Unable to reach the DOWNLY server.",
    "Check your internet connection or verify the backend API is running."
  );

  if (!response.ok) {
    throw await parseErrorResponse(response);
  }

  return (await response.json()) as DownloadJobStatus;
}

/** Fetch live status, progress, and diagnostics for a download job. */
export async function getDownloadJob(
  jobId: string,
  signal?: AbortSignal
): Promise<DownloadJobStatus> {
  const response = await fetchWithNetworkError(
    `${API_BASE}/api/v1/media/engine/jobs/${encodeURIComponent(jobId)}`,
    {
      method: "GET",
      headers: { Accept: "application/json" },
      signal,
      cache: "no-store",
    },
    "Lost connection to the DOWNLY server.",
    "The server may have stopped. Check that the backend is running and try again."
  );

  if (!response.ok) {
    throw await parseErrorResponse(response);
  }

  return (await response.json()) as DownloadJobStatus;
}

/** Request a retry for a failed or cancelled download job, reusing its signed selection. */
export async function retryDownloadJob(
  jobId: string,
  signal?: AbortSignal
): Promise<DownloadJobStatus> {
  const response = await fetchWithNetworkError(
    `${API_BASE}/api/v1/media/engine/jobs/${encodeURIComponent(jobId)}/retry`,
    {
      method: "POST",
      headers: { Accept: "application/json" },
      signal,
    },
    "Unable to reach the DOWNLY server.",
    "Check your internet connection or verify the backend API is running."
  );

  if (!response.ok) {
    throw await parseErrorResponse(response);
  }

  return (await response.json()) as DownloadJobStatus;
}

/** Pause an active download job, preserving partial files for resume. */
export async function pauseDownloadJob(
  jobId: string,
  signal?: AbortSignal
): Promise<DownloadJobStatus> {
  const response = await fetchWithNetworkError(
    `${API_BASE}/api/v1/media/engine/jobs/${encodeURIComponent(jobId)}/pause`,
    {
      method: "POST",
      headers: { Accept: "application/json" },
      signal,
    },
    "Unable to reach the DOWNLY server.",
    "Check your internet connection or verify the backend API is running."
  );

  if (!response.ok) {
    throw await parseErrorResponse(response);
  }

  return (await response.json()) as DownloadJobStatus;
}

/** Resume a paused download job from its preserved partial files. */
export async function resumeDownloadJob(
  jobId: string,
  signal?: AbortSignal
): Promise<DownloadJobStatus> {
  const response = await fetchWithNetworkError(
    `${API_BASE}/api/v1/media/engine/jobs/${encodeURIComponent(jobId)}/resume`,
    {
      method: "POST",
      headers: { Accept: "application/json" },
      signal,
    },
    "Unable to reach the DOWNLY server.",
    "Check your internet connection or verify the backend API is running."
  );

  if (!response.ok) {
    throw await parseErrorResponse(response);
  }

  return (await response.json()) as DownloadJobStatus;
}

/** Cancel a queued/running/paused download job. Best-effort: never throws. */
export async function cancelDownloadJob(jobId: string): Promise<DownloadJobStatus | null> {
  try {
    const response = await fetch(
      `${API_BASE}/api/v1/media/engine/jobs/${encodeURIComponent(jobId)}`,
      {
        method: "DELETE",
        headers: { Accept: "application/json" },
      }
    );
    if (!response.ok) {
      return null;
    }
    return (await response.json()) as DownloadJobStatus;
  } catch {
    return null;
  }
}

export function getDownloadJobFileUrl(jobId: string): string {
  return `${API_BASE}/api/v1/media/engine/jobs/${encodeURIComponent(jobId)}/file`;
}

/** List files saved in the local DOWNLY Downloads folder (desktop library). */
export async function fetchLibrary(signal?: AbortSignal): Promise<LibraryListResponse> {
  const response = await fetchWithNetworkError(
    `${API_BASE}/api/v1/desktop/library`,
    {
      method: "GET",
      headers: { Accept: "application/json" },
      cache: "no-store",
      signal,
    },
    "Unable to reach the DOWNLY server.",
    "Check that the desktop app is still running."
  );
  if (!response.ok) {
    throw await parseErrorResponse(response);
  }
  return (await response.json()) as LibraryListResponse;
}

/**
 * Save a completed download job into the local DOWNLY Downloads folder.
 * The desktop app lists these files under Recent Downloads.
 */
export async function saveDownloadJobToLibrary(
  jobId: string,
  meta: { title?: string | null; platform?: string | null },
  signal?: AbortSignal
): Promise<LibraryEntry> {
  const response = await fetchWithNetworkError(
    `${API_BASE}/api/v1/media/engine/jobs/${encodeURIComponent(jobId)}/save`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
      },
      body: JSON.stringify({ title: meta.title ?? null, platform: meta.platform ?? null }),
      signal,
    },
    "Network error while saving the downloaded media.",
    "Please try downloading again."
  );
  if (!response.ok) {
    throw await parseErrorResponse(response);
  }
  return (await response.json()) as LibraryEntry;
}

async function postLibraryAction(url: string): Promise<void> {
  const response = await fetchWithNetworkError(
    url,
    {
      method: "POST",
      headers: { Accept: "application/json" },
    },
    "Unable to reach the DOWNLY server.",
    "Check that the desktop app is still running."
  );
  if (!response.ok) {
    throw await parseErrorResponse(response);
  }
}

export async function deleteLibraryEntry(entryId: string): Promise<void> {
  const response = await fetchWithNetworkError(
    `${API_BASE}/api/v1/desktop/library/${encodeURIComponent(entryId)}`,
    {
      method: "DELETE",
      headers: { Accept: "application/json" },
    },
    "Unable to reach the DOWNLY server.",
    "Check that the desktop app is still running."
  );
  if (!response.ok) {
    throw await parseErrorResponse(response);
  }
}

export async function openLibraryFolder(): Promise<void> {
  await postLibraryAction(`${API_BASE}/api/v1/desktop/library/open-folder`);
}

async function postLibraryJson(url: string, body?: unknown): Promise<LibraryListResponse> {
  const response = await fetchWithNetworkError(
    url,
    {
      method: "POST",
      headers: {
        Accept: "application/json",
        ...(body === undefined ? {} : { "Content-Type": "application/json" }),
      },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    },
    "Unable to reach the DOWNLY server.",
    "Check that the desktop app is still running."
  );
  if (!response.ok) {
    throw await parseErrorResponse(response);
  }
  return (await response.json()) as LibraryListResponse;
}

/** Open the native folder picker and save future downloads to the chosen folder. */
export async function chooseLibraryFolder(): Promise<LibraryListResponse> {
  return postLibraryJson(`${API_BASE}/api/v1/desktop/library/choose-folder`);
}

/** Set a custom folder for future downloads. */
export async function setLibraryFolder(path: string): Promise<LibraryListResponse> {
  return postLibraryJson(`${API_BASE}/api/v1/desktop/library/folder`, { path });
}

export async function openLibraryEntry(entryId: string): Promise<void> {
  await postLibraryAction(`${API_BASE}/api/v1/desktop/library/${encodeURIComponent(entryId)}/open`);
}

export async function revealLibraryEntry(entryId: string): Promise<void> {
  await postLibraryAction(
    `${API_BASE}/api/v1/desktop/library/${encodeURIComponent(entryId)}/reveal`
  );
}

/**
 * Stream a completed job's file into a Blob and trigger a browser save.
 * Reports byte-level progress for the "saving" stage.
 */
export function getThumbnailDownloadUrl(token: string): string {
  return `${API_BASE}/api/v1/media/download?token=${encodeURIComponent(token)}`;
}

async function fetchAndSaveMedia(
  url: string,
  fallbackFilename: string,
  options: {
    signal?: AbortSignal;
    onProgress?: (percent: number | null) => void;
    networkMessage: string;
    networkDetail: string;
  }
): Promise<{ filename: string; byteLength: number }> {
  const { signal, onProgress, networkMessage, networkDetail } = options;
  let response: Response;
  try {
    response = await fetch(url, {
      method: "GET",
      signal,
    });
  } catch (err) {
    if (isAbortError(err)) {
      throw err;
    }
    throw new ApiClientError(networkMessage, {
      status: 0,
      code: "network_error",
      detail: networkDetail,
      isNetworkError: true,
    });
  }

  if (!response.ok) {
    throw await parseErrorResponse(response);
  }

  const contentLength = Number(response.headers.get("Content-Length") || 0);
  let blob: Blob;

  if (response.body?.getReader) {
    const reader = response.body.getReader();
    const chunks: BlobPart[] = [];
    let received = 0;
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      if (value) {
        chunks.push(value);
        received += value.byteLength;
        onProgress?.(
          contentLength > 0 ? Math.min(100, Math.round((received / contentLength) * 100)) : null
        );
      }
    }
    blob = new Blob(chunks, {
      type: response.headers.get("Content-Type") || "application/octet-stream",
    });
  } else {
    blob = await response.blob();
    onProgress?.(100);
  }

  if (blob.size === 0) {
    throw new ApiClientError("Downloaded file was empty.", {
      status: 502,
      code: "empty_download",
    });
  }

  const disposition = response.headers.get("Content-Disposition") || "";
  const match = disposition.match(/filename="?([^";]+)"?/i);
  const filename = (match?.[1] || fallbackFilename || "downly_media.bin").trim();
  onProgress?.(100);

  const objectUrl = URL.createObjectURL(blob);
  try {
    const anchor = document.createElement("a");
    anchor.href = objectUrl;
    anchor.download = filename;
    anchor.style.display = "none";
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
  } finally {
    setTimeout(() => URL.revokeObjectURL(objectUrl), 60_000);
  }

  return { filename, byteLength: blob.size };
}

/**
 * Stream a completed job's file into a Blob and trigger a browser save.
 * Reports byte-level progress for the "saving" stage.
 */
export async function downloadJobFile(
  jobId: string,
  fallbackFilename: string,
  options: { signal?: AbortSignal; onProgress?: (percent: number | null) => void } = {}
): Promise<{ filename: string; byteLength: number }> {
  return fetchAndSaveMedia(getDownloadJobFileUrl(jobId), fallbackFilename, {
    signal: options.signal,
    onProgress: options.onProgress,
    networkMessage: "Network error while saving the downloaded media.",
    networkDetail: "Please try downloading again.",
  });
}

/**
 * Save the inspect response's public preview thumbnail via its signed token.
 * Uses the backend's allowlisted CDN download endpoint, so the browser never
 * needs direct CORS access to the platform CDN.
 */
export async function downloadThumbnail(
  thumbnailToken: string,
  fallbackFilename = "downly_thumbnail.jpg",
  options: { signal?: AbortSignal } = {}
): Promise<{ filename: string; byteLength: number }> {
  return fetchAndSaveMedia(getThumbnailDownloadUrl(thumbnailToken), fallbackFilename, {
    signal: options.signal,
    networkMessage: "Network error while saving the thumbnail.",
    networkDetail: "Please try downloading the thumbnail again.",
  });
}
