import React, { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle,
  ArrowRight,
  Clock3,
  ExternalLink,
  FileAudio,
  FileImage,
  FileVideo,
  FolderDown,
  FolderOpen,
  HardDrive,
  Layers,
  Loader2,
  RefreshCw,
  Trash2,
  X,
} from "lucide-react";
import { PLATFORM_META, PlatformIcon } from "../components/BrandIcons";
import { BackButton } from "../components/BackButton";
import {
  deleteLibraryEntry,
  fetchLibrary,
  openLibraryEntry,
  openLibraryFolder,
  revealLibraryEntry,
} from "../services/api";
import type { LibraryEntry, LibraryListResponse, PlatformName } from "../types/media";
import { formatBytes } from "../utils/format";
import { notifyLibraryUpdated } from "../utils/preferences";

const KNOWN_PLATFORMS: PlatformName[] = [
  "youtube",
  "instagram",
  "pinterest",
  "facebook",
  "tiktok",
];

/** Order of the per-platform history buttons on the left rail. */
const FILTER_PLATFORMS: PlatformName[] = [
  "youtube",
  "tiktok",
  "instagram",
  "pinterest",
  "facebook",
];

type PlatformFilter = "all" | PlatformName;

function asKnownPlatform(value: string): PlatformName | null {
  return (KNOWN_PLATFORMS as string[]).includes(value) ? (value as PlatformName) : null;
}

function MediaTypeGlyph({ mimeType, className }: { mimeType: string; className?: string }) {
  const mime = (mimeType || "").toLowerCase();
  if (mime.startsWith("audio/")) return <FileAudio className={className} />;
  if (mime.startsWith("image/")) return <FileImage className={className} />;
  return <FileVideo className={className} />;
}

function formatSavedAt(epochSeconds: number): string {
  if (!Number.isFinite(epochSeconds) || epochSeconds <= 0) return "";
  try {
    return new Date(epochSeconds * 1000).toLocaleString(undefined, {
      day: "numeric",
      month: "short",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return "";
  }
}

interface Notice {
  type: "error" | "success";
  text: string;
}

export const RecentDownloadsPage: React.FC = () => {
  const [library, setLibrary] = useState<LibraryListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [pendingAction, setPendingAction] = useState<string | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [platformFilter, setPlatformFilter] = useState<PlatformFilter>("all");

  const loadLibrary = useCallback(async (showSpinner = false) => {
    if (showSpinner) setLoading(true);
    try {
      const data = await fetchLibrary();
      setLibrary(data);
      setError(null);
    } catch (err) {
      setError(
        err instanceof Error && err.message
          ? err.message
          : "Could not load recent downloads from this PC."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadLibrary(true);
  }, [loadLibrary]);

  const runAction = useCallback(
    async (key: string, action: () => Promise<void>, refreshAfter = false) => {
      setPendingAction(key);
      setNotice(null);
      try {
        await action();
        if (refreshAfter) {
          notifyLibraryUpdated();
          await loadLibrary(false);
        }
      } catch (err) {
        setNotice({
          type: "error",
          text: err instanceof Error && err.message ? err.message : "The action could not be completed.",
        });
      } finally {
        setPendingAction(null);
      }
    },
    [loadLibrary]
  );

  const handleOpenFolder = () => {
    void runAction("open-folder", () => openLibraryFolder(), true);
  };

  const handleOpenEntry = (entry: LibraryEntry) => {
    void runAction(`open:${entry.id}`, () => openLibraryEntry(entry.id));
  };

  const handleRevealEntry = (entry: LibraryEntry) => {
    void runAction(`reveal:${entry.id}`, () => revealLibraryEntry(entry.id));
  };

  const handleDeleteEntry = (entry: LibraryEntry) => {
    void runAction(
      `delete:${entry.id}`,
      async () => {
        await deleteLibraryEntry(entry.id);
        setConfirmDeleteId(null);
        setNotice({ type: "success", text: `Deleted ${entry.filename} from your PC.` });
      },
      true
    );
  };

  const entries = library?.entries ?? [];
  const totalBytes =
    library?.total_bytes ?? entries.reduce((sum, entry) => sum + (entry.size_bytes || 0), 0);
  const busy = pendingAction !== null;

  const platformCounts = KNOWN_PLATFORMS.reduce<Record<PlatformName, number>>(
    (counts, platform) => {
      counts[platform] = entries.filter((entry) => entry.platform === platform).length;
      return counts;
    },
    { youtube: 0, instagram: 0, pinterest: 0, facebook: 0, tiktok: 0 }
  );
  const visibleEntries =
    platformFilter === "all" ? entries : entries.filter((entry) => entry.platform === platformFilter);
  const activeFilterLabel = platformFilter === "all" ? "All" : PLATFORM_META[platformFilter].name;
  const filterOptions: Array<{
    id: PlatformFilter;
    label: string;
    count: number;
    icon: React.ReactNode;
  }> = [
    {
      id: "all",
      label: "All",
      count: entries.length,
      icon: <Layers className="h-3.5 w-3.5" />,
    },
    ...FILTER_PLATFORMS.map((platform) => ({
      id: platform as PlatformFilter,
      label: PLATFORM_META[platform].name,
      count: platformCounts[platform],
      icon: <PlatformIcon platform={platform} className="h-3.5 w-3.5" />,
    })),
  ];

  return (
    <div className="flex h-full min-h-0 flex-col overflow-hidden px-4 py-4 sm:px-6 sm:py-5">
      <div className="mx-auto flex h-full min-h-0 w-full max-w-5xl flex-col gap-3">
        <div className="flex shrink-0 items-center">
          <BackButton />
        </div>

        {/* Library hero band with actions + folder path */}
        <section className="relative shrink-0 overflow-hidden rounded-2xl border border-downly-border bg-downly-card/85 p-4 shadow-downly-card sm:p-5">
          <div
            aria-hidden="true"
            className="pointer-events-none absolute -right-20 -top-24 h-48 w-48 rounded-full bg-downly-accent/10 blur-3xl"
          />
          <div
            aria-hidden="true"
            className="pointer-events-none absolute -bottom-24 left-1/3 h-40 w-40 rounded-full bg-downly-cyan/[0.07] blur-3xl"
          />

          <div className="relative flex flex-wrap items-start justify-between gap-3 sm:flex-nowrap">
            <div className="min-w-0 flex-1">
              <span className="inline-flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.18em] text-downly-accent">
                <FolderDown className="h-3.5 w-3.5" />
                Local Library
              </span>
              <h1 className="mt-1.5 text-xl font-bold tracking-[-0.025em] text-downly-text sm:text-2xl">
                Recent Downloads
              </h1>
              <p className="mt-1 max-w-lg text-xs leading-relaxed text-downly-textSecondary sm:text-[13px]">
                Files you downloaded are saved on this PC. Open, play, or manage them here.
              </p>
            </div>
            <div className="flex shrink-0 items-center gap-2">
              <button
                type="button"
                onClick={() => void loadLibrary(false)}
                disabled={busy || loading}
                className="btn-secondary min-h-[38px] px-3.5 py-2 text-xs"
              >
                <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
                Refresh
              </button>
              <button
                type="button"
                onClick={handleOpenFolder}
                disabled={busy}
                className="btn-primary min-h-[38px] px-3.5 py-2 text-xs"
              >
                {pendingAction === "open-folder" ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <FolderOpen className="h-3.5 w-3.5" />
                )}
                Open Folder
              </button>
            </div>
          </div>

          <div className="relative mt-3.5 flex flex-wrap items-center gap-x-3 gap-y-2 rounded-xl border border-downly-border/70 bg-downly-bgSecondary/60 px-3.5 py-2.5">
            <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-downly-accent/25 bg-downly-accent/10 text-downly-accent">
              <HardDrive className="h-4 w-4" />
            </span>
            <div className="min-w-0 flex-1 basis-52">
              <p className="text-[9px] font-semibold uppercase tracking-[0.16em] text-downly-textSecondary/80">
                DOWNLY Downloads folder
              </p>
              <p
                className="truncate font-mono text-[11px] text-downly-text"
                title={library?.downloads_dir || undefined}
              >
                {library?.downloads_dir || "Resolving local folder…"}
              </p>
            </div>
            {entries.length > 0 && (
              <span className="shrink-0 rounded-full border border-downly-border bg-downly-card px-2.5 py-1 text-[11px] font-semibold text-downly-text">
                {entries.length} {entries.length === 1 ? "file" : "files"}
                {totalBytes > 0 ? ` · ${formatBytes(totalBytes)}` : ""}
              </span>
            )}
          </div>
        </section>

        {notice && (
          <div
            role={notice.type === "error" ? "alert" : "status"}
            className={`flex shrink-0 items-center justify-between gap-3 rounded-xl border px-3.5 py-2.5 text-xs ${
              notice.type === "error"
                ? "border-rose-500/30 bg-rose-500/[0.07] text-rose-600 dark:text-rose-300"
                : "border-emerald-500/30 bg-emerald-500/[0.07] text-emerald-700 dark:text-emerald-300"
            }`}
          >
            <span className="flex items-center gap-2">
              {notice.type === "error" && <AlertTriangle className="h-3.5 w-3.5 shrink-0" />}
              {notice.text}
            </span>
            <button
              type="button"
              onClick={() => setNotice(null)}
              aria-label="Dismiss message"
              className="rounded-md p-1 opacity-70 transition-opacity hover:opacity-100"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        )}

        {/* Platform filter rail + scrollable list region */}
        <div className="flex min-h-0 flex-1 gap-2.5 sm:gap-3">
          <nav
            aria-label="Filter downloads by platform"
            className="thin-scrollbar flex max-h-full w-[148px] shrink-0 flex-col gap-1.5 self-start overflow-y-auto pb-1 pr-0.5 sm:w-[166px]"
          >
            {filterOptions.map((option) => {
              const isActive = platformFilter === option.id;
              return (
                <button
                  key={option.id}
                  type="button"
                  onClick={() => setPlatformFilter(option.id)}
                  aria-pressed={isActive}
                  className={`group flex w-full items-center gap-2 rounded-xl border px-2 py-2 text-left text-xs font-medium transition-all duration-200 ${
                    isActive
                      ? "border-downly-accent/45 bg-downly-accent/10 text-downly-text shadow-[0_0_22px_-14px_rgba(124,92,252,0.9)]"
                      : "border-downly-border/80 bg-downly-card/70 text-downly-textSecondary hover:border-downly-accent/35 hover:bg-downly-card hover:text-downly-text"
                  }`}
                >
                  <span
                    className={`inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-lg border ${
                      isActive
                        ? "border-downly-accent/35 bg-downly-accent/15 text-downly-text"
                        : "border-downly-border bg-downly-bgSecondary/70"
                    }`}
                  >
                    {option.icon}
                  </span>
                  <span className="min-w-0 flex-1 truncate">{option.label}</span>
                  <span
                    className={`rounded-full px-1.5 py-0.5 text-[10px] font-semibold tabular-nums ${
                      isActive
                        ? "bg-downly-accent/20 text-downly-text"
                        : "bg-downly-bgSecondary text-downly-textSecondary"
                    }`}
                  >
                    {option.count}
                  </span>
                </button>
              );
            })}
          </nav>

          <div className="thin-scrollbar min-h-0 min-w-0 flex-1 overflow-y-auto pr-1">
          {loading && !library ? (
            <div className="space-y-2.5" aria-live="polite" aria-label="Loading recent downloads">
              {[0, 1, 2].map((index) => (
                <div
                  key={index}
                  className="flex items-center gap-3 rounded-2xl border border-downly-border bg-downly-card/70 p-3.5"
                >
                  <div className="skeleton-shimmer h-11 w-11 shrink-0 rounded-xl bg-downly-bgSecondary" />
                  <div className="flex-1 space-y-2">
                    <div className="skeleton-shimmer h-4 w-2/5 rounded bg-downly-bgSecondary" />
                    <div className="skeleton-shimmer h-3 w-3/5 rounded bg-downly-bgSecondary" />
                  </div>
                </div>
              ))}
            </div>
          ) : error && !library ? (
            <div
              role="alert"
              className="flex h-full min-h-[220px] flex-col items-center justify-center rounded-2xl border border-rose-500/25 bg-rose-500/[0.05] p-8 text-center"
            >
              <span className="inline-flex h-12 w-12 items-center justify-center rounded-2xl border border-rose-500/25 bg-rose-500/10 text-rose-500 dark:text-rose-400">
                <AlertTriangle className="h-5 w-5" />
              </span>
              <h2 className="mt-4 text-base font-semibold text-downly-text">
                Recent downloads unavailable
              </h2>
              <p className="mt-1.5 max-w-sm text-xs leading-relaxed text-downly-textSecondary">
                {error}
              </p>
              <button
                type="button"
                onClick={() => void loadLibrary(true)}
                className="btn-secondary mt-5 min-h-[38px] px-4 py-2 text-xs"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                Try Again
              </button>
            </div>
          ) : entries.length > 0 ? (
            visibleEntries.length > 0 ? (
              <ul className="space-y-2.5 pb-1" aria-label="Recent downloaded files">
                {visibleEntries.map((entry) => {
                const knownPlatform = asKnownPlatform(entry.platform);
                const platformLabel = knownPlatform
                  ? PLATFORM_META[knownPlatform].name
                  : entry.platform || "Media";
                const deleting = pendingAction === `delete:${entry.id}`;
                const isConfirming = confirmDeleteId === entry.id;
                return (
                  <li key={entry.id}>
                    <div className="group relative flex flex-wrap items-center gap-3 overflow-hidden rounded-2xl border border-downly-border bg-downly-card/85 p-3 shadow-downly-card transition-all duration-200 hover:border-downly-accent/35 hover:bg-downly-card sm:flex-nowrap sm:p-3.5">
                      <span
                        aria-hidden="true"
                        className="pointer-events-none absolute inset-y-0 left-0 w-[3px] bg-gradient-to-b from-downly-accent via-downly-accent2 to-downly-cyan opacity-0 transition-opacity duration-200 group-hover:opacity-100"
                      />

                      <span className="relative inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border border-downly-border bg-gradient-to-br from-downly-bgSecondary to-downly-card text-downly-text shadow-[inset_0_1px_0_0_rgba(255,255,255,0.04)]">
                        {knownPlatform ? (
                          <PlatformIcon platform={knownPlatform} className="h-5 w-5" />
                        ) : (
                          <FolderDown className="h-5 w-5 text-downly-accent" />
                        )}
                        <span
                          aria-hidden="true"
                          className="absolute -bottom-1 -right-1 inline-flex h-5 w-5 items-center justify-center rounded-md border border-downly-border bg-downly-card text-downly-textSecondary"
                        >
                          <MediaTypeGlyph mimeType={entry.mime_type} className="h-3 w-3" />
                        </span>
                      </span>

                      <div className="min-w-0 flex-1">
                        <p
                          className="truncate text-[13.5px] font-semibold text-downly-text"
                          title={entry.title}
                        >
                          {entry.title}
                        </p>
                        <p
                          className="mt-0.5 w-fit max-w-full truncate rounded-md border border-downly-border/70 bg-downly-bgSecondary/60 px-1.5 py-0.5 font-mono text-[10.5px] text-downly-textSecondary"
                          title={entry.filename}
                        >
                          {entry.filename}
                        </p>
                        <div className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] text-downly-textSecondary">
                          <span className="inline-flex items-center gap-1.5 font-semibold text-downly-text">
                            {knownPlatform && (
                              <PlatformIcon platform={knownPlatform} className="h-3 w-3" />
                            )}
                            {platformLabel}
                          </span>
                          {entry.size_bytes > 0 && (
                            <>
                              <span aria-hidden="true" className="opacity-50">
                                •
                              </span>
                              <span className="font-mono text-[10.5px] font-medium text-downly-text">
                                {formatBytes(entry.size_bytes)}
                              </span>
                            </>
                          )}
                          {entry.saved_at > 0 && (
                            <>
                              <span aria-hidden="true" className="opacity-50">
                                •
                              </span>
                              <span className="inline-flex items-center gap-1">
                                <Clock3 className="h-3 w-3" />
                                {formatSavedAt(entry.saved_at)}
                              </span>
                            </>
                          )}
                        </div>
                      </div>

                      <div className="flex w-full shrink-0 flex-wrap items-center justify-end gap-1.5 sm:w-auto sm:flex-nowrap">
                        <button
                          type="button"
                          onClick={() => handleOpenEntry(entry)}
                          disabled={busy}
                          aria-label={`Open ${entry.filename}`}
                          title="Open file"
                          className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-downly-accent/30 bg-downly-accent/10 px-3 text-xs font-semibold text-downly-text transition-colors hover:border-downly-accent/60 hover:bg-downly-accent/15 disabled:opacity-60"
                        >
                          {pendingAction === `open:${entry.id}` ? (
                            <Loader2 className="h-3.5 w-3.5 animate-spin" />
                          ) : (
                            <ExternalLink className="h-3.5 w-3.5" />
                          )}
                          Open
                        </button>
                        <button
                          type="button"
                          onClick={() => handleRevealEntry(entry)}
                          disabled={busy}
                          aria-label={`Show ${entry.filename} in folder`}
                          title="Show in folder"
                          className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-downly-border bg-downly-bgSecondary/70 text-downly-textSecondary transition-colors hover:border-downly-accent/50 hover:text-downly-text disabled:opacity-60"
                        >
                          {pendingAction === `reveal:${entry.id}` ? (
                            <Loader2 className="h-3.5 w-3.5 animate-spin" />
                          ) : (
                            <FolderOpen className="h-3.5 w-3.5" />
                          )}
                        </button>
                        {isConfirming ? (
                          <>
                            <button
                              type="button"
                              onClick={() => handleDeleteEntry(entry)}
                              disabled={busy}
                              aria-label={`Confirm delete ${entry.filename}`}
                              className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-500/10 px-2.5 text-xs font-semibold text-rose-600 transition-colors hover:bg-rose-500/15 disabled:opacity-60 dark:text-rose-300"
                            >
                              {deleting ? (
                                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                              ) : (
                                <Trash2 className="h-3.5 w-3.5" />
                              )}
                              Confirm delete
                            </button>
                            <button
                              type="button"
                              onClick={() => setConfirmDeleteId(null)}
                              disabled={busy}
                              aria-label={`Cancel delete ${entry.filename}`}
                              className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-downly-border bg-downly-bgSecondary/70 text-downly-textSecondary transition-colors hover:text-downly-text disabled:opacity-60"
                            >
                              <X className="h-3.5 w-3.5" />
                            </button>
                          </>
                        ) : (
                          <button
                            type="button"
                            onClick={() => setConfirmDeleteId(entry.id)}
                            disabled={busy}
                            aria-label={`Delete ${entry.filename}`}
                            title="Delete file"
                            className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-downly-border bg-downly-bgSecondary/70 text-downly-textSecondary transition-colors hover:border-rose-500/40 hover:text-rose-500 disabled:opacity-60 dark:hover:text-rose-400"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        )}
                      </div>
                    </div>
                  </li>
                );
              })}
              </ul>
            ) : (
              <div
                data-testid="filtered-empty-state"
                className="flex h-full min-h-[220px] flex-col items-center justify-center rounded-2xl border border-dashed border-downly-border bg-downly-card/40 p-8 text-center"
              >
                {platformFilter !== "all" && (
                  <span className="inline-flex h-12 w-12 items-center justify-center rounded-2xl border border-downly-accent/25 bg-downly-accent/10">
                    <PlatformIcon platform={platformFilter} className="h-5 w-5" />
                  </span>
                )}
                <h2 className="mt-4 text-base font-semibold text-downly-text">
                  No {activeFilterLabel} downloads yet
                </h2>
                <p className="mt-1.5 max-w-sm text-xs leading-relaxed text-downly-textSecondary">
                  Saved {activeFilterLabel} files will appear here. Pick another platform or switch
                  back to see your full download history.
                </p>
                <button
                  type="button"
                  onClick={() => setPlatformFilter("all")}
                  className="btn-secondary mt-5 min-h-[38px] px-4 py-2 text-xs"
                >
                  <Layers className="h-3.5 w-3.5" />
                  Show all downloads
                </button>
              </div>
            )
          ) : (
            <div className="flex h-full min-h-[220px] flex-col items-center justify-center rounded-2xl border border-dashed border-downly-border bg-downly-card/40 p-8 text-center">
              <span className="relative inline-flex h-14 w-14 items-center justify-center rounded-2xl border border-downly-accent/25 bg-downly-accent/10 text-downly-accent">
                <span
                  aria-hidden="true"
                  className="absolute inset-0 rounded-2xl bg-downly-accent/20 blur-xl"
                />
                <FolderDown className="relative h-6 w-6" />
              </span>
              <h2 className="mt-4 text-base font-semibold text-downly-text">No downloads yet</h2>
              <p className="mt-1.5 max-w-sm text-xs leading-relaxed text-downly-textSecondary">
                When you download media from a supported platform, the finished file is saved to
                your DOWNLY Downloads folder and listed here.
              </p>
              <Link to="/" className="btn-primary mt-5 min-h-[40px] px-4 py-2 text-xs">
                Go to Downloader
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </div>
          )}
          </div>
        </div>
      </div>
    </div>
  );
};
