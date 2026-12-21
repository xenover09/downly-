import React, { useCallback, useState } from "react";
import { motion, useReducedMotion } from "framer-motion";
import { Sparkles } from "lucide-react";
import { DownloaderWorkspace } from "../components/DownloaderWorkspace";

export const HomePage: React.FC = () => {
  const prefersReducedMotion = useReducedMotion();
  const [workspaceActive, setWorkspaceActive] = useState(false);
  const handleActivityChange = useCallback((active: boolean) => setWorkspaceActive(active), []);

  return (
    <div className="relative flex h-full min-h-0 flex-col overflow-hidden">
      {/* The page backdrop is the app-wide interactive particle network
          (ParticleBackground, fixed behind the UI); nothing extra is painted here. */}

      <section className="relative z-10 mx-auto flex h-full min-h-0 w-full max-w-[1000px] flex-col px-3 pb-3 pt-3 sm:px-5 sm:pb-4 sm:pt-4">
        {/* Centered Home content sitting directly on the app-wide particle
            background: no card fill and no border outline around it. */}
        <div
          data-testid="home-hero-panel"
          className={`relative flex h-full min-h-0 flex-col transition-[padding] duration-300 ${
            workspaceActive
              ? "px-4 pb-4 pt-4 sm:px-7 sm:pb-5 sm:pt-5"
              : "px-4 pb-5 pt-5 sm:px-8 sm:pb-7 sm:pt-7"
          }`}
        >

          <div
            className={`relative flex min-h-0 flex-1 flex-col ${
              workspaceActive ? "" : "justify-center"
            }`}
          >
            <motion.div
              layout
              initial={prefersReducedMotion ? { opacity: 0 } : { opacity: 0, y: 8 }}
              animate={
                prefersReducedMotion
                  ? { opacity: 1 }
                  : { opacity: 1, y: workspaceActive ? 0 : -10 }
              }
              transition={{ duration: 0.3, ease: "easeOut" }}
              className={`mx-auto flex w-full max-w-2xl shrink-0 flex-col items-center text-center ${
                workspaceActive ? "mb-2.5" : "mb-4"
              }`}
            >
              {workspaceActive ? (
                <div className="flex flex-wrap items-center justify-center gap-x-2.5 gap-y-1">
                  <span className="inline-flex items-center gap-1.5 rounded-full border border-downly-accent/25 bg-downly-accent/[0.07] px-2.5 py-0.5 text-[9px] font-semibold uppercase tracking-[0.18em] text-downly-accent">
                    <Sparkles className="h-2.5 w-2.5" />
                    DOWNLY Desktop
                  </span>
                  <h1 className="text-balance text-[16px] font-bold leading-tight tracking-[-0.025em] text-downly-text sm:text-[18px]">
                    Download Your Favorite Media.{" "}
                    <span className="text-gradient">In One Place.</span>
                  </h1>
                </div>
              ) : (
                <>
                  <span className="inline-flex items-center gap-1.5 rounded-full border border-downly-accent/25 bg-downly-accent/[0.07] px-2.5 py-0.5 text-[10px] font-semibold uppercase tracking-[0.18em] text-downly-accent">
                    <Sparkles className="h-3 w-3" />
                    DOWNLY Desktop
                  </span>
                  <h1 className="mt-2 text-balance text-[24px] font-bold leading-[1.12] tracking-[-0.03em] text-downly-text sm:text-[31px]">
                    Download Your Favorite Media.{" "}
                    <span className="text-gradient">In One Place.</span>
                  </h1>
                  <p className="mx-auto mt-1.5 max-w-xl text-[12.5px] leading-relaxed text-downly-textSecondary sm:text-[13px]">
                    Paste a public link from YouTube, Instagram, Pinterest, Facebook, or TikTok —
                    preview available formats and save them straight to your PC.
                  </p>
                </>
              )}
            </motion.div>

            <div id="preview" className={workspaceActive ? "min-h-0 flex-1" : "shrink-0"}>
              <DownloaderWorkspace onActivityChange={handleActivityChange} />
            </div>
          </div>
        </div>
      </section>
    </div>
  );
};
