import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ApiClientError,
  cancelDownloadJob,
  createDownloadJob,
  downloadJobFile,
  getDownloadJob,
  inspectMediaUrl,
  inspectMediaWithEngine,
  pauseDownloadJob,
  resumeDownloadJob,
  retryDownloadJob,
  saveDownloadJobToLibrary,
} from "../services/api";
import type {
  DownloaderState,
  DownloadErrorInfo,
  DownloadJobStatus,
  DownloadProgressInfo,
  MediaFormatOption,
  MediaInspectResponse,
  PlatformName,
  ToastMessage,
} from "../types/media";
import { detectPlatformFromInput } from "../utils/urlDetector";
import { getDefaultFormatPreference, notifyLibraryUpdated } from "../utils/preferences";

const POLL_INTERVAL_MS = 350;
const MAX_POLL_ATTEMPTS = 900;

type DownloadCancelReason = "none" | "user" | "silent";

interface ActiveDownload {
  controller: AbortController;
  jobId: string | null;
  cancelReason: DownloadCancelReason;
}

function isAbortError(err: unknown): boolean {
  return err instanceof DOMException && err.name === "AbortError";
}

function wait(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal.aborted) {
      reject(new DOMException("Aborted", "AbortError"));
      return;
    }
    const onAbort = () => {
      clearTimeout(timer);
      reject(new DOMException("Aborted", "AbortError"));
    };
    const timer = setTimeout(() => {
      signal.removeEventListener("abort", onAbort);
      resolve();
    }, ms);
    signal.addEventListener("abort", onAbort, { once: true });
  });
}

/** Pick the default format using the user's Settings preference. */
function pickPreferredFormat(downloadable: MediaFormatOption[]): MediaFormatOption | null {
  if (downloadable.length === 0) return null;
  const preference = getDefaultFormatPreference();
  if (preference === "audio") {
    const audio = downloadable.find(
      (format) =>
        format.format.toLowerCase() === "mp3" || format.mime_type.toLowerCase().startsWith("audio/")
    );
    if (audio) return audio;
  }
  if (preference === "smallest") {
    const sized = downloadable.filter(
      (format) => typeof format.file_size_bytes === "number" && (format.file_size_bytes ?? 0) > 0
    );
    if (sized.length > 0) {
      return [...sized].sort(
        (a, b) => (a.file_size_bytes as number) - (b.file_size_bytes as number)
      )[0];
    }
  }
  return downloadable.find((format) => format.id === "best") ?? downloadable[0] ?? null;
}

/** Engine inspect is preferred; fall back to the public metadata endpoint when the engine is unavailable. */
function shouldFallbackToPreview(err: ApiClientError): boolean {
  if (err.isNetworkError || err.status === 429) return false;
  return ![
    "invalid_url",
    "unsupported_platform",
    "security_blocked",
    "validation_error",
  ].includes(err.code);
}

export function useMediaDownloader() {
  const [urlInput, setUrlInput] = useState("");
  const [uxState, setUxState] = useState<DownloaderState>("idle");
  const [detectedPlatform, setDetectedPlatform] = useState<PlatformName | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [errorDetail, setErrorDetail] = useState<string | null>(null);
  const [mediaResult, setMediaResult] = useState<MediaInspectResponse | null>(null);
  const [downloadsAvailable, setDownloadsAvailable] = useState(false);
  const [selectedFormatId, setSelectedFormatId] = useState<string | null>(null);
  const [downloadProgress, setDownloadProgress] = useState<number | null>(null);
  const [downloadProgressInfo, setDownloadProgressInfo] =
    useState<DownloadProgressInfo | null>(null);
  const [downloadError, setDownloadError] = useState<DownloadErrorInfo | null>(null);
  const [isPaused, setIsPaused] = useState(false);
  const [downloadedFilename, setDownloadedFilename] = useState<string | null>(null);
  const [savedToLibrary, setSavedToLibrary] = useState(false);
  const [toasts, setToasts] = useState<ToastMessage[]>([]);

  const inspectAbortRef = useRef<AbortController | null>(null);
  const activeDownloadRef = useRef<ActiveDownload | null>(null);
  const lastJobIdRef = useRef<string | null>(null);

  const pushToast = useCallback((toast: Omit<ToastMessage, "id">) => {
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    setToasts((prev) => [...prev.slice(-3), { ...toast, id }]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((item) => item.id !== id));
    }, 4500);
  }, []);

  const dismissToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((item) => item.id !== id));
  }, []);

  const applyJobStatus = useCallback((job: DownloadJobStatus) => {
    setDownloadProgress(job.progress);
    setIsPaused(job.status === "paused");
    setDownloadProgressInfo({
      percent: job.progress,
      stage: job.stage,
      statusText: job.status_text,
      downloadedBytes: job.downloaded_bytes ?? null,
      totalBytes: job.total_bytes ?? null,
      speedBytesPerSec: job.speed_bytes_per_sec ?? null,
      etaSeconds: job.eta_seconds ?? null,
    });
  }, []);

  const stopActiveDownload = useCallback((reason: "user" | "silent") => {
    const run = activeDownloadRef.current;
    if (!run) return;
    run.cancelReason = reason;
    activeDownloadRef.current = null;
    if (run.jobId) {
      void cancelDownloadJob(run.jobId);
    }
    run.controller.abort();
  }, []);

  const resetDownloadUi = useCallback(() => {
    setDownloadProgress(null);
    setDownloadProgressInfo(null);
    setDownloadError(null);
    setIsPaused(false);
    setDownloadedFilename(null);
    setSavedToLibrary(false);
  }, []);

  const resetMedia = useCallback(() => {
    resetDownloadUi();
    setDownloadsAvailable(false);
    setSelectedFormatId(null);
    setMediaResult(null);
  }, [resetDownloadUi]);

  useEffect(() => {
    return () => {
      inspectAbortRef.current?.abort();
      stopActiveDownload("silent");
    };
  }, [stopActiveDownload]);

  const handleUrlChange = useCallback(
    (nextValue: string) => {
      setUrlInput(nextValue);
      setErrorMessage(null);
      setErrorDetail(null);

      if (!nextValue.trim()) {
        inspectAbortRef.current?.abort();
        stopActiveDownload("silent");
        lastJobIdRef.current = null;
        resetMedia();
        setDetectedPlatform(null);
        setUxState("idle");
        return;
      }

      const detection = detectPlatformFromInput(nextValue);
      if (detection.status === "detected" && detection.platform) {
        setDetectedPlatform(detection.platform);
        setUxState("platform_detected");
      } else {
        setDetectedPlatform(null);
        setUxState("url_entered");
      }
    },
    [resetMedia, stopActiveDownload]
  );

  const clearInput = useCallback(() => {
    inspectAbortRef.current?.abort();
    stopActiveDownload("silent");
    lastJobIdRef.current = null;
    resetMedia();
    setUrlInput("");
    setDetectedPlatform(null);
    setErrorMessage(null);
    setErrorDetail(null);
    setUxState("idle");
  }, [resetMedia, stopActiveDownload]);

  const pasteFromClipboard = useCallback(async () => {
    if (!navigator.clipboard?.readText) {
      pushToast({
        type: "info",
        title: "Clipboard access unavailable",
        description: "Paste your URL directly using Ctrl+V or Cmd+V.",
      });
      return;
    }
    try {
      const text = await navigator.clipboard.readText();
      if (!text.trim()) {
        pushToast({
          type: "info",
          title: "Clipboard is empty",
          description: "Copy a YouTube, Instagram, Pinterest, Facebook, or TikTok link first.",
        });
        return;
      }
      handleUrlChange(text.trim());
      pushToast({
        type: "success",
        title: "URL pasted",
        description: "Ready to preview and download available formats.",
      });
    } catch {
      pushToast({
        type: "info",
        title: "Clipboard permission required",
        description: "Allow clipboard access or paste directly into the field.",
      });
    }
  }, [handleUrlChange, pushToast]);

  const fetchMedia = useCallback(
    async (overrideUrl?: string) => {
      const target = (overrideUrl ?? urlInput).trim();
      setErrorMessage(null);
      setErrorDetail(null);

      setUxState("validating");
      const detection = detectPlatformFromInput(target);

      if (detection.status === "empty") {
        setUxState("invalid_url");
        setErrorMessage("Please paste a YouTube, Instagram, Pinterest, Facebook, or TikTok URL.");
        setErrorDetail("The URL field cannot be empty.");
        return;
      }

      if (detection.status === "invalid") {
        setUxState("invalid_url");
        setErrorMessage(detection.reason || "The entered URL is not valid.");
        setErrorDetail("Check the URL formatting and ensure it starts with https://.");
        return;
      }

      if (detection.status === "unsupported") {
        setUxState("unsupported_url");
        setErrorMessage(detection.reason || "Unsupported platform URL.");
        setErrorDetail("DOWNLY supports YouTube, Instagram, Pinterest, Facebook, and TikTok links.");
        return;
      }

      inspectAbortRef.current?.abort();
      stopActiveDownload("silent");
      lastJobIdRef.current = null;
      resetMedia();

      setDetectedPlatform(detection.platform);
      setUxState("loading");

      const controller = new AbortController();
      inspectAbortRef.current = controller;

      try {
        let result: MediaInspectResponse;
        let inspectedWithEngine = true;
        try {
          result = await inspectMediaWithEngine(target, controller.signal);
        } catch (engineErr) {
          if (isAbortError(engineErr)) {
            return;
          }
          if (!(engineErr instanceof ApiClientError) || !shouldFallbackToPreview(engineErr)) {
            throw engineErr;
          }
          inspectedWithEngine = false;
          result = await inspectMediaUrl(target, controller.signal);
        }

        if (inspectAbortRef.current !== controller || controller.signal.aborted) {
          return;
        }

        setMediaResult(result);
        const downloadable = inspectedWithEngine
          ? result.formats.filter((format) => format.downloadable && format.download_token)
          : [];
        const preferred = pickPreferredFormat(downloadable);
        setDownloadsAvailable(downloadable.length > 0);
        setSelectedFormatId(preferred?.id ?? null);
        setUxState(downloadable.length > 0 ? "media_found" : "download_unavailable");
      } catch (err) {
        if (isAbortError(err)) {
          return;
        }
        if (err instanceof ApiClientError) {
          if (err.isNetworkError) {
            setUxState("network_error");
          } else if (err.code === "invalid_url") {
            setUxState("invalid_url");
          } else if (err.code === "unsupported_platform") {
            setUxState("unsupported_url");
          } else if (err.code === "media_unavailable") {
            setUxState("download_unavailable");
          } else {
            setUxState("server_error");
          }
          setErrorMessage(err.message);
          setErrorDetail(err.detail ?? null);
          pushToast({
            type: "error",
            title: "Unable to retrieve media",
            description: err.message,
          });
          return;
        }

        setUxState("server_error");
        setErrorMessage("Unexpected error while inspecting the media.");
        setErrorDetail("Please try again.");
      }
    },
    [pushToast, resetMedia, stopActiveDownload, urlInput]
  );

  const selectedFormat = useMemo(() => {
    if (!mediaResult || !downloadsAvailable) return null;
    return (
      mediaResult.formats.find((format) => format.id === selectedFormatId) ??
      mediaResult.formats.find((format) => format.downloadable && format.download_token) ??
      null
    );
  }, [downloadsAvailable, mediaResult, selectedFormatId]);

  const selectFormat = useCallback(
    (formatId: string) => {
      setSelectedFormatId(formatId);
      setDownloadError(null);
      if (uxState !== "downloading") {
        setDownloadProgress(null);
        setDownloadProgressInfo(null);
        setDownloadedFilename(null);
        setSavedToLibrary(false);
        if (uxState === "download_completed") {
          setUxState("media_found");
        }
      }
    },
    [uxState]
  );

  const runDownload = useCallback(
    async (loadInitialJob: (signal: AbortSignal) => Promise<DownloadJobStatus>) => {
      if (!mediaResult || !selectedFormat?.downloadable || !selectedFormat.download_token) {
        return;
      }

      stopActiveDownload("silent");
      setDownloadError(null);
      setIsPaused(false);
      setDownloadedFilename(null);
      setSavedToLibrary(false);
      setDownloadProgress(0);
      setDownloadProgressInfo({
        percent: 0,
        stage: "queued",
        statusText: "Starting download job…",
      });
      setUxState("downloading");

      const run: ActiveDownload = {
        controller: new AbortController(),
        jobId: null,
        cancelReason: "none",
      };
      activeDownloadRef.current = run;

      try {
        let job = await loadInitialJob(run.controller.signal);
        if (run.cancelReason !== "none") {
          if (job?.job_id) {
            void cancelDownloadJob(job.job_id);
          }
          throw new DOMException("Aborted", "AbortError");
        }

        run.jobId = job.job_id;
        lastJobIdRef.current = job.job_id;
        applyJobStatus(job);

        let pollCount = 0;
        while (
          job.status === "queued" ||
          job.status === "running" ||
          job.status === "paused"
        ) {
          if (run.cancelReason !== "none") {
            throw new DOMException("Aborted", "AbortError");
          }
          if (pollCount >= MAX_POLL_ATTEMPTS) {
            throw new ApiClientError("Download timed out while waiting for the server.", {
              status: 504,
              code: "download_timeout",
              detail: "Please try again or choose a lower quality.",
            });
          }

          await wait(POLL_INTERVAL_MS, run.controller.signal);
          // Time spent paused does not count toward the download timeout.
          if (job.status !== "paused") {
            pollCount += 1;
          }
          job = await getDownloadJob(job.job_id, run.controller.signal);
          if (run.cancelReason !== "none") {
            throw new DOMException("Aborted", "AbortError");
          }
          applyJobStatus(job);
        }

        if (job.status === "cancelled") {
          throw new ApiClientError("Download cancelled.", {
            status: 499,
            code: "download_cancelled",
            detail: "The download job was cancelled and temporary files were removed.",
          });
        }

        if (job.status === "failed" || job.error) {
          throw new ApiClientError(
            job.error?.message || "The server could not download this media.",
            {
              status: 502,
              code: job.error?.code || "job_failed",
              detail: job.error?.detail ?? null,
            }
          );
        }

        const fileSize = job.file_size_bytes ?? job.total_bytes ?? null;
        setDownloadProgress(100);
        setDownloadProgressInfo({
          percent: 100,
          stage: "saving",
          statusText: "Saving file to your device…",
          downloadedBytes: job.file_size_bytes ?? null,
          totalBytes: job.file_size_bytes ?? null,
          speedBytesPerSec: null,
          etaSeconds: null,
        });

        // Desktop app: move the finished file into the local DOWNLY Downloads folder so it
        // also appears under Recent Downloads. Web/remote mode falls back to a browser save.
        const fallbackFilename = `downly_${mediaResult.platform}.${selectedFormat.format}`;
        let finalFilename = job.filename || fallbackFilename;
        let savedToLibrary = false;
        try {
          const entry = await saveDownloadJobToLibrary(
            job.job_id,
            { title: mediaResult.title, platform: mediaResult.platform },
            run.controller.signal
          );
          if (run.cancelReason !== "none") {
            throw new DOMException("Aborted", "AbortError");
          }
          finalFilename = entry.filename;
          savedToLibrary = true;
          notifyLibraryUpdated();
        } catch (saveErr) {
          if (isAbortError(saveErr) || run.cancelReason !== "none") {
            throw saveErr;
          }
          // Library endpoint unavailable (e.g. public web deployment): save via browser below.
        }

        if (!savedToLibrary) {
          const saved = await downloadJobFile(job.job_id, job.filename || fallbackFilename, {
            signal: run.controller.signal,
            onProgress: (percent) => {
              if (run.cancelReason !== "none") return;
              setDownloadProgressInfo((prev) => ({
                percent: percent ?? prev?.percent ?? 100,
                stage: "saving",
                statusText: "Saving file to your device…",
                downloadedBytes: prev?.downloadedBytes ?? fileSize,
                totalBytes: prev?.totalBytes ?? fileSize,
                speedBytesPerSec: null,
                etaSeconds: null,
              }));
            },
          });
          finalFilename = saved.filename;
        }

        if (run.cancelReason !== "none") {
          throw new DOMException("Aborted", "AbortError");
        }

        setDownloadProgress(100);
        setDownloadProgressInfo({
          percent: 100,
          stage: "completed",
          statusText: "Download completed.",
        });
        setDownloadedFilename(finalFilename);
        setSavedToLibrary(savedToLibrary);
        setUxState("download_completed");
        // A finished job has been consumed (saved/moved); the next download starts fresh.
        lastJobIdRef.current = null;
        pushToast({
          type: "success",
          title: "Download complete",
          description: savedToLibrary
            ? `Saved ${finalFilename} to Recent Downloads.`
            : `Saved ${finalFilename} cleanly.`,
        });
      } catch (err) {
        if (run.cancelReason === "silent") {
          return;
        }
        if (run.cancelReason === "user") {
          lastJobIdRef.current = null;
          setIsPaused(false);
          setUxState("media_found");
          setDownloadProgress(null);
          setDownloadProgressInfo(null);
          setDownloadError(null);
          pushToast({
            type: "info",
            title: "Download cancelled",
            description: "The active download job was stopped and temporary files were removed.",
          });
          return;
        }
        if (isAbortError(err)) {
          return;
        }

        setIsPaused(false);
        setDownloadProgress(null);
        setDownloadProgressInfo(null);
        setUxState("media_found");
        const info: DownloadErrorInfo =
          err instanceof ApiClientError
            ? { code: err.code, message: err.message, detail: err.detail ?? null }
            : {
                code: "download_failed",
                message:
                  "Download failed while extracting or streaming the selected media format.",
                detail: null,
              };
        setDownloadError(info);
        pushToast({
          type: "error",
          title: "Download failed",
          description: info.message,
        });
      } finally {
        if (activeDownloadRef.current === run) {
          activeDownloadRef.current = null;
        }
      }
    },
    [applyJobStatus, mediaResult, pushToast, selectedFormat, stopActiveDownload]
  );

  const triggerDownload = useCallback(async () => {
    if (
      !mediaResult ||
      !downloadsAvailable ||
      !selectedFormat?.downloadable ||
      !selectedFormat.download_token
    ) {
      pushToast({
        type: "info",
        title: "Direct download unavailable",
        description: "This link did not expose a downloadable public format.",
      });
      return;
    }
    const token = selectedFormat.download_token;
    await runDownload((signal) => createDownloadJob(token, signal));
  }, [downloadsAvailable, mediaResult, pushToast, runDownload, selectedFormat]);

  const retryDownload = useCallback(async () => {
    if (
      !mediaResult ||
      !downloadsAvailable ||
      !selectedFormat?.downloadable ||
      !selectedFormat.download_token
    ) {
      pushToast({
        type: "info",
        title: "Direct download unavailable",
        description: "This link did not expose a downloadable public format.",
      });
      return;
    }
    const jobId = lastJobIdRef.current;
    const token = selectedFormat.download_token;
    await runDownload((signal) =>
      jobId ? retryDownloadJob(jobId, signal) : createDownloadJob(token, signal)
    );
  }, [downloadsAvailable, mediaResult, pushToast, runDownload, selectedFormat]);

  const cancelDownload = useCallback(() => {
    stopActiveDownload("user");
  }, [stopActiveDownload]);

  const jobIdForControl = useCallback((): string | null => {
    const active = activeDownloadRef.current;
    if (active?.jobId) return active.jobId;
    return lastJobIdRef.current;
  }, []);

  const pauseDownload = useCallback(async () => {
    const jobId = jobIdForControl();
    if (!jobId) return;
    try {
      const job = await pauseDownloadJob(jobId);
      applyJobStatus(job);
    } catch (err) {
      const message =
        err instanceof ApiClientError ? err.message : "Unable to pause the download.";
      pushToast({ type: "error", title: "Pause failed", description: message });
    }
  }, [applyJobStatus, jobIdForControl, pushToast]);

  const resumeDownload = useCallback(async () => {
    const jobId = jobIdForControl();
    if (!jobId) return;
    try {
      const job = await resumeDownloadJob(jobId);
      applyJobStatus(job);
    } catch (err) {
      const message =
        err instanceof ApiClientError ? err.message : "Unable to resume the download.";
      pushToast({ type: "error", title: "Resume failed", description: message });
    }
  }, [applyJobStatus, jobIdForControl, pushToast]);

  return {
    urlInput,
    uxState,
    detectedPlatform,
    errorMessage,
    errorDetail,
    mediaResult,
    downloadsAvailable,
    selectedFormatId,
    selectedFormat,
    downloadProgress,
    downloadProgressInfo,
    downloadError,
    isPaused,
    downloadedFilename,
    savedToLibrary,
    toasts,
    handleUrlChange,
    clearInput,
    pasteFromClipboard,
    fetchMedia,
    selectFormat,
    triggerDownload,
    cancelDownload,
    pauseDownload,
    resumeDownload,
    retryDownload,
    dismissToast,
  };
}
