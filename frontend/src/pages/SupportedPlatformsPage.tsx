import React, { useEffect, useState } from "react";
import { motion, useReducedMotion } from "framer-motion";
import { AlertCircle, CheckCircle2, Globe2, KeyRound, ShieldCheck } from "lucide-react";
import { BackButton } from "../components/BackButton";
import { PlatformIcon } from "../components/BrandIcons";
import { fetchPlatformsStatus } from "../services/api";
import type { PlatformCapabilityInfo, PlatformName } from "../types/media";

const FALLBACK_PLATFORMS: PlatformCapabilityInfo[] = [
  {
    platform: "youtube",
    display_name: "YouTube",
    supported_domains: ["youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"],
    official_api_configured: false,
    capability_summary:
      "Previews public video metadata and offers available video/audio download formats through the extraction engine when enabled.",
    limitations:
      "Private, age-restricted, removed, or embedding-disabled videos are unavailable. Merging high-quality streams and MP3 conversion need FFmpeg on the backend host.",
  },
  {
    platform: "instagram",
    display_name: "Instagram",
    supported_domains: ["instagram.com", "www.instagram.com"],
    official_api_configured: false,
    capability_summary:
      "Previews public Post/Reel details and offers downloadable public formats through the extraction engine when enabled.",
    limitations:
      "Some public links require login or are rate-limited; private, login-gated, or DRM-protected content is unsupported.",
  },
  {
    platform: "pinterest",
    display_name: "Pinterest",
    supported_domains: ["pinterest.com", "www.pinterest.com", "pin.it"],
    official_api_configured: false,
    capability_summary:
      "Resolves pin.it links safely and previews or downloads public Pin images and video covers when the platform exposes them.",
    limitations:
      "Private boards, login-gated Pins, and protected video streams cannot be accessed.",
  },
  {
    platform: "facebook",
    display_name: "Facebook",
    supported_domains: [
      "facebook.com",
      "www.facebook.com",
      "m.facebook.com",
      "web.facebook.com",
      "fb.watch",
    ],
    official_api_configured: false,
    capability_summary:
      "Previews public Facebook video/Reel metadata and offers downloadable formats through the extraction engine when publicly accessible.",
    limitations:
      "Some links are login-gated, region-restricted, or unavailable; private content is never bypassed.",
  },
  {
    platform: "tiktok",
    display_name: "TikTok",
    supported_domains: [
      "tiktok.com",
      "www.tiktok.com",
      "m.tiktok.com",
      "vm.tiktok.com",
      "vt.tiktok.com",
    ],
    official_api_configured: false,
    capability_summary:
      "Resolves share links safely and previews public TikTok video and photo posts via TikTok's official oEmbed metadata, with downloadable formats through the extraction engine when enabled.",
    limitations:
      "Private, login-gated, removed, or region-restricted posts are unavailable. Watermark-free downloads depend on what TikTok exposes publicly and the extraction engine's health.",
  },
];

const PLATFORM_STYLES: Record<
  PlatformName,
  { bar: string; icon: string; glow: string; status: string }
> = {
  youtube: {
    bar: "from-red-500/70 via-red-500/25 to-transparent",
    icon: "border-red-500/25 bg-red-500/10",
    glow: "bg-red-500/15",
    status: "border-red-500/25 bg-red-500/10 text-red-600 dark:text-red-400",
  },
  instagram: {
    bar: "from-pink-500/70 via-fuchsia-500/25 to-transparent",
    icon: "border-pink-500/25 bg-pink-500/10",
    glow: "bg-pink-500/15",
    status: "border-pink-500/25 bg-pink-500/10 text-pink-600 dark:text-pink-400",
  },
  pinterest: {
    bar: "from-rose-500/70 via-rose-500/25 to-transparent",
    icon: "border-rose-500/25 bg-rose-500/10",
    glow: "bg-rose-500/15",
    status: "border-rose-500/25 bg-rose-500/10 text-rose-600 dark:text-rose-400",
  },
  facebook: {
    bar: "from-blue-500/70 via-blue-500/25 to-transparent",
    icon: "border-blue-500/25 bg-blue-500/10",
    glow: "bg-blue-500/15",
    status: "border-blue-500/25 bg-blue-500/10 text-blue-600 dark:text-blue-400",
  },
  tiktok: {
    bar: "from-fuchsia-500/70 via-cyan-500/25 to-transparent",
    icon: "border-fuchsia-500/25 bg-fuchsia-500/10",
    glow: "bg-fuchsia-500/15",
    status: "border-fuchsia-500/25 bg-fuchsia-500/10 text-fuchsia-600 dark:text-fuchsia-400",
  },
};

const HEADER_BADGES = [
  { icon: ShieldCheck, label: "Preview + download" },
  { icon: CheckCircle2, label: "5 platforms" },
  { icon: KeyRound, label: "Optional API keys" },
];

export const SupportedPlatformsPage: React.FC = () => {
  const prefersReducedMotion = useReducedMotion();
  const [platforms, setPlatforms] = useState<PlatformCapabilityInfo[]>(FALLBACK_PLATFORMS);

  useEffect(() => {
    let active = true;
    fetchPlatformsStatus()
      .then((data) => {
        if (active && data.length > 0) setPlatforms(data);
      })
      .catch(() => {
        // Keep clean fallback documentation if backend is offline during static preview
      });
    return () => {
      active = false;
    };
  }, []);

  return (
    <div className="thin-scrollbar h-full min-h-0 overflow-y-auto px-4 py-2.5 sm:px-6 sm:py-3">
      <div className="page-enter mx-auto flex min-h-full w-full max-w-5xl flex-col gap-2">
        {/* Compact single-page header: Back pill, title, badges and summary in one band. */}
        <section className="relative shrink-0 overflow-hidden rounded-2xl border border-downly-border bg-downly-card/90 px-4 py-2 shadow-downly-card sm:px-5">
          <div aria-hidden="true" className="pointer-events-none absolute inset-0">
            <div className="hero-grid absolute inset-0 opacity-50" />
            <div className="ambient-orb -right-16 -top-24 h-44 w-44 bg-downly-accent/20" />
          </div>

          <div className="relative flex flex-col gap-1.5">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
              <BackButton />
              <span className="inline-flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.16em] text-downly-accent">
                <Globe2 className="h-3 w-3" />
                Platforms
              </span>
              <h1 className="min-w-0 text-lg font-bold tracking-[-0.025em] text-downly-text sm:text-xl">
                Supported Platforms &amp; Capabilities
              </h1>
              <div className="flex flex-wrap gap-1.5 md:ml-auto">
                {HEADER_BADGES.map(({ icon: Icon, label }) => (
                  <span
                    key={label}
                    className="inline-flex items-center gap-1 rounded-full border border-downly-border bg-downly-bg/50 px-2.5 py-0.5 text-[9.5px] font-medium leading-tight text-downly-textSecondary"
                  >
                    <Icon className="h-3 w-3 text-downly-cyan" />
                    {label}
                  </span>
                ))}
              </div>
            </div>

            <p className="text-[10.5px] leading-snug text-downly-textSecondary">
              DOWNLY previews and downloads public media from YouTube, Instagram, Pinterest,
              Facebook, and TikTok. Preview metadata comes from official oEmbed endpoints and public
              pages, while download formats come from the extraction engine when enabled.
              Availability is not guaranteed: platform changes, login gates, and rate limits can
              affect results.
            </p>
          </div>
        </section>

        {/* Five compact capability rows; natural row heights keep the whole page
            on one screen without scrolling. */}
        <div className="grid gap-1.5">
          {platforms.map((item, idx) => {
            const style = PLATFORM_STYLES[item.platform];
            return (
              <motion.article
                key={item.platform}
                initial={prefersReducedMotion ? { opacity: 0 } : { opacity: 0, y: 8 }}
                animate={prefersReducedMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
                transition={{ duration: 0.22, delay: idx * 0.035 }}
                className="feature-card relative grid min-h-0 items-center gap-x-3 gap-y-1.5 overflow-hidden rounded-xl border border-downly-border bg-downly-card/95 px-3 py-1.5 shadow-downly-card sm:px-3.5 lg:grid-cols-[minmax(0,1.05fr)_minmax(0,1.7fr)_minmax(0,1.3fr)]"
              >
                <div
                  aria-hidden="true"
                  className={`pointer-events-none absolute inset-x-0 top-0 h-px bg-gradient-to-r ${style.bar}`}
                />
                <div
                  aria-hidden="true"
                  className={`ambient-orb -right-12 -top-16 h-32 w-32 ${style.glow}`}
                />

                <div className="relative flex min-w-0 items-center gap-2.5">
                  <div
                    className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border ${style.icon}`}
                  >
                    <PlatformIcon platform={item.platform} className="h-4 w-4" />
                  </div>
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5">
                      <h2 className="text-[12.5px] font-semibold leading-tight tracking-tight text-downly-text">
                        {item.display_name}
                      </h2>
                      <span className="font-mono text-[8.5px] font-semibold uppercase tracking-wider text-downly-textSecondary">
                        {String(idx + 1).padStart(2, "0")}
                      </span>
                      <span
                        className={`inline-flex items-center gap-1 rounded-full border px-1.5 py-px text-[8px] font-medium leading-tight ${
                          item.official_api_configured
                            ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400"
                            : style.status
                        }`}
                      >
                        <CheckCircle2 className="h-2 w-2" />
                        {item.official_api_configured
                          ? "API Key Configured"
                          : "Public Metadata Mode"}
                      </span>
                    </div>
                    <div className="mt-0.5 flex items-start gap-1 text-[9px] leading-snug text-downly-textSecondary">
                      <Globe2 className="mt-px h-2.5 w-2.5 shrink-0" />
                      <span className="break-words font-mono">
                        {item.supported_domains.join(", ")}
                      </span>
                    </div>
                  </div>
                </div>

                <div className="relative min-w-0 rounded-lg border border-downly-border/60 bg-downly-bgSecondary/60 px-2 py-1">
                  <h3 className="flex items-center gap-1 text-[8.5px] font-semibold uppercase tracking-[0.12em] text-emerald-600 dark:text-emerald-400">
                    <CheckCircle2 className="h-2.5 w-2.5" />
                    What Works
                  </h3>
                  <p className="mt-0.5 text-[10px] leading-[1.35] text-downly-textSecondary">
                    {item.capability_summary}
                  </p>
                </div>

                <div className="relative min-w-0 rounded-lg border border-downly-border/60 bg-downly-bgSecondary/60 px-2 py-1">
                  <h3 className="flex items-center gap-1 text-[8.5px] font-semibold uppercase tracking-[0.12em] text-amber-600 dark:text-amber-400">
                    <AlertCircle className="h-2.5 w-2.5" />
                    Platform Limitations
                  </h3>
                  <p className="mt-0.5 text-[10px] leading-[1.35] text-downly-textSecondary">
                    {item.limitations}
                  </p>
                </div>
              </motion.article>
            );
          })}
        </div>

        <div className="mt-auto flex shrink-0 items-start gap-2 rounded-xl border border-downly-border bg-downly-card/80 px-3 py-1.5 text-[9.5px] leading-snug text-downly-textSecondary">
          <ShieldCheck className="mt-px h-3.5 w-3.5 shrink-0 text-downly-cyan" />
          <p>
            Platform APIs and public pages change over time. DOWNLY only offers what a platform
            exposes publicly at request time and removes temporary download files after delivery or
            expiry. No tracking. Pasted URLs are never stored permanently.
          </p>
        </div>
      </div>
    </div>
  );
};
