import React from "react";
import { Link } from "react-router-dom";
import { motion, useReducedMotion } from "framer-motion";
import { Lock, MessageCircleQuestion, ShieldCheck, Sparkles } from "lucide-react";
import { PageHeader } from "../components/PageHeader";

const SECTIONS = [
  {
    title: "Data We Process",
    icon: ShieldCheck,
    paragraphs: [
      "When you submit a media URL to DOWNLY, our backend validates it and requests public metadata from official platform endpoints (such as YouTube oEmbed, Meta Graph oEmbed, or public OpenGraph tags). When the extraction engine is enabled and you start a download, our backend fetches the selected public format from the platform and streams it to your browser through a temporary background job. Temporary files are removed after delivery or when the job expires, and DOWNLY never permanently hosts media files. The platform may receive requests from our backend.",
    ],
  },
  {
    title: "Storage & Retention",
    icon: Lock,
    paragraphs: [
      "No tracking. Pasted URLs are never stored permanently. DOWNLY does not keep your pasted URLs, preview history, or media files in a permanent database; temporary download files and job metadata expire automatically.",
      "In-memory rate-limiting counters keep transient request timestamps per IP address solely for abuse prevention and automatically expire after the configured window (default: 60 seconds). Operational logs strip URL query parameters and credentials.",
    ],
  },
  {
    title: "Client Preferences",
    icon: Sparkles,
    paragraphs: [
      "Your dark/light theme preference is saved locally in your browser's localStorage. We do not use advertising trackers or third-party analytics cookies.",
    ],
  },
];

export const PrivacyPolicyPage: React.FC = () => {
  const prefersReducedMotion = useReducedMotion();

  return (
    <div className="mx-auto max-w-3xl px-4 py-10 sm:px-6 sm:py-14">
      <PageHeader
        eyebrow="Legal"
        title="Privacy Policy"
        description="What DOWNLY processes, what it never stores, and how your browser preferences stay on your device."
        icon={<Lock className="h-3.5 w-3.5" />}
      >
        <div className="mt-5 flex flex-wrap gap-2">
          <span className="rounded-full border border-downly-border bg-downly-bg/50 px-3 py-1.5 text-xs font-medium text-downly-textSecondary">
            Effective December 2026
          </span>
          <span className="rounded-full border border-emerald-500/25 bg-emerald-500/10 px-3 py-1.5 text-xs font-medium text-emerald-600 dark:text-emerald-400">
            No tracking
          </span>
        </div>
      </PageHeader>

      <div className="mt-6 space-y-4">
        {SECTIONS.map((section, idx) => {
          const Icon = section.icon;
          return (
            <motion.section
              key={section.title}
              initial={prefersReducedMotion ? { opacity: 0 } : { opacity: 0, y: 10 }}
              animate={prefersReducedMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
              transition={{ duration: 0.25, delay: idx * 0.05 }}
              className="rounded-3xl border border-downly-border bg-downly-card p-6 shadow-downly-card sm:p-7"
            >
              <div className="flex items-center gap-3">
                <span className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-downly-accent/25 bg-downly-accent/10 text-downly-accent">
                  <Icon className="h-4 w-4" />
                </span>
                <h2 className="text-lg font-semibold tracking-tight text-downly-text">
                  <span className="mr-2 font-mono text-xs text-downly-textSecondary">
                    {String(idx + 1).padStart(2, "0")}
                  </span>
                  {section.title}
                </h2>
              </div>
              <div className="mt-3 space-y-3 text-sm leading-relaxed text-downly-textSecondary sm:pl-12">
                {section.paragraphs.map((paragraph) => (
                  <p key={paragraph}>{paragraph}</p>
                ))}
              </div>
            </motion.section>
          );
        })}
      </div>

      <div className="mt-4 flex flex-col items-start justify-between gap-3 rounded-3xl border border-downly-border bg-downly-bgSecondary/60 p-6 sm:flex-row sm:items-center">
        <div className="flex items-start gap-3">
          <MessageCircleQuestion className="mt-0.5 h-5 w-5 shrink-0 text-downly-cyan" />
          <div>
            <h2 className="text-sm font-semibold text-downly-text">Questions about privacy?</h2>
            <p className="mt-1 text-xs leading-relaxed text-downly-textSecondary">
              Visit the contact page for project scope and copyright / takedown information.
            </p>
          </div>
        </div>
        <Link to="/contact" className="btn-secondary min-h-[40px] px-4 py-2 text-xs">
          Contact
        </Link>
      </div>
    </div>
  );
};
