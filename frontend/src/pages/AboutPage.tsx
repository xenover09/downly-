import React from "react";
import { Link } from "react-router-dom";
import { motion, useReducedMotion } from "framer-motion";
import {
  ArrowRight,
  Code2,
  Eye,
  Info,
  Layers,
  Lock,
  Scale,
  Sparkles,
} from "lucide-react";
import { BackButton } from "../components/BackButton";

const VALUES = [
  {
    icon: Scale,
    title: "Compliance First",
    description:
      "DOWNLY respects platform Terms of Service, copyright boundaries, and access controls. We never circumvent DRM or scrape private accounts, we only offer formats publicly available at request time, and temporary download files are removed after delivery.",
    accent: "accent" as const,
  },
  {
    icon: Lock,
    title: "Hardened Security",
    description:
      "Every submitted URL passes strict domain allowlisting, DNS/IP SSRF verification, redirect validation, and rate limiting. Pasted URLs are never stored permanently.",
    accent: "cyan" as const,
  },
  {
    icon: Sparkles,
    title: "Transparent Results",
    description:
      "We show public metadata, previews, and available download formats only when the platform or extraction engine genuinely exposes them. When something is unavailable, we state it clearly.",
    accent: "accent" as const,
  },
  {
    icon: Code2,
    title: "Modern Architecture",
    description:
      "Built with React, TypeScript, Tailwind CSS, and Framer Motion on the frontend, paired with a modular Python FastAPI backend and Pydantic validation. It exists as a learning project for full-stack engineering.",
    accent: "cyan" as const,
  },
];

const STATS = [
  { value: "5", label: "Supported platforms" },
  { value: "0", label: "Pasted URLs stored" },
  { value: "0", label: "Ad trackers" },
  { value: "100%", label: "Public-access only" },
];

const TECH_STACK = [
  "React 18",
  "TypeScript",
  "Tailwind CSS",
  "Framer Motion",
  "FastAPI",
  "Pydantic v2",
  "httpx",
  "Vitest",
  "Pytest",
];

export const AboutPage: React.FC = () => {
  const prefersReducedMotion = useReducedMotion();

  return (
    <div className="thin-scrollbar h-full min-h-0 overflow-y-auto px-4 py-3.5 sm:px-6 sm:py-4">
      <div className="page-enter mx-auto flex min-h-full w-full max-w-5xl flex-col gap-3">
        {/* Compact single-page hero: Back pill, title, summary and stats in one band. */}
        <section className="relative shrink-0 overflow-hidden rounded-2xl border border-downly-border bg-downly-card/90 px-4 py-3 shadow-downly-card sm:px-5">
          <div aria-hidden="true" className="pointer-events-none absolute inset-0">
            <div className="hero-grid absolute inset-0 opacity-60" />
            <div className="ambient-orb -right-16 -top-24 h-48 w-48 bg-downly-accent/20" />
            <div className="ambient-orb -bottom-28 left-10 h-44 w-44 bg-downly-cyan/10" />
          </div>

          <div className="relative flex flex-col gap-2.5">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
              <BackButton />
              <span className="inline-flex items-center gap-1.5 rounded-full border border-downly-border bg-downly-bg/60 px-2.5 py-1 text-[10px] font-semibold uppercase tracking-[0.16em] text-downly-textSecondary backdrop-blur-sm">
                <span className="inline-flex h-4 w-4 items-center justify-center rounded-full bg-downly-accent/15 text-downly-accent">
                  <Info className="h-2.5 w-2.5" />
                </span>
                About DOWNLY
              </span>
              <span className="inline-flex items-center rounded-full border border-downly-border bg-downly-bg/60 px-2.5 py-1 text-[10px] font-semibold tracking-[0.08em] text-downly-textSecondary backdrop-blur-sm">
                Version {import.meta.env.VITE_APP_VERSION || "1.4.0"}
              </span>
              <h1 className="min-w-0 text-lg font-bold tracking-[-0.025em] text-downly-text sm:text-[22px] sm:leading-tight">
                Preview &amp; Download Public Media. Your Way.
              </h1>
            </div>

            <div className="flex flex-col gap-2.5 lg:flex-row lg:items-center lg:justify-between lg:gap-5">
              <p className="max-w-2xl text-[11.5px] leading-relaxed text-downly-textSecondary">
                DOWNLY is a focused, privacy-conscious learning project for previewing and
                downloading public media cleanly — without ad clutter, deceptive buttons, invasive
                tracking, or permanent hosting.
              </p>
              <div className="grid shrink-0 grid-cols-4 gap-1.5">
                {STATS.map((stat) => (
                  <div
                    key={stat.label}
                    className="rounded-xl border border-downly-border bg-downly-bg/40 px-2.5 py-1.5 backdrop-blur-sm"
                  >
                    <p className="text-base font-bold leading-tight tracking-tight text-downly-text">
                      {stat.value}
                    </p>
                    <p className="mt-0.5 text-[9.5px] leading-tight text-downly-textSecondary">
                      {stat.label}
                    </p>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </section>

        {/* Values: four compact cards in one row so everything stays on a single page. */}
        <div className="grid shrink-0 gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
          {VALUES.map((value, idx) => {
            const Icon = value.icon;
            const isAccent = value.accent === "accent";
            return (
              <motion.div
                key={value.title}
                initial={prefersReducedMotion ? { opacity: 0 } : { opacity: 0, y: 8 }}
                animate={prefersReducedMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
                transition={{ duration: 0.24, delay: idx * 0.04 }}
                className="feature-card relative overflow-hidden rounded-2xl border border-downly-border bg-downly-card/95 p-3.5 shadow-downly-card"
              >
                <div className="flex items-center gap-2.5">
                  <span
                    className={`inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border ${
                      isAccent
                        ? "border-downly-accent/25 bg-downly-accent/10 text-downly-accent"
                        : "border-downly-cyan/25 bg-downly-cyan/10 text-downly-cyan"
                    }`}
                  >
                    <Icon className="h-4 w-4" />
                  </span>
                  <h2 className="text-[13px] font-semibold tracking-tight text-downly-text">
                    {value.title}
                  </h2>
                </div>
                <p className="mt-2 text-[11px] leading-relaxed text-downly-textSecondary">
                  {value.description}
                </p>
              </motion.div>
            );
          })}
        </div>

        {/* Built-with chips + workflow links share one compact bottom row. */}
        <div className="grid shrink-0 gap-2.5 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
          <div className="rounded-2xl border border-downly-border bg-downly-card/95 p-3.5 shadow-downly-card">
            <div className="flex flex-wrap items-center gap-x-2 gap-y-2">
              <div className="mr-1 flex items-center gap-2">
                <span className="inline-flex h-7 w-7 items-center justify-center rounded-lg border border-downly-border bg-downly-bgSecondary text-downly-accent">
                  <Layers className="h-3.5 w-3.5" />
                </span>
                <h2 className="text-[13px] font-semibold text-downly-text">Built with</h2>
              </div>
              {TECH_STACK.map((tech) => (
                <span
                  key={tech}
                  className="rounded-full border border-downly-border bg-downly-bgSecondary/70 px-2.5 py-1 text-[10.5px] font-medium leading-tight text-downly-textSecondary"
                >
                  {tech}
                </span>
              ))}
            </div>
          </div>

          <div className="flex flex-col justify-between gap-2.5 rounded-2xl border border-downly-border bg-downly-bgSecondary/60 p-3.5">
            <div className="flex items-start gap-2.5">
              <Eye className="mt-0.5 h-4 w-4 shrink-0 text-downly-cyan" />
              <div className="min-w-0">
                <h3 className="text-[12.5px] font-semibold text-downly-text">
                  Curious about the workflow?
                </h3>
                <p className="mt-0.5 text-[10.5px] leading-snug text-downly-textSecondary">
                  See exactly what DOWNLY does, what it never does, and which platforms are
                  supported.
                </p>
              </div>
            </div>
            <div className="flex flex-wrap gap-2">
              <Link
                to="/how-it-works"
                className="btn-secondary min-h-[34px] rounded-lg px-3 py-1.5 text-[11px]"
              >
                How It Works
              </Link>
              <Link
                to="/platforms"
                className="btn-primary min-h-[34px] rounded-lg px-3 py-1.5 text-[11px]"
              >
                Platforms
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
