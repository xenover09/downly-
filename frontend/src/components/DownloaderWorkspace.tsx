import React, { useEffect, useRef, useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import {
  AlertTriangle,
  ArrowRight,
  ClipboardPaste,
  Link2,
  Loader2,
  ShieldAlert,
  WifiOff,
  X,
} from "lucide-react";
import { useMediaDownloader } from "../hooks/useMediaDownloader";
import type { PlatformName } from "../types/media";
import {
  InstagramIcon,
  FacebookIcon,
  PLATFORM_META,
  PinterestIcon,
  PlatformIcon,
  TikTokIcon,
  YouTubeIcon,
} from "./BrandIcons";
import { MediaResultCard } from "./MediaResultCard";
import { ToastContainer } from "./ToastContainer";

interface DownloaderWorkspaceProps {
  /** Notifies the host page when a fetch/result/error is occupying the workspace. */
  onActivityChange?: (active: boolean) => void;
}

const PLATFORM_HINT: Record<PlatformName, string> = {
  youtube: "youtube.com, youtu.be — Public video/audio formats and thumbnail downloads",
  instagram: "instagram.com — Public Posts and Reels: download formats when publicly available",
  pinterest: "pinterest.com, pin.it — Public Pin images and video covers when available",
  facebook: "facebook.com, fb.watch — Public video and Reel downloads when available",
  tiktok: "tiktok.com, vm.tiktok.com, vt.tiktok.com — Public video and photo posts with cover downloads",
};

const PLATFORM_BUTTONS = [
  { id: "youtube" as PlatformName, label: "YouTube", Icon: YouTubeIcon },
  { id: "instagram" as PlatformName, label: "Instagram", Icon: InstagramIcon },
  { id: "pinterest" as PlatformName, label: "Pinterest", Icon: PinterestIcon },
  { id: "facebook" as PlatformName, label: "Facebook", Icon: FacebookIcon },
  { id: "tiktok" as PlatformName, label: "TikTok", Icon: TikTokIcon },
] as const;

export const DownloaderWorkspace: React.FC<DownloaderWorkspaceProps> = ({ onActivityChange }) => {
  const prefersReducedMotion = useReducedMotion();
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [activeHintPlatform, setActiveHintPlatform] = useState<PlatformName | null>(null);
  const {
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
  } = useMediaDownloader();

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "/" || event.metaKey || event.ctrlKey || event.altKey) return;
      const target = event.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.isContentEditable)
      ) {
        return;
      }
      event.preventDefault();
      inputRef.current?.focus();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const handleSubmit = (event: React.FormEvent) => {
    event.preventDefault();
    void fetchMedia();
  };

  const isLoading = uxState === "loading" || uxState === "validating";
  const hasErrorState =
    uxState === "invalid_url" ||
    uxState === "unsupported_url" ||
    uxState === "network_error" ||
    uxState === "server_error" ||
    (uxState === "download_unavailable" && !mediaResult);
  const showIdle = !isLoading && !(hasErrorState && errorMessage) && !mediaResult;
  const workspaceActive = !showIdle;

  useEffect(() => {
    onActivityChange?.(workspaceActive);
  }, [onActivityChange, workspaceActive]);

  useEffect(() => {
    return () => onActivityChange?.(false);
  }, [onActivityChange]);

  return (
    <>
      <div className="mx-auto flex h-full min-h-0 w-full max-w-[900px] flex-col gap-2.5">
        {/* Command bar: compact two-row card (URL input + action toolbar) */}
        <motion.form
          onSubmit={handleSubmit}
          initial={prefersReducedMotion ? { opacity: 0 } : { opacity: 0, y: 10 }}
          animate={prefersReducedMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
          transition={{ duration: 0.3, delay: 0.04 }}
          className="relative mx-auto w-full max-w-[800px] shrink-0"
        >
          <div className="gradient-border-subtle relative overflow-hidden rounded-2xl border border-downly-border bg-downly-card/90 p-2.5 shadow-downly-card backdrop-blur-xl transition-shadow duration-300 focus-within:shadow-downly-glow">
            <div
              aria-hidden="true"
              className="pointer-events-none absolute inset-x-12 top-0 h-px bg-gradient-to-r from-transparent via-downly-accent/80 to-transparent"
            />
            <div
              aria-hidden="true"
              className="pointer-events-none absolute -right-16 -top-20 h-36 w-36 rounded-full bg-downly-accent/10 blur-3xl"
            />
            <div
              aria-hidden="true"
              className="pointer-events-none absolute -bottom-24 -left-14 h-36 w-36 rounded-full bg-downly-cyan/[0.07] blur-3xl"
            />

            <div className="relative flex flex-col gap-1.5">
              {/* URL Input Row */}
              <div className="relative flex items-center">
                <div className="pointer-events-none absolute left-2 z-10 flex h-8 w-8 items-center justify-center rounded-lg border border-downly-accent/20 bg-downly-accent/[0.08]">
                  {detectedPlatform ? (
                    <PlatformIcon platform={detectedPlatform} className="h-[18px] w-[18px]" />
                  ) : (
                    <Link2 className="h-4 w-4 text-downly-accent" />
                  )}
                </div>

                <input
                  ref={inputRef}
                  type="url"
                  inputMode="url"
                  value={urlInput}
                  onChange={(e) => handleUrlChange(e.target.value)}
                  placeholder="Paste a YouTube, Instagram, Pinterest, Facebook, or TikTok link..."
                  aria-label="Media URL"
                  autoComplete="off"
                  spellCheck={false}
                  className="min-h-[42px] w-full rounded-xl border border-downly-border bg-downly-bgSecondary/85 pl-[2.9rem] pr-[6.3rem] text-sm text-downly-text shadow-[inset_0_1px_3px_rgba(0,0,0,0.22)] placeholder:text-downly-textSecondary/65 transition-all duration-200 focus:border-downly-accent/70 focus:bg-downly-bgSecondary focus:shadow-[0_0_0_3px_var(--downly-ring)] focus:outline-none sm:pr-[8rem]"
                />

                <div className="absolute right-1.5 z-10 flex items-center gap-1">
                  {!urlInput && (
                    <kbd
                      title="Press / to focus"
                      className="hidden h-6 w-6 items-center justify-center rounded-md border border-downly-border bg-downly-card font-mono text-[11px] text-downly-textSecondary sm:inline-flex"
                    >
                      /
                    </kbd>
                  )}
                  {urlInput ? (
                    <button
                      type="button"
                      onClick={clearInput}
                      aria-label="Clear URL input"
                      title="Clear"
                      className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-downly-textSecondary transition-colors hover:bg-downly-cardHover hover:text-downly-text"
                    >
                      <X className="h-4 w-4" />
                    </button>
                  ) : null}

                  <button
                    type="button"
                    onClick={() => void pasteFromClipboard()}
                    aria-label="Paste URL from clipboard"
                    title="Paste URL"
                    className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-downly-border bg-downly-card px-2.5 text-xs font-medium text-downly-textSecondary transition-all hover:border-downly-accent/50 hover:text-downly-text"
                  >
                    <ClipboardPaste className="h-3.5 w-3.5" />
                    <span className="hidden sm:inline">Paste</span>
                  </button>
                </div>
              </div>

              {/* Bottom Toolbar: Detected Platform Pill + Fetch Media Button */}
              <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                <div
                  className="flex min-h-[26px] min-w-0 items-center gap-2 px-1"
                  aria-live="polite"
                >
                  {detectedPlatform ? (
                    <motion.span
                      initial={{ opacity: 0, scale: 0.95 }}
                      animate={{ opacity: 1, scale: 1 }}
                      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-medium ${PLATFORM_META[detectedPlatform].badgeClass}`}
                    >
                      <PlatformIcon platform={detectedPlatform} className="h-3.5 w-3.5" />
                      Detected: {PLATFORM_META[detectedPlatform].name}
                    </motion.span>
                  ) : uxState === "url_entered" ? (
                    <span className="inline-flex items-center gap-1.5 text-[11px] text-downly-textSecondary sm:text-xs">
                      <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-amber-400" />
                      Enter a valid link from YouTube, Instagram, Pinterest, Facebook, or TikTok
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1.5 text-[11px] text-downly-textSecondary sm:text-xs">
                      <span className="pulse-dot h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-400" />
                      Automatic platform &amp; security verification enabled
                    </span>
                  )}
                </div>

                <motion.button
                  type="submit"
                  disabled={isLoading}
                  whileTap={prefersReducedMotion ? undefined : { scale: 0.98 }}
                  className="btn-primary min-h-[36px] w-full rounded-xl px-4 py-1.5 text-[13px] sm:w-auto sm:min-w-[132px]"
                >
                  {isLoading ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" />
                      Fetching Media...
                    </>
                  ) : (
                    <>
                      Get Media
                      <ArrowRight className="h-4 w-4" />
                    </>
                  )}
                </motion.button>
              </div>
            </div>
          </div>
        </motion.form>

        {/* Supported Platform Icons Row (only while the workspace is idle) */}
        <div className={`shrink-0 space-y-1.5 ${showIdle ? "" : "hidden"}`}>
          <div className="flex flex-wrap items-center justify-center gap-1.5 sm:gap-2">
            {PLATFORM_BUTTONS.map(({ id, label, Icon }) => {
              const isSelected = activeHintPlatform === id || detectedPlatform === id;
              return (
                <button
                  key={id}
                  type="button"
                  onClick={() => setActiveHintPlatform((prev) => (prev === id ? null : id))}
                  aria-pressed={activeHintPlatform === id}
                  className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-[11px] font-medium transition-all duration-200 ${
                    isSelected
                      ? "border-downly-accent/50 bg-downly-card text-downly-text shadow-[0_0_22px_-12px_rgba(124,92,252,0.9)]"
                      : "border-downly-border/80 bg-downly-card/55 text-downly-textSecondary hover:-translate-y-0.5 hover:border-downly-accent/35 hover:text-downly-text"
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" />
                  <span>{label}</span>
                </button>
              );
            })}
          </div>

          <AnimatePresence>
            {activeHintPlatform && (
              <motion.p
                key={activeHintPlatform}
                initial={prefersReducedMotion ? { opacity: 0 } : { opacity: 0, y: -4 }}
                animate={prefersReducedMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
                exit={{ opacity: 0 }}
                transition={{ duration: 0.16 }}
                className="mx-auto w-fit max-w-full rounded-full border border-downly-border/70 bg-downly-card/60 px-3.5 py-1 text-center font-mono text-[11px] text-downly-textSecondary"
              >
                {PLATFORM_HINT[activeHintPlatform]}
              </motion.p>
            )}
          </AnimatePresence>
        </div>

        {/* Scrollable Result / Status Area (Home stays download-only when idle) */}
        <div className="thin-scrollbar relative min-h-0 flex-1 overflow-y-auto pr-0.5">
          {isLoading && (
            <motion.div
              key="loading-skeleton"
              initial={prefersReducedMotion ? { opacity: 0 } : { opacity: 0, y: 8 }}
              animate={prefersReducedMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
              className="rounded-2xl border border-downly-border bg-downly-card p-4 shadow-downly-card sm:p-5"
              aria-live="polite"
            >
              <div className="flex items-center gap-3 text-sm text-downly-textSecondary">
                <span className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-downly-accent/20 bg-downly-accent/10">
                  <Loader2 className="h-4 w-4 animate-spin text-downly-accent" />
                </span>
                <span>
                  Checking URL safety and extracting available formats
                  {detectedPlatform ? ` from ${PLATFORM_META[detectedPlatform].name}` : ""}...
                </span>
              </div>
              <div className="mt-4 grid gap-5 md:grid-cols-[220px_1fr]">
                <div className="skeleton-shimmer h-36 rounded-xl bg-downly-bgSecondary" />
                <div className="space-y-3">
                  <div className="skeleton-shimmer h-5 w-3/4 rounded bg-downly-bgSecondary" />
                  <div className="skeleton-shimmer h-4 w-1/2 rounded bg-downly-bgSecondary" />
                  <div className="skeleton-shimmer h-11 w-full rounded-xl bg-downly-bgSecondary" />
                </div>
              </div>
            </motion.div>
          )}

          {hasErrorState && errorMessage && !isLoading && (
            <motion.div
              key="error-panel"
              role="alert"
              initial={prefersReducedMotion ? { opacity: 0 } : { opacity: 0, y: 8 }}
              animate={prefersReducedMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
              className="flex items-start gap-3.5 rounded-2xl border border-rose-500/30 bg-rose-500/[0.06] p-4 sm:p-5"
            >
              <span
                className={`inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border ${
                  uxState === "unsupported_url"
                    ? "border-amber-500/30 bg-amber-500/10 text-amber-500 dark:text-amber-400"
                    : "border-rose-500/30 bg-rose-500/10 text-rose-500 dark:text-rose-400"
                }`}
              >
                {uxState === "network_error" ? (
                  <WifiOff className="h-4 w-4" />
                ) : uxState === "unsupported_url" ? (
                  <ShieldAlert className="h-4 w-4" />
                ) : (
                  <AlertTriangle className="h-4 w-4" />
                )}
              </span>
              <div className="space-y-1 pt-0.5">
                <p className="text-sm font-semibold text-downly-text">{errorMessage}</p>
                {errorDetail && (
                  <p className="text-xs leading-relaxed text-downly-textSecondary">{errorDetail}</p>
                )}
              </div>
            </motion.div>
          )}

          {mediaResult && !isLoading && (
            <MediaResultCard
              key={mediaResult.canonical_url}
              media={mediaResult}
              downloadsAvailable={downloadsAvailable}
              selectedFormat={selectedFormat}
              selectedFormatId={selectedFormatId}
              uxState={uxState}
              downloadProgress={downloadProgress}
              downloadProgressInfo={downloadProgressInfo}
              downloadError={downloadError}
              isPaused={isPaused}
              downloadedFilename={downloadedFilename}
              savedToLibrary={savedToLibrary}
              onSelectFormat={selectFormat}
              onDownload={() => void triggerDownload()}
              onPause={() => void pauseDownload()}
              onResume={() => void resumeDownload()}
              onCancel={cancelDownload}
              onRetry={() => void retryDownload()}
              onRefetch={() => void fetchMedia()}
            />
          )}
        </div>
      </div>

      <ToastContainer toasts={toasts} onDismiss={dismissToast} />
    </>
  );
};
