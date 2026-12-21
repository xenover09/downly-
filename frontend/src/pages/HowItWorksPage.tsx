import React from "react";
import { Link } from "react-router-dom";
import { motion, useReducedMotion } from "framer-motion";
import {
  ArrowRight,
  Check,
  ChevronRight,
  ClipboardCopy,
  Download,
  SearchCheck,
  ShieldCheck,
  X,
} from "lucide-react";
import { BackButton } from "../components/BackButton";

const STEPS = [
  {
    step: "01",
    title: "Copy a public post URL",
    description:
      "Locate a public post, video, or pin on YouTube, Instagram, Pinterest, Facebook, or TikTok and copy its share link from your browser or mobile app.",
    icon: ClipboardCopy,
  },
  {
    step: "02",
    title: "Paste the URL & choose a format",
    description:
      "Paste the link on the DOWNLY homepage. Our validator detects the platform, checks domain safety, and extracts public metadata plus available download formats when the extraction engine is enabled.",
    icon: SearchCheck,
  },
  {
    step: "03",
    title: "Preview, then choose a format and download",
    description:
      "Review the title, creator, thumbnail, or web player, pick an available video, audio, or image format, and save it with live progress. You can cancel or retry anytime, or download the thumbnail when a public cover is available.",
    icon: Download,
  },
];

const DOES = [
  "Shows public titles, creators, thumbnails, embeds, and available download formats",
  "Validates every URL with strict domain allowlisting and SSRF checks",
  "Streams downloads through secure background jobs with progress, cancel, and retry",
  "Stores no URL or media file permanently",
];

const DOES_NOT = [
  "Bypass DRM, login walls, private accounts, or paid access",
  "Host or permanently store media files after delivery",
  "Store pasted URLs permanently or track visitors",
  "Guarantee a format when a platform exposes nothing publicly",
];

const FLOW_LABELS = ["Paste", "Preview", "Save"];

export const HowItWorksPage: React.FC = () => {
  const prefersReducedMotion = useReducedMotion();

  return (
    <div className="thin-scrollbar h-full min-h-0 overflow-y-auto px-4 py-2.5 sm:px-6 sm:py-3">
      <div className="page-enter mx-auto flex min-h-full w-full max-w-5xl flex-col gap-2">
        {/* Compact single-page header: Back pill, eyebrow, title, mini flow, summary. */}
        <section className="relative shrink-0 overflow-hidden rounded-2xl border border-downly-border bg-downly-card/90 px-4 py-2.5 shadow-downly-card sm:px-5">
          <div aria-hidden="true" className="pointer-events-none absolute inset-0">
            <div className="hero-grid absolute inset-0 opacity-50" />
            <div className="ambient-orb -right-16 -top-24 h-44 w-44 bg-downly-accent/20" />
          </div>

          <div className="relative flex flex-col gap-1.5">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
              <BackButton />
              <span className="inline-flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.16em] text-downly-accent">
                <ArrowRight className="h-3 w-3" />
                Workflow
              </span>
              <h1 className="min-w-0 text-lg font-bold tracking-[-0.025em] text-downly-text sm:text-xl">
                How DOWNLY Works
              </h1>
              <ol className="hidden items-center gap-1 md:ml-auto lg:flex">
                {FLOW_LABELS.map((label, idx) => (
                  <li key={label} className="flex items-center gap-1">
                    {idx > 0 && <ChevronRight className="h-3 w-3 text-downly-textSecondary/60" />}
                    <span className="inline-flex items-center gap-1 rounded-full border border-downly-border bg-downly-bg/50 px-2 py-0.5 text-[9.5px] font-medium leading-tight text-downly-textSecondary">
                      <span className="font-mono text-[9px] font-semibold text-downly-accent">
                        {idx + 1}
                      </span>
                      {label}
                    </span>
                  </li>
                ))}
              </ol>
            </div>

            <p className="text-[11px] leading-snug text-downly-textSecondary">
              Three steps from a public link to a clean preview or download — paste, choose a
              format, and save. No account, no tracking, no surprises.
            </p>
          </div>
        </section>

        {/* Three compact step cards in one row. */}
        <div className="grid shrink-0 gap-2.5 md:grid-cols-3">
          {STEPS.map((item, idx) => {
            const Icon = item.icon;
            return (
              <motion.div
                key={item.step}
                id={`step-${item.step}`}
                initial={prefersReducedMotion ? { opacity: 0 } : { opacity: 0, y: 8 }}
                animate={prefersReducedMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
                transition={{ duration: 0.24, delay: idx * 0.05 }}
                className="feature-card relative scroll-mt-24 overflow-hidden rounded-2xl border border-downly-border bg-downly-card/95 p-4 shadow-downly-card"
              >
                <span
                  aria-hidden="true"
                  className="pointer-events-none absolute -right-1 -top-3 font-mono text-5xl font-bold tracking-tighter text-downly-text/[0.05]"
                >
                  {item.step}
                </span>
                <div className="relative flex items-center justify-between gap-2">
                  <div className="inline-flex h-9 w-9 items-center justify-center rounded-xl border border-downly-accent/25 bg-downly-accent/10 text-downly-accent">
                    <Icon className="h-[18px] w-[18px]" />
                  </div>
                  <span className="rounded-full border border-downly-border bg-downly-bgSecondary px-2 py-0.5 font-mono text-[9px] font-semibold uppercase tracking-[0.14em] text-downly-textSecondary">
                    Step {item.step}
                  </span>
                </div>
                <h2 className="relative mt-2.5 text-[13.5px] font-semibold leading-snug tracking-tight text-downly-text">
                  {item.title}
                </h2>
                <p className="relative mt-1.5 text-[11px] leading-[1.5] text-downly-textSecondary">
                  {item.description}
                </p>
              </motion.div>
            );
          })}
        </div>

        {/* What it does / never does, side by side in compact cards. */}
        <div className="grid shrink-0 gap-2.5 md:grid-cols-2">
          <div
            id="does"
            className="scroll-mt-24 rounded-2xl border border-downly-border bg-downly-card/95 p-4 shadow-downly-card"
          >
            <div className="flex items-center gap-2">
              <span className="inline-flex h-8 w-8 items-center justify-center rounded-xl border border-emerald-500/25 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400">
                <Check className="h-3.5 w-3.5" />
              </span>
              <h2 className="text-[13.5px] font-semibold text-downly-text">What DOWNLY does</h2>
            </div>
            <ul className="mt-2.5 grid gap-2">
              {DOES.map((item) => (
                <li
                  key={item}
                  className="flex items-start gap-2 text-[11px] leading-snug text-downly-textSecondary"
                >
                  <Check className="mt-px h-3.5 w-3.5 shrink-0 text-emerald-600 dark:text-emerald-400" />
                  {item}
                </li>
              ))}
            </ul>
          </div>

          <div
            id="does-not"
            className="scroll-mt-24 rounded-2xl border border-downly-border bg-downly-card/95 p-4 shadow-downly-card"
          >
            <div className="flex items-center gap-2">
              <span className="inline-flex h-8 w-8 items-center justify-center rounded-xl border border-rose-500/25 bg-rose-500/10 text-rose-600 dark:text-rose-400">
                <X className="h-3.5 w-3.5" />
              </span>
              <h2 className="text-[13.5px] font-semibold text-downly-text">What it never does</h2>
            </div>
            <ul className="mt-2.5 grid gap-2">
              {DOES_NOT.map((item) => (
                <li
                  key={item}
                  className="flex items-start gap-2 text-[11px] leading-snug text-downly-textSecondary"
                >
                  <X className="mt-px h-3.5 w-3.5 shrink-0 text-rose-600 dark:text-rose-400" />
                  {item}
                </li>
              ))}
            </ul>
          </div>
        </div>

        {/* Compact bottom CTA band pinned to the bottom of the single page. */}
        <div className="relative mt-auto shrink-0 overflow-hidden rounded-2xl border border-downly-border bg-downly-bgSecondary/70 px-4 py-3">
          <div
            aria-hidden="true"
            className="ambient-orb -right-16 -top-20 h-40 w-40 bg-downly-cyan/20"
          />
          <div className="relative flex flex-col items-start justify-between gap-2.5 sm:flex-row sm:items-center">
            <div className="flex items-center gap-2.5">
              <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-downly-cyan/25 bg-downly-cyan/10 text-downly-cyan">
                <ShieldCheck className="h-4 w-4" />
              </span>
              <div>
                <h3 className="text-[13px] font-semibold text-downly-text">
                  Clear downloads, honest limitations
                </h3>
                <p className="mt-0.5 max-w-2xl text-[11px] leading-snug text-downly-textSecondary">
                  DOWNLY only offers formats that public metadata or the extraction engine exposes.
                  Private, login-gated, or DRM-protected content is never accessed. Temporary
                  download files are removed after delivery or when the job expires, and pasted
                  URLs are never stored permanently.
                </p>
              </div>
            </div>
            <Link
              to="/"
              className="btn-primary min-h-[34px] shrink-0 rounded-lg px-3 py-1.5 text-[11px]"
            >
              <span>Open Downloader</span>
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
};
