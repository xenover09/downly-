import React, { useEffect, useId, useRef, useState } from "react";
import { motion, useReducedMotion } from "framer-motion";
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  ChevronDown,
  Clock,
  Copy,
  Download,
  Film,
  FolderDown,
  Image as ImageIcon,
  ImageDown,
  Info,
  Loader2,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  User,
  X,
} from "lucide-react";
import type {
  DownloaderState,
  DownloadErrorInfo,
  DownloadProgressInfo,
  MediaFormatOption,
  MediaInspectResponse,
} from "../types/media";
import { PLATFORM_META, PlatformIcon } from "./BrandIcons";
import { downloadThumbnail, getMediaPreviewUrl } from "../services/api";
import { formatBytes, formatEta, formatSpeed } from "../utils/format";

interface MediaResultCardProps {
  media: MediaInspectResponse;
  downloadsAvailable?: boolean;
  selectedFormat: MediaFormatOption | null;
  selectedFormatId?: string | null;
  uxState: DownloaderState;
  downloadProgress: number | null;
  downloadProgressInfo: DownloadProgressInfo | null;
  downloadError: DownloadErrorInfo | null;
  isPaused?: boolean;
  downloadedFilename?: string | null;
  savedToLibrary?: boolean;
  onSelectFormat: (formatId: string) => void;
  onDownload: () => void;
  onPause: () => void;
  onResume: () => void;
  onCancel: () => void;
  onRetry: () => void;
  onRefetch: () => void;
}

export const MediaResultCard: React.FC<MediaResultCardProps> = ({
  media,
  downloadsAvailable = false,
  selectedFormat,
  selectedFormatId,
  uxState,
  downloadProgress,
  downloadProgressInfo,
  downloadError,
  isPaused = false,
  downloadedFilename,
  savedToLibrary = false,
  onSelectFormat,
  onDownload,
  onPause,
  onResume,
  onCancel,
  onRetry,
  onRefetch,
}) => {
  const prefersReducedMotion = useReducedMotion();
  const formatSelectId = useId();
  const [thumbError, setThumbError] = useState(false);
  const [thumbLoaded, setThumbLoaded] = useState(false);
  const [copiedLink, setCopiedLink] = useState(false);
  const [showEmbedPlayer, setShowEmbedPlayer] = useState(false);
  const [thumbDownloading, setThumbDownloading] = useState(false);
  const [thumbDownloadedFilename, setThumbDownloadedFilename] = useState<string | null>(null);
  const [thumbDownloadError, setThumbDownloadError] = useState<string | null>(null);
  const thumbRequestId = useRef(0);

  useEffect(() => {
    thumbRequestId.current += 1;
    setThumbError(false);
    setThumbLoaded(false);
    setCopiedLink(false);
    setThumbDownloading(false);
    setThumbDownloadedFilename(null);
    setThumbDownloadError(null);
    setShowEmbedPlayer(
      Boolean(
        media.embed_url &&
          (media.platform === "facebook" || (!media.preview_token && !media.thumbnail_url))
      )
    );
  }, [
    media.canonical_url,
    media.embed_url,
    media.platform,
    media.preview_token,
    media.thumbnail_url,
  ]);

  const handleDownloadThumbnail = async () => {
    const token = media.thumbnail_download_token;
    if (!token || thumbDownloading) return;
    const requestId = ++thumbRequestId.current;
    setThumbDownloading(true);
    setThumbDownloadedFilename(null);
    setThumbDownloadError(null);
    try {
      const saved = await downloadThumbnail(token, `${media.title}-thumbnail.jpg`);
      if (thumbRequestId.current !== requestId) return;
      setThumbDownloadedFilename(saved.filename);
    } catch (err) {
      if (thumbRequestId.current !== requestId) return;
      setThumbDownloadError(
        err instanceof Error && err.message
          ? err.message
          : "Could not download the thumbnail. Please try again."
      );
    } finally {
      if (thumbRequestId.current === requestId) {
        setThumbDownloading(false);
      }
    }
  };

  const handleCopyCanonical = async () => {
    try {
      await navigator.clipboard?.writeText(media.canonical_url);
      setCopiedLink(true);
      setTimeout(() => setCopiedLink(false), 1800);
    } catch {
      // Clipboard API may be unavailable in restricted contexts
    }
  };

  const platformMeta = PLATFORM_META[media.platform];
  const previewImageUrl = media.preview_token
    ? getMediaPreviewUrl(media.preview_token)
    : media.thumbnail_url || null;
  const renderEmbed =
    Boolean(media.embed_url) &&
    (showEmbedPlayer || thumbError || (!media.preview_token && !media.thumbnail_url));

  const isDownloading = uxState === "downloading";
  const isCompleted = uxState === "download_completed";
  const hasFormats = downloadsAvailable && media.formats.length > 0;
  const canDownloadSelected = Boolean(selectedFormat?.downloadable && selectedFormat?.download_token);
  const formatUnavailable = Boolean(selectedFormat && !canDownloadSelected);
  const activeFormatId = selectedFormat?.id ?? selectedFormatId ?? "";
  const progressValue = Math.max(
    0,
    Math.min(100, downloadProgress ?? downloadProgressInfo?.percent ?? 0)
  );
  const info = downloadProgressInfo;
  const downloadedText =
    info?.downloadedBytes != null && info.downloadedBytes > 0
      ? info.totalBytes
        ? `${formatBytes(info.downloadedBytes)} / ${formatBytes(info.totalBytes)}`
        : formatBytes(info.downloadedBytes)
      : "";
  const speedText = formatSpeed(info?.speedBytesPerSec);
  const etaText = formatEta(info?.etaSeconds);
  const hasProgressMeta = Boolean(downloadedText || speedText || etaText);

  return (
    <motion.section
      initial={prefersReducedMotion ? { opacity: 0 } : { opacity: 0, y: 14 }}
      animate={prefersReducedMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
      transition={{ duration: 0.26, ease: "easeOut" }}
      aria-label="Media Preview and Download Options"
      className="gradient-border-subtle relative overflow-hidden rounded-2xl border border-downly-border bg-downly-card p-4 shadow-downly-card sm:p-5"
    >
      <div
        aria-hidden="true"
        className="pointer-events-none absolute -right-24 -top-28 h-56 w-56 rounded-full bg-downly-accent/10 blur-3xl"
      />
      <div
        aria-hidden="true"
        className="pointer-events-none absolute -bottom-28 -left-20 h-52 w-52 rounded-full bg-downly-cyan/[0.06] blur-3xl"
      />

      {/* Header Row */}
      <div className="relative mb-4 flex flex-wrap items-center justify-between gap-2 border-b border-downly-border/70 pb-3">
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-2 text-[10px] font-semibold uppercase tracking-[0.18em] text-downly-textSecondary">
            <span className="h-1.5 w-1.5 rounded-full bg-downly-cyan shadow-[0_0_10px_rgba(34,211,238,0.9)]" />
            Media Preview
          </span>
          <span
            className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${platformMeta.badgeClass}`}
          >
            <PlatformIcon platform={media.platform} className="h-3.5 w-3.5" />
            {media.platform_display_name}
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => void handleCopyCanonical()}
            title="Copy canonical media link"
            className="inline-flex items-center gap-1.5 rounded-lg border border-downly-border bg-downly-bgSecondary/80 px-2.5 py-1.5 text-[11px] font-medium text-downly-textSecondary transition-all hover:border-downly-accent/50 hover:text-downly-text"
          >
            {copiedLink ? (
              <>
                <Check className="h-3 w-3 text-emerald-500 dark:text-emerald-400" />
                <span className="text-emerald-600 dark:text-emerald-400">Copied</span>
              </>
            ) : (
              <>
                <Copy className="h-3 w-3" />
                <span>Copy Link</span>
              </>
            )}
          </button>
          <span className="rounded-lg border border-downly-border/70 bg-downly-bgSecondary/60 px-2.5 py-1.5 font-mono text-[10px] uppercase tracking-wide text-downly-textSecondary/85">
            {media.metadata_source}
          </span>
        </div>
      </div>

      {/* Main Content Grid */}
      <div className="relative grid gap-4 md:grid-cols-[minmax(0,232px)_minmax(0,1fr)]">
        {/* Thumbnail / Embed Preview */}
        <div className="min-w-0 space-y-2.5">
          <div className="group relative aspect-video overflow-hidden rounded-2xl border border-downly-border bg-downly-bgSecondary shadow-[0_18px_40px_-28px_rgba(0,0,0,0.8)] md:aspect-[16/10]">
            {renderEmbed && media.embed_url ? (
              <iframe
                src={media.embed_url}
                title={`Official ${media.platform_display_name} player for ${media.title}`}
                className="h-full w-full border-0 bg-black"
                allow="autoplay; clipboard-write; encrypted-media; picture-in-picture; web-share"
                allowFullScreen
                loading="lazy"
              />
            ) : previewImageUrl && !thumbError ? (
              <>
                {!thumbLoaded && (
                  <div className="skeleton-shimmer absolute inset-0 bg-downly-bgSecondary" />
                )}
                <img
                  src={previewImageUrl}
                  alt={`Preview thumbnail for ${media.title}`}
                  referrerPolicy="no-referrer"
                  onLoad={() => setThumbLoaded(true)}
                  onError={() => setThumbError(true)}
                  loading="lazy"
                  className={`h-full w-full object-cover transition-all duration-500 ${
                    thumbLoaded ? "scale-100 opacity-100" : "scale-[1.02] opacity-0"
                  }`}
                />
                {media.embed_url && (
                  <button
                    type="button"
                    onClick={() => setShowEmbedPlayer(true)}
                    aria-label={`Play ${media.platform_display_name} preview on page`}
                    className="absolute inset-0 flex items-center justify-center bg-gradient-to-t from-black/60 via-black/10 to-transparent transition-colors hover:from-black/70"
                  >
                    <span className="inline-flex items-center gap-2 rounded-full border border-white/25 bg-black/65 px-4 py-2 text-xs font-semibold text-white shadow-lg backdrop-blur-md transition-transform duration-200 group-hover:scale-105">
                      <Play className="h-3.5 w-3.5 fill-white" />
                      Play Web Preview
                    </span>
                  </button>
                )}
              </>
            ) : (
              <div className="flex h-full w-full flex-col items-center justify-center gap-2.5 p-4 text-center text-downly-textSecondary">
                <span className="inline-flex h-12 w-12 items-center justify-center rounded-2xl border border-downly-border bg-downly-card">
                  {media.media_type === "image" ? (
                    <ImageIcon className="h-6 w-6 opacity-70" />
                  ) : (
                    <Film className="h-6 w-6 opacity-70" />
                  )}
                </span>
                <span className="text-xs">Preview image unavailable</span>
              </div>
            )}

            {media.duration_formatted && !renderEmbed && (
              <span className="absolute bottom-2.5 right-2.5 inline-flex items-center gap-1 rounded-lg border border-white/10 bg-black/80 px-2 py-1 font-mono text-[11px] font-medium text-white backdrop-blur-sm">
                <Clock className="h-3 w-3" />
                {media.duration_formatted}
              </span>
            )}
          </div>

          {media.thumbnail_download_token && (
            <div className="space-y-1.5">
              <button
                type="button"
                onClick={handleDownloadThumbnail}
                disabled={thumbDownloading}
                className="btn-secondary min-h-[38px] w-full px-3 py-2 text-xs"
              >
                {thumbDownloading ? (
                  <>
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    Saving Thumbnail...
                  </>
                ) : (
                  <>
                    <ImageDown className="h-3.5 w-3.5" />
                    Download Thumbnail
                  </>
                )}
              </button>
              {thumbDownloadedFilename && (
                <p
                  role="status"
                  className="flex items-start gap-1.5 rounded-lg border border-emerald-500/30 bg-emerald-500/[0.08] px-2.5 py-1.5 text-[11px] leading-snug text-emerald-700 dark:text-emerald-300"
                >
                  <CheckCircle2 className="mt-0.5 h-3 w-3 shrink-0" />
                  <span className="min-w-0 break-words">
                    Saved {thumbDownloadedFilename} to your device.
                  </span>
                </p>
              )}
              {thumbDownloadError && (
                <p
                  role="alert"
                  className="rounded-lg border border-rose-500/30 bg-rose-500/[0.07] px-2.5 py-1.5 text-[11px] leading-snug text-rose-600 dark:text-rose-300"
                >
                  {thumbDownloadError}
                </p>
              )}
            </div>
          )}

          {media.embed_url && previewImageUrl && !thumbError && (
            <div
              role="group"
              aria-label="Preview display mode"
              className="grid grid-cols-2 gap-1 rounded-xl border border-downly-border bg-downly-bgSecondary/80 p-1"
            >
              <button
                type="button"
                onClick={() => setShowEmbedPlayer(false)}
                className={`rounded-lg px-2.5 py-1.5 text-[11px] font-semibold transition-all ${
                  !renderEmbed
                    ? "bg-downly-card text-downly-text shadow-sm"
                    : "text-downly-textSecondary hover:text-downly-text"
                }`}
              >
                Thumbnail
              </button>
              <button
                type="button"
                onClick={() => setShowEmbedPlayer(true)}
                className={`rounded-lg px-2.5 py-1.5 text-[11px] font-semibold transition-all ${
                  renderEmbed
                    ? "bg-downly-card text-downly-text shadow-sm"
                    : "text-downly-textSecondary hover:text-downly-text"
                }`}
              >
                Web Player
              </button>
            </div>
          )}
        </div>

        {/* Metadata, Download Controls & Status */}
        <div className="flex min-w-0 flex-col gap-3">
          <div className="space-y-2">
            <h2
              title={media.title}
              className="line-clamp-2 break-words text-[17px] font-semibold leading-snug tracking-[-0.015em] text-downly-text sm:text-[19px]"
            >
              {media.title}
            </h2>

            <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 text-xs text-downly-textSecondary">
              {media.creator_name && (
                <div className="inline-flex min-w-0 items-center gap-1.5">
                  <span className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-downly-border bg-downly-bgSecondary">
                    <User className="h-3 w-3 text-downly-accent" />
                  </span>
                  {media.creator_url ? (
                    <a
                      href={media.creator_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="truncate font-medium transition-colors hover:text-downly-text hover:underline"
                    >
                      {media.creator_name}
                    </a>
                  ) : (
                    <span className="truncate font-medium text-downly-text">
                      {media.creator_name}
                    </span>
                  )}
                </div>
              )}

              {media.duration_formatted && (
                <div className="inline-flex items-center gap-1.5 rounded-full border border-downly-border/70 bg-downly-bgSecondary/60 px-2 py-0.5 font-mono text-[11px]">
                  <Clock className="h-3 w-3 text-downly-cyan" />
                  <span>{media.duration_formatted}</span>
                </div>
              )}

              <div className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/20 bg-emerald-500/[0.06] px-2 py-0.5 text-[10px] font-semibold uppercase tracking-[0.1em] text-emerald-700 dark:text-emerald-300">
                <ShieldCheck className="h-3 w-3" />
                Public link verified
              </div>
            </div>
          </div>

          {/* Download Options */}
          {hasFormats ? (
            <div className="space-y-2.5 rounded-2xl border border-downly-border/80 bg-downly-bgSecondary/55 p-3 sm:p-3.5">
              <div className="flex items-center justify-between gap-2">
                <label
                  htmlFor={formatSelectId}
                  className="inline-flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.16em] text-downly-textSecondary"
                >
                  <Download className="h-3.5 w-3.5 text-downly-accent" />
                  Download Format
                </label>
                {selectedFormat?.quality && (
                  <span className="rounded-md border border-downly-accent/25 bg-downly-accent/15 px-2 py-0.5 font-mono text-[10px] font-semibold text-downly-accent">
                    {selectedFormat.quality}
                  </span>
                )}
              </div>

              <div className="relative">
                <select
                  id={formatSelectId}
                  value={activeFormatId}
                  onChange={(event) => onSelectFormat(event.target.value)}
                  disabled={isDownloading}
                  className="min-h-[42px] w-full cursor-pointer appearance-none rounded-xl border border-downly-border bg-downly-card pl-3.5 pr-10 text-[13px] font-medium text-downly-text shadow-[inset_0_1px_0_0_rgba(255,255,255,0.03)] transition-colors hover:border-downly-accent/50 focus:border-downly-accent/70 focus:outline-none focus:ring-2 focus:ring-downly-accent/20 disabled:cursor-not-allowed disabled:opacity-70"
                >
                  {media.formats.map((format) => {
                    const labelParts = [
                      format.label,
                      format.quality,
                      format.file_size_bytes ? `~${formatBytes(format.file_size_bytes)}` : null,
                    ].filter(Boolean);
                    return (
                      <option
                        key={format.id}
                        value={format.id}
                        disabled={!format.downloadable || !format.download_token}
                      >
                        {labelParts.join(" · ")}
                      </option>
                    );
                  })}
                </select>
                <ChevronDown
                  aria-hidden="true"
                  className="pointer-events-none absolute right-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-downly-textSecondary"
                />
              </div>

              {selectedFormat && (
                <div className="space-y-1.5 text-[11px] leading-relaxed text-downly-textSecondary">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="rounded-md border border-downly-border/70 bg-downly-card/70 px-1.5 py-0.5 font-mono text-[10px] uppercase tracking-wide text-downly-textSecondary">
                      {selectedFormat.format}
                    </span>
                    {selectedFormat.mime_type && (
                      <span className="rounded-md border border-downly-border/70 bg-downly-card/70 px-1.5 py-0.5 font-mono text-[10px] text-downly-textSecondary">
                        {selectedFormat.mime_type}
                      </span>
                    )}
                    {selectedFormat.file_size_bytes ? (
                      <span className="rounded-md border border-downly-border/70 bg-downly-card/70 px-1.5 py-0.5 font-mono text-[10px] text-downly-textSecondary">
                        ~{formatBytes(selectedFormat.file_size_bytes)}
                      </span>
                    ) : null}
                  </div>
                  {selectedFormat.source_note && (
                    <p className="flex items-start gap-1.5 text-[11px] leading-relaxed">
                      <Info className="mt-0.5 h-3 w-3 shrink-0 text-downly-cyan" />
                      <span>{selectedFormat.source_note}</span>
                    </p>
                  )}
                </div>
              )}

              {formatUnavailable && !isDownloading && (
                <p
                  role="status"
                  className="flex items-start gap-2 rounded-xl border border-amber-500/30 bg-amber-500/[0.07] px-3 py-2 text-[11px] leading-relaxed text-amber-700 dark:text-amber-300"
                >
                  <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  <span>
                    This format is unavailable on the current server. Pick another available format
                    above to download.
                  </span>
                </p>
              )}

              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={onDownload}
                  disabled={!canDownloadSelected || isDownloading}
                  className="btn-primary min-h-[42px] flex-1 px-4 py-2.5 text-[13px] sm:flex-none sm:min-w-[156px]"
                >
                  {isDownloading ? (
                    <>
                      {isPaused ? (
                        <Pause className="h-4 w-4" />
                      ) : (
                        <Loader2 className="h-4 w-4 animate-spin" />
                      )}
                      {isPaused ? "Paused" : "Downloading..."}
                    </>
                  ) : isCompleted ? (
                    <>
                      <Download className="h-4 w-4" />
                      Download Again
                    </>
                  ) : (
                    <>
                      <Download className="h-4 w-4" />
                      Download
                    </>
                  )}
                </button>
                {isDownloading && !isPaused && (
                  <button
                    type="button"
                    onClick={onPause}
                    className="btn-secondary min-h-[42px] px-4 py-2.5 text-[13px]"
                  >
                    <Pause className="h-4 w-4" />
                    Pause
                  </button>
                )}
                {isDownloading && isPaused && (
                  <button
                    type="button"
                    onClick={onResume}
                    className="btn-primary min-h-[42px] px-4 py-2.5 text-[13px]"
                  >
                    <Play className="h-4 w-4" />
                    Resume
                  </button>
                )}
                {isDownloading && (
                  <button
                    type="button"
                    onClick={onCancel}
                    className="btn-secondary min-h-[42px] px-4 py-2.5 text-[13px]"
                  >
                    <X className="h-4 w-4" />
                    Cancel
                  </button>
                )}
              </div>

              {isDownloading && (
                <div
                  className="rounded-xl border border-downly-accent/25 bg-downly-card p-3.5 shadow-[0_16px_34px_-28px_rgba(124,92,252,0.9)]"
                  aria-live="polite"
                >
                  <div className="flex items-center justify-between gap-2 text-xs">
                    <span className="min-w-0 truncate font-medium text-downly-text">
                      {info?.statusText || (isPaused ? "Download paused." : "Downloading media…")}
                    </span>
                    <span className="flex shrink-0 items-center gap-1.5">
                      {isPaused && (
                        <span className="rounded-md border border-amber-500/30 bg-amber-500/10 px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-wide text-amber-600 dark:text-amber-300">
                          Paused
                        </span>
                      )}
                      <span className="rounded-md bg-downly-accent/15 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-downly-accent">
                        {progressValue}%
                      </span>
                    </span>
                  </div>
                  <div
                    role="progressbar"
                    aria-valuemin={0}
                    aria-valuemax={100}
                    aria-valuenow={progressValue}
                    aria-label="Download progress"
                    className="relative mt-2.5 h-2 overflow-hidden rounded-full bg-downly-bgSecondary"
                  >
                    <div
                      className={`h-full rounded-full bg-gradient-to-r from-[#7C5CFC] via-[#6D77F7] to-[#22D3EE] transition-[width] duration-300 ease-out ${
                        prefersReducedMotion || isPaused ? "" : "progress-sheen"
                      }`}
                      style={{ width: `${Math.max(progressValue, 4)}%` }}
                    />
                  </div>
                  {isPaused && (
                    <p className="mt-2 text-[11px] leading-relaxed text-downly-textSecondary">
                      Partial data is kept safe. Press Resume to continue where the download stopped.
                    </p>
                  )}
                  {hasProgressMeta && (
                    <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-[11px] text-downly-textSecondary">
                      {downloadedText && <span>{downloadedText}</span>}
                      {speedText && <span>{speedText}</span>}
                      {etaText && <span>{etaText}</span>}
                    </div>
                  )}
                </div>
              )}

              {isCompleted && !isDownloading && (
                <div
                  role="status"
                  className="flex items-start gap-2.5 rounded-xl border border-emerald-500/30 bg-emerald-500/[0.08] p-3 text-xs leading-relaxed"
                >
                  <span className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-emerald-500/25 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400">
                    <CheckCircle2 className="h-4 w-4" />
                  </span>
                  <div className="min-w-0 flex-1">
                    <p className="font-semibold text-emerald-700 dark:text-emerald-300">
                      Download complete
                    </p>
                    <p className="mt-0.5 break-words text-downly-textSecondary">
                      {downloadedFilename
                        ? savedToLibrary
                          ? `Saved ${downloadedFilename} to Recent Downloads.`
                          : `Saved ${downloadedFilename} to your device.`
                        : "Your file was saved to your device."}
                    </p>
                    {savedToLibrary && (
                      <p className="mt-1.5 inline-flex items-center gap-1.5 rounded-md border border-emerald-500/25 bg-emerald-500/10 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-[0.12em] text-emerald-700 dark:text-emerald-300">
                        <FolderDown className="h-3 w-3" />
                        Stored in DOWNLY Downloads
                      </p>
                    )}
                  </div>
                </div>
              )}

              {downloadError && !isDownloading && (
                <div
                  role="alert"
                  className="flex items-start gap-2.5 rounded-xl border border-rose-500/30 bg-rose-500/[0.07] p-3 text-xs leading-relaxed"
                >
                  <span className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-rose-500/25 bg-rose-500/10 text-rose-500 dark:text-rose-400">
                    <AlertTriangle className="h-4 w-4" />
                  </span>
                  <div className="min-w-0 flex-1 space-y-1.5">
                    <p className="font-semibold text-rose-600 dark:text-rose-300">
                      {downloadError.message}
                    </p>
                    {downloadError.detail && (
                      <p className="text-downly-textSecondary">{downloadError.detail}</p>
                    )}
                    <div className="flex flex-wrap gap-2 pt-0.5">
                      <button
                        type="button"
                        onClick={onRetry}
                        className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border border-downly-border bg-downly-card px-3 py-1.5 text-xs font-semibold text-downly-text transition-colors hover:border-downly-accent/50 hover:bg-downly-cardHover"
                      >
                        <RotateCcw className="h-3 w-3" />
                        Retry
                      </button>
                      <button
                        type="button"
                        onClick={onRefetch}
                        className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border border-downly-border bg-downly-card px-3 py-1.5 text-xs font-semibold text-downly-textSecondary transition-colors hover:border-downly-accent/50 hover:text-downly-text"
                      >
                        <RefreshCw className="h-3 w-3" />
                        Refresh Formats
                      </button>
                    </div>
                  </div>
                </div>
              )}
            </div>
          ) : (
            <div className="rounded-2xl border border-downly-border bg-downly-bgSecondary/55 p-4">
              <p className="flex items-center gap-2 text-[10px] font-semibold uppercase tracking-[0.16em] text-downly-textSecondary">
                <Download className="h-3.5 w-3.5 text-downly-accent" />
                Download
              </p>
              <p className="mt-2 text-xs leading-relaxed text-downly-textSecondary">
                Direct downloads are not available for this link right now — either the extraction
                engine is disabled on this server or no downloadable public format was exposed.
                Preview details are shown where the platform exposes them publicly.
              </p>
            </div>
          )}
        </div>
      </div>

      {/* Honest Platform Limitation Disclosure */}
      {media.limitation_reason && (
        <div className="relative mt-3.5 flex items-start gap-2.5 rounded-xl border border-amber-500/25 bg-amber-500/[0.05] p-3 text-[11px] leading-relaxed text-downly-textSecondary">
          <span className="mt-0.5 inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-lg border border-amber-500/25 bg-amber-500/10 text-amber-600 dark:text-amber-400">
            <Info className="h-3.5 w-3.5" />
          </span>
          <p className="min-w-0">{media.limitation_reason}</p>
        </div>
      )}
    </motion.section>
  );
};
