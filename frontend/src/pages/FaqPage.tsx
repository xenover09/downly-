import React, { useMemo, useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { ChevronDown, HelpCircle, Search, X } from "lucide-react";
import { PageHeader } from "../components/PageHeader";

const FAQ_ITEMS = [
  {
    q: "What does DOWNLY do?",
    a: "DOWNLY is a learning project for previewing and downloading publicly available media from YouTube, Instagram, Pinterest, Facebook, and TikTok links. Paste a public link to see its title, creator, thumbnail, and available formats, then download the quality you choose when the platform exposes it publicly.",
  },
  {
    q: "How do downloads work?",
    a: "When the extraction engine is enabled on the server, DOWNLY lists real available formats for the public link. Choosing Download starts a temporary background job that extracts the selected format and streams it to your browser with live progress. You can cancel an active job or retry a failed one, and temporary server files are removed after delivery or when the job expires. If the engine is not enabled on a deployment, DOWNLY still shows public preview details.",
  },
  {
    q: "Can I download private, login-gated, or DRM-protected posts?",
    a: "No. DOWNLY never bypasses login walls, DRM, private accounts, or paid access. Only publicly accessible media that the platform and extraction engine expose can be previewed or downloaded.",
  },
  {
    q: "Why can a YouTube link sometimes fail?",
    a: "DOWNLY tries the extraction engine first for available formats and metadata, and can fall back to YouTube's public oEmbed metadata (with optional Data API enrichment). Private, age-restricted, removed, or embedding-disabled videos are unavailable, so DOWNLY explains that clearly. Merged high-quality video and MP3 conversion need FFmpeg installed on the backend host.",
  },
  {
    q: "Why do some public Instagram, Facebook, or TikTok links fail?",
    a: "Some public links require login, are region-restricted, have been removed, or do not expose public metadata or media. DOWNLY never bypasses login walls or private accounts; when details or formats are unavailable, it shows a clear message explaining why.",
  },
  {
    q: "What works on TikTok links?",
    a: "DOWNLY safely resolves short share links (vm.tiktok.com, vt.tiktok.com, and tiktok.com/t/…) and previews public video and photo posts via TikTok's official oEmbed metadata, including cover thumbnail downloads. Full video and photo formats are offered through the extraction engine when enabled and publicly accessible; private, login-gated, removed, or region-restricted posts are unavailable.",
  },
  {
    q: "What works on Pinterest and pin.it links?",
    a: "DOWNLY safely resolves pin.it short links and shows or downloads public Pin images and video covers when the public page exposes them. Private boards and login-gated Pins are unavailable.",
  },
  {
    q: "Why did my URL return an 'Unsupported' or 'Invalid' error?",
    a: "For security (SSRF protection), DOWNLY only accepts well-formed http:// or https:// URLs belonging to allowlisted YouTube, Instagram, Pinterest, Facebook, or TikTok domains. IP addresses, localhost URLs, embedded credentials, and non-supported websites are blocked.",
  },
  {
    q: "What data does DOWNLY store?",
    a: "No tracking. Pasted URLs are never stored permanently. Rate-limit counters and preview details are kept in memory only and expire automatically, and temporary download files are removed after delivery or when the job expires. Your theme preference stays in your browser's localStorage.",
  },
];

export const FaqPage: React.FC = () => {
  const [openKey, setOpenKey] = useState<string | null>(FAQ_ITEMS[0].q);
  const [query, setQuery] = useState("");
  const prefersReducedMotion = useReducedMotion();

  const filteredItems = useMemo(() => {
    const term = query.trim().toLowerCase();
    if (!term) return FAQ_ITEMS;
    return FAQ_ITEMS.filter(
      (item) => item.q.toLowerCase().includes(term) || item.a.toLowerCase().includes(term)
    );
  }, [query]);

  return (
    <div className="mx-auto max-w-3xl px-4 py-10 sm:px-6 sm:py-14">
      <PageHeader
        eyebrow="Help Center"
        title="Frequently Asked Questions"
        description="Common questions about previews, downloads, supported platforms, privacy, and limitations."
        icon={<HelpCircle className="h-3.5 w-3.5" />}
      >
        <div className="relative mt-6 max-w-md">
          <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-downly-textSecondary" />
          <input
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search questions..."
            aria-label="Search frequently asked questions"
            className="min-h-[44px] w-full rounded-xl border border-downly-border bg-downly-bgSecondary/80 pl-10 pr-10 text-sm text-downly-text placeholder:text-downly-textSecondary/70 transition-all focus:border-downly-accent/70 focus:shadow-[0_0_0_3px_var(--downly-ring)] focus:outline-none"
          />
          {query && (
            <button
              type="button"
              onClick={() => setQuery("")}
              aria-label="Clear search"
              className="absolute right-2.5 top-1/2 inline-flex h-7 w-7 -translate-y-1/2 items-center justify-center rounded-lg text-downly-textSecondary transition-colors hover:bg-downly-cardHover hover:text-downly-text"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
      </PageHeader>

      <div className="mt-6 flex items-center justify-between px-1">
        <p className="text-xs font-medium uppercase tracking-[0.14em] text-downly-textSecondary">
          {query ? `${filteredItems.length} matching question${filteredItems.length === 1 ? "" : "s"}` : "Popular questions"}
        </p>
        <p className="text-xs text-downly-textSecondary">{FAQ_ITEMS.length} total</p>
      </div>

      <div className="mt-3 space-y-3">
        {filteredItems.map((item, idx) => {
          const isOpen = openKey === item.q;
          return (
            <div
              key={item.q}
              className={`overflow-hidden rounded-2xl border bg-downly-card transition-colors ${
                isOpen ? "border-downly-accent/40" : "border-downly-border hover:border-downly-accent/25"
              }`}
            >
              <button
                type="button"
                aria-expanded={isOpen}
                onClick={() => setOpenKey(isOpen ? null : item.q)}
                className="flex min-h-[60px] w-full items-center gap-3.5 px-4 py-4 text-left transition-colors hover:bg-downly-cardHover sm:px-5"
              >
                <span className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-downly-border bg-downly-bgSecondary font-mono text-[11px] font-semibold text-downly-textSecondary">
                  {String(idx + 1).padStart(2, "0")}
                </span>
                <span className="flex-1 text-sm font-semibold text-downly-text sm:text-base">
                  {item.q}
                </span>
                <span
                  className={`inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-full border transition-all duration-200 ${
                    isOpen
                      ? "rotate-180 border-downly-accent/40 bg-downly-accent/10 text-downly-accent"
                      : "border-downly-border bg-downly-bgSecondary text-downly-textSecondary"
                  }`}
                >
                  <ChevronDown className="h-4 w-4" />
                </span>
              </button>

              <AnimatePresence initial={false}>
                {isOpen && (
                  <motion.div
                    initial={prefersReducedMotion ? { opacity: 0 } : { opacity: 0, height: 0 }}
                    animate={prefersReducedMotion ? { opacity: 1 } : { opacity: 1, height: "auto" }}
                    exit={prefersReducedMotion ? { opacity: 0 } : { opacity: 0, height: 0 }}
                    transition={{ duration: 0.2 }}
                    className="overflow-hidden"
                  >
                    <p className="border-t border-downly-border/60 px-5 py-4 pl-[3.85rem] text-sm leading-relaxed text-downly-textSecondary">
                      {item.a}
                    </p>
                  </motion.div>
                )}
              </AnimatePresence>
            </div>
          );
        })}

        {filteredItems.length === 0 && (
          <div className="rounded-2xl border border-downly-border bg-downly-card p-8 text-center">
            <span className="mx-auto inline-flex h-11 w-11 items-center justify-center rounded-2xl border border-downly-border bg-downly-bgSecondary text-downly-textSecondary">
              <Search className="h-5 w-5" />
            </span>
            <h2 className="mt-3 text-base font-semibold text-downly-text">No matching questions</h2>
            <p className="mt-1 text-sm text-downly-textSecondary">
              Try a shorter phrase like “privacy”, “YouTube”, or “Pinterest”.
            </p>
            <button
              type="button"
              onClick={() => setQuery("")}
              className="mt-4 text-sm font-medium text-downly-accent transition-colors hover:text-downly-text"
            >
              Clear search
            </button>
          </div>
        )}
      </div>
    </div>
  );
};
