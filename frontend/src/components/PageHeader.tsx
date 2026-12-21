import React from "react";
import { motion, useReducedMotion } from "framer-motion";
import { BackButton } from "./BackButton";

interface PageHeaderProps {
  eyebrow: string;
  title: React.ReactNode;
  description: React.ReactNode;
  icon?: React.ReactNode;
  children?: React.ReactNode;
}

/**
 * Shared inner-page hero. Gives every page the same polished header while
 * keeping navigation instant (no async/lazy content).
 */
export const PageHeader: React.FC<PageHeaderProps> = ({
  eyebrow,
  title,
  description,
  icon,
  children,
}) => {
  const prefersReducedMotion = useReducedMotion();

  return (
    <>
      <BackButton className="mb-3" />
      <header className="relative overflow-hidden rounded-3xl border border-downly-border bg-downly-card p-6 shadow-downly-card sm:p-10">
      <div aria-hidden="true" className="pointer-events-none absolute inset-0">
        <div className="hero-grid absolute inset-0 opacity-70" />
        <div className="ambient-orb -right-16 -top-24 h-64 w-64 bg-downly-accent/25" />
        <div className="ambient-orb -bottom-32 left-8 h-56 w-56 bg-downly-cyan/15" />
      </div>

      <motion.div
        initial={prefersReducedMotion ? { opacity: 0 } : { opacity: 0, y: 12 }}
        animate={prefersReducedMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
        transition={{ duration: 0.3, ease: "easeOut" }}
        className="relative max-w-3xl"
      >
        <span className="inline-flex items-center gap-2 rounded-full border border-downly-border bg-downly-bg/60 py-1 pl-1.5 pr-3 text-[11px] font-semibold uppercase tracking-[0.18em] text-downly-textSecondary backdrop-blur-sm">
          {icon ? (
            <span className="inline-flex h-6 w-6 items-center justify-center rounded-full bg-downly-accent/15 text-downly-accent">
              {icon}
            </span>
          ) : (
            <span className="ml-2 inline-block h-1.5 w-1.5 rounded-full bg-downly-accent" />
          )}
          {eyebrow}
        </span>

        <h1 className="mt-5 text-balance text-3xl font-bold tracking-[-0.03em] text-downly-text sm:text-[2.6rem] sm:leading-[1.12]">
          {title}
        </h1>

        <p className="mt-4 max-w-2xl text-base leading-relaxed text-downly-textSecondary">
          {description}
        </p>

        {children}
      </motion.div>
      </header>
    </>
  );
};
