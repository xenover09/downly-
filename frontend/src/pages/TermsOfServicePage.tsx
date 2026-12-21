import React from "react";
import { Link } from "react-router-dom";
import { motion, useReducedMotion } from "framer-motion";
import { ExternalLink, FileText, Scale, ShieldCheck, UserCheck } from "lucide-react";
import { PageHeader } from "../components/PageHeader";

const SECTIONS = [
  {
    title: "Preview & Download Service",
    icon: FileText,
    body: (
      <p>
        DOWNLY is a learning project that displays public metadata and previews and offers
        downloads of available public formats from supported media links. It does not permanently
        store, convert into a hosted library, or redistribute third-party media files; temporary
        download files are removed after delivery or when the job expires.
      </p>
    ),
  },
  {
    title: "Acceptable Use",
    icon: UserCheck,
    body: (
      <p>
        DOWNLY may only be used to preview and download publicly accessible media URLs from
        supported platforms (YouTube, Instagram, Pinterest, Facebook, and TikTok). You agree not to abuse
        rate limits, attempt SSRF or injection attacks, submit private or unauthorized links, or
        use downloaded content in violation of copyright or platform terms.
      </p>
    ),
  },
  {
    title: "Copyright & Creator Rights",
    icon: Scale,
    body: (
      <p>
        You are solely responsible for ensuring that any content you view, share, or reuse complies
        with applicable copyright laws, creator licenses, and the originating platform&apos;s Terms
        of Service. DOWNLY does not grant any license to third-party content. For copyright
        concerns, see the{" "}
        <Link
          to="/contact#takedown"
          className="font-medium text-downly-accent underline-offset-2 hover:underline"
        >
          Copyright / Takedown
        </Link>{" "}
        section.
      </p>
    ),
  },
  {
    title: "No Circumvention of Access Controls",
    icon: ShieldCheck,
    body: (
      <p>
        DOWNLY intentionally does not bypass DRM, authentication walls, private account settings,
        or platform API restrictions. It only previews and downloads public media that platforms
        expose through official endpoints or the optional extraction engine.
      </p>
    ),
  },
];

export const TermsOfServicePage: React.FC = () => {
  const prefersReducedMotion = useReducedMotion();

  return (
    <div className="mx-auto max-w-3xl px-4 py-10 sm:px-6 sm:py-14">
      <PageHeader
        eyebrow="Legal"
        title="Terms of Service"
        description="The short version: DOWNLY previews and downloads only publicly available media, respects platform rules, and never hosts files permanently."
        icon={<FileText className="h-3.5 w-3.5" />}
      >
        <div className="mt-5 flex flex-wrap gap-2">
          <span className="rounded-full border border-downly-border bg-downly-bg/50 px-3 py-1.5 text-xs font-medium text-downly-textSecondary">
            Effective December 2026
          </span>
          <span className="rounded-full border border-downly-cyan/25 bg-downly-cyan/10 px-3 py-1.5 text-xs font-medium text-downly-cyan">
            Public media only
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
                <span className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-downly-cyan/25 bg-downly-cyan/10 text-downly-cyan">
                  <Icon className="h-4 w-4" />
                </span>
                <h2 className="text-lg font-semibold tracking-tight text-downly-text">
                  <span className="mr-2 font-mono text-xs text-downly-textSecondary">
                    {String(idx + 1).padStart(2, "0")}
                  </span>
                  {section.title}
                </h2>
              </div>
              <div className="mt-3 text-sm leading-relaxed text-downly-textSecondary sm:pl-12">
                {section.body}
              </div>
            </motion.section>
          );
        })}
      </div>

      <div className="mt-4 flex flex-col items-start justify-between gap-3 rounded-3xl border border-downly-border bg-downly-bgSecondary/60 p-6 sm:flex-row sm:items-center">
        <div className="flex items-start gap-3">
          <ExternalLink className="mt-0.5 h-5 w-5 shrink-0 text-downly-cyan" />
          <div>
            <h2 className="text-sm font-semibold text-downly-text">
              Copyright or takedown request?
            </h2>
            <p className="mt-1 text-xs leading-relaxed text-downly-textSecondary">
              DOWNLY does not host files permanently. Removing or restricting the original post
              stops new previews and makes its media unavailable to download.
            </p>
          </div>
        </div>
        <Link to="/contact#takedown" className="btn-secondary min-h-[40px] px-4 py-2 text-xs">
          Copyright / Takedown
        </Link>
      </div>
    </div>
  );
};
