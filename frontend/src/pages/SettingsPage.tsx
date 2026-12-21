import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  FolderCog,
  FolderOpen,
  HardDrive,
  Loader2,
  Monitor,
  Moon,
  ShieldCheck,
  Sun,
} from "lucide-react";
import { BackButton } from "../components/BackButton";
import { chooseLibraryFolder, fetchLibrary, openLibraryFolder } from "../services/api";
import type { LibraryListResponse, DefaultFormatPreference } from "../types/media";
import { formatBytes } from "../utils/format";
import {
  getDefaultFormatPreference,
  setDefaultFormatPreference,
  notifyLibraryUpdated,
} from "../utils/preferences";
import type { ThemeMode } from "../hooks/useTheme";

interface SettingsPageProps {
  theme: ThemeMode;
  onToggleTheme: () => void;
}

const FORMAT_OPTIONS: Array<{
  value: DefaultFormatPreference;
  label: string;
  description: string;
}> = [
  {
    value: "best",
    label: "Best available quality",
    description: "Prefer the engine's recommended best video format.",
  },
  {
    value: "audio",
    label: "Audio (MP3) when available",
    description: "Prefer an audio format if the platform exposes one.",
  },
  {
    value: "smallest",
    label: "Smallest file size",
    description: "Prefer the lightest downloadable format to save data.",
  },
];

const cardClass =
  "rounded-2xl border border-downly-border bg-downly-card/85 p-4 shadow-downly-card sm:p-5";

export const SettingsPage: React.FC<SettingsPageProps> = ({ theme, onToggleTheme }) => {
  const [preference, setPreference] = useState<DefaultFormatPreference>(() =>
    getDefaultFormatPreference()
  );
  const [library, setLibrary] = useState<LibraryListResponse | null>(null);
  const [libraryError, setLibraryError] = useState<string | null>(null);
  const [openingFolder, setOpeningFolder] = useState(false);
  const [choosingFolder, setChoosingFolder] = useState(false);
  const [folderNotice, setFolderNotice] = useState<string | null>(null);
  const [folderSuccess, setFolderSuccess] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    fetchLibrary()
      .then((data) => {
        if (active) {
          setLibrary(data);
          setLibraryError(null);
        }
      })
      .catch((err) => {
        if (active) {
          setLibraryError(
            err instanceof Error && err.message
              ? err.message
              : "Downloads folder information is unavailable."
          );
        }
      });
    return () => {
      active = false;
    };
  }, []);

  const handlePreferenceChange = (event: React.ChangeEvent<HTMLSelectElement>) => {
    const next = event.target.value as DefaultFormatPreference;
    setPreference(next);
    setDefaultFormatPreference(next);
  };

  const handleOpenFolder = async () => {
    setOpeningFolder(true);
    setFolderNotice(null);
    setFolderSuccess(null);
    try {
      await openLibraryFolder();
      notifyLibraryUpdated();
    } catch (err) {
      setFolderNotice(
        err instanceof Error && err.message ? err.message : "Could not open the downloads folder."
      );
    } finally {
      setOpeningFolder(false);
    }
  };

  const handleChooseFolder = async () => {
    setChoosingFolder(true);
    setFolderNotice(null);
    setFolderSuccess(null);
    try {
      const result = await chooseLibraryFolder();
      setLibrary(result);
      if (result.selected && result.changed) {
        setFolderSuccess(`New downloads will now be saved to ${result.downloads_dir}.`);
        notifyLibraryUpdated();
      } else if (result.selected) {
        setFolderSuccess(`Downloads continue saving to ${result.downloads_dir}.`);
      }
    } catch (err) {
      setFolderNotice(
        err instanceof Error && err.message
          ? err.message
          : "Could not change the downloads folder. Try again."
      );
    } finally {
      setChoosingFolder(false);
    }
  };

  return (
    <div className="thin-scrollbar h-full min-h-0 overflow-y-auto px-4 py-4 sm:px-6 sm:py-5">
      <div className="mx-auto w-full max-w-3xl space-y-4 pb-16">
        <div>
          <BackButton className="mb-2.5" />
          <h1 className="text-xl font-bold tracking-[-0.02em] text-downly-text sm:text-2xl">
            Settings
          </h1>
          <p className="mt-1 text-xs leading-relaxed text-downly-textSecondary sm:text-[13px]">
            Tune appearance, your local library, and default download format for this PC.
          </p>
        </div>

        {/* Appearance */}
        <section aria-labelledby="settings-appearance" className={cardClass}>
          <div className="flex items-start gap-2.5">
            <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border border-downly-border bg-downly-bgSecondary text-downly-accent">
              <Monitor className="h-4 w-4" />
            </span>
            <div>
              <h2 id="settings-appearance" className="text-sm font-semibold text-downly-text">
                Appearance
              </h2>
              <p className="mt-0.5 text-xs leading-relaxed text-downly-textSecondary">
                Choose how DOWNLY looks on this computer.
              </p>
            </div>
          </div>

          <div className="mt-4 grid grid-cols-2 gap-2.5" role="group" aria-label="Theme">
            <button
              type="button"
              aria-pressed={theme === "dark"}
              onClick={() => {
                if (theme !== "dark") onToggleTheme();
              }}
              className={`flex items-center gap-3 rounded-xl border px-3.5 py-3 text-left transition-all ${
                theme === "dark"
                  ? "border-downly-accent/45 bg-downly-accent/10 text-downly-text shadow-[0_0_22px_-14px_rgba(124,92,252,0.9)]"
                  : "border-downly-border bg-downly-bgSecondary/50 text-downly-textSecondary hover:border-downly-accent/35 hover:text-downly-text"
              }`}
            >
              <span className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-downly-border bg-downly-bg/50">
                <Moon className="h-4 w-4" />
              </span>
              <span>
                <span className="block text-xs font-semibold">Dark</span>
                <span className="mt-0.5 block text-[11px] text-downly-textSecondary">
                  Low-light studio
                </span>
              </span>
            </button>
            <button
              type="button"
              aria-pressed={theme === "light"}
              onClick={() => {
                if (theme !== "light") onToggleTheme();
              }}
              className={`flex items-center gap-3 rounded-xl border px-3.5 py-3 text-left transition-all ${
                theme === "light"
                  ? "border-downly-accent/45 bg-downly-accent/10 text-downly-text shadow-[0_0_22px_-14px_rgba(124,92,252,0.9)]"
                  : "border-downly-border bg-downly-bgSecondary/50 text-downly-textSecondary hover:border-downly-accent/35 hover:text-downly-text"
              }`}
            >
              <span className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-downly-border bg-downly-bg/50">
                <Sun className="h-4 w-4" />
              </span>
              <span>
                <span className="block text-xs font-semibold">Light</span>
                <span className="mt-0.5 block text-[11px] text-downly-textSecondary">
                  Bright daylight
                </span>
              </span>
            </button>
          </div>
        </section>

        {/* Default format */}
        <section aria-labelledby="settings-format" className={cardClass}>
          <div className="flex items-start gap-2.5">
            <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border border-downly-border bg-downly-bgSecondary text-downly-cyan">
              <ShieldCheck className="h-4 w-4" />
            </span>
            <div className="min-w-0 flex-1">
              <h2 id="settings-format" className="text-sm font-semibold text-downly-text">
                Default download format
              </h2>
              <p className="mt-0.5 text-xs leading-relaxed text-downly-textSecondary">
                Applied automatically when you inspect a new link. You can still change the format
                before downloading.
              </p>
            </div>
          </div>

          <div className="mt-4 flex flex-col gap-3 sm:flex-row sm:items-center">
            <label htmlFor="default-format-select" className="sr-only">
              Default download format
            </label>
            <select
              id="default-format-select"
              value={preference}
              onChange={handlePreferenceChange}
              className="min-h-[42px] w-full rounded-xl border border-downly-border bg-downly-bgSecondary px-3.5 text-sm font-medium text-downly-text transition-colors hover:border-downly-accent/50 focus:border-downly-accent/70 focus:outline-none sm:max-w-xs"
            >
              {FORMAT_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
            <p className="text-xs leading-relaxed text-downly-textSecondary">
              {FORMAT_OPTIONS.find((option) => option.value === preference)?.description}
            </p>
          </div>
        </section>

        {/* Local Library (moved here from the old sidebar) */}
        <section aria-labelledby="settings-library" className={cardClass}>
          <div className="flex items-start gap-2.5">
            <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border border-downly-accent/25 bg-downly-accent/10 text-downly-accent">
              <HardDrive className="h-4 w-4" />
            </span>
            <div className="min-w-0 flex-1">
              <h2
                id="settings-library"
                className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm font-semibold text-downly-text"
              >
                Local Library
                <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/25 bg-emerald-500/[0.07] px-2 py-0.5 text-[10px] font-semibold text-emerald-700 dark:text-emerald-300">
                  <span
                    aria-hidden="true"
                    className="h-1.5 w-1.5 rounded-full bg-emerald-400 shadow-[0_0_8px_rgba(52,211,153,0.8)]"
                  />
                  On this PC
                </span>
              </h2>
              <p className="mt-1 text-xs leading-relaxed text-downly-textSecondary">
                Finished downloads stay on this PC and appear in Recent Downloads. Completed
                files are saved into the folder below.
              </p>
            </div>
          </div>

          <div className="relative mt-4 overflow-hidden rounded-xl border border-downly-border bg-downly-bgSecondary/70 px-3.5 py-3">
            <div
              aria-hidden="true"
              className="pointer-events-none absolute -right-10 -top-12 h-24 w-24 rounded-full bg-downly-accent/10 blur-2xl"
            />
            <p className="relative text-[13px] font-semibold text-downly-text">
              {library
                ? `${library.entries.length} ${library.entries.length === 1 ? "file" : "files"}${
                    library.total_bytes && library.total_bytes > 0
                      ? ` · ${formatBytes(library.total_bytes)}`
                      : ""
                  }`
                : "Checking your downloads folder…"}
            </p>
            <p className="relative mt-1 break-all font-mono text-[11px] text-downly-text">{library?.downloads_dir || "Resolving local folder…"}</p>
            <p className="relative mt-1.5 text-[11px] leading-relaxed text-downly-textSecondary">
              {library
                ? "Stored on this PC — nothing is uploaded to a cloud."
                : "Reading your local DOWNLY downloads folder."}
            </p>
          </div>

          {libraryError && (
            <p
              role="alert"
              className="mt-3 flex items-start gap-2 rounded-xl border border-amber-500/30 bg-amber-500/[0.07] px-3 py-2 text-[11px] leading-relaxed text-amber-700 dark:text-amber-300"
            >
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              <span>
                Recent downloads library is not available here. Download this build as the Windows
                desktop app to save files directly to a folder on your PC.
              </span>
            </p>
          )}

          {folderNotice && (
            <p
              role="alert"
              className="mt-3 flex items-start gap-2 rounded-xl border border-rose-500/30 bg-rose-500/[0.07] px-3 py-2 text-[11px] leading-relaxed text-rose-600 dark:text-rose-300"
            >
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              <span>{folderNotice}</span>
            </p>
          )}

          {folderSuccess && (
            <p
              role="status"
              className="mt-3 flex items-start gap-2 rounded-xl border border-emerald-500/30 bg-emerald-500/[0.07] px-3 py-2 text-[11px] leading-relaxed text-emerald-700 dark:text-emerald-300"
            >
              <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              <span>{folderSuccess}</span>
            </p>
          )}

          <div className="mt-4 flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => void handleChooseFolder()}
              disabled={choosingFolder || openingFolder}
              className="btn-primary min-h-[40px] px-4 py-2 text-xs"
            >
              {choosingFolder ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <FolderCog className="h-3.5 w-3.5" />
              )}
              {choosingFolder ? "Choosing folder…" : "Change Folder"}
            </button>
            <button
              type="button"
              onClick={() => void handleOpenFolder()}
              disabled={openingFolder || choosingFolder}
              className="btn-secondary min-h-[40px] px-4 py-2 text-xs"
            >
              {openingFolder ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <FolderOpen className="h-3.5 w-3.5" />
              )}
              Open Downloads Folder
            </button>
          </div>
          <p className="mt-2.5 text-[11px] leading-relaxed text-downly-textSecondary">
            Pick any folder on this PC — future downloads are saved there automatically. Files
            already saved stay in the folder where they were downloaded.
          </p>
        </section>

        {/* Privacy */}
        <section aria-labelledby="settings-privacy" className={cardClass}>
          <div className="flex items-start gap-2.5">
            <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border border-downly-border bg-downly-bgSecondary text-downly-cyan">
              <ShieldCheck className="h-4 w-4" />
            </span>
            <div>
              <h2 id="settings-privacy" className="text-sm font-semibold text-downly-text">
                Privacy
              </h2>
              <p className="mt-1 text-xs leading-relaxed text-downly-textSecondary">
                No tracking. Pasted URLs are never stored permanently. Only the downloaded files
                you keep are stored in your local DOWNLY Downloads folder.
              </p>
            </div>
          </div>
        </section>
      </div>
    </div>
  );
};
