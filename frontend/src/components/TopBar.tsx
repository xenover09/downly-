import React, { useEffect, useRef } from "react";
import { Link, NavLink } from "react-router-dom";
import { motion } from "framer-motion";
import { Info } from "lucide-react";
import { DownlyLogo } from "./BrandIcons";
import { WindowControls, useDesktopWindow } from "./WindowControls";

interface TopBarProps {
  title: string;
}

const NAV_ITEMS = [
  { to: "/", label: "Home", end: true },
  { to: "/recent", label: "Recent Downloads", end: false },
  { to: "/platforms", label: "Supported Platforms", end: false },
] as const;

const ACTION_PILL_BASE =
  "group inline-flex shrink-0 items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium transition-all duration-200";
const ACTION_PILL_ACTIVE =
  "border-downly-accent/40 bg-downly-accent/10 text-downly-text shadow-[0_0_22px_-12px_rgba(124,92,252,0.95)]";
const ACTION_PILL_IDLE =
  "border-downly-border bg-downly-card/70 text-downly-textSecondary hover:-translate-y-px hover:border-downly-accent/45 hover:bg-downly-card hover:text-downly-text";

/**
 * Single full-width desktop strip: DOWNLY brand, current page title, the original
 * DOWNLY pill navbar (Home / Recent Downloads / Supported Platforms), plus a compact
 * About pill on the right. Settings lives in a floating bottom-left button inside
 * the app shell. There is no separate sidebar header.
 *
 * In the desktop app the native title bar is removed (frameless window), so this
 * header doubles as the title bar: it is the pywebview drag region, About shifts
 * left, and minimize / maximize / close buttons sit at the far right. In a
 * normal browser none of that appears and the header is unchanged.
 */
export const TopBar: React.FC<TopBarProps> = ({ title }) => {
  const desktopWindow = useDesktopWindow();
  const headerRef = useRef<HTMLElement>(null);

  // Dragging starts from empty header space only: keep mousedown on links,
  // buttons and the nav from reaching pywebview's drag-region handler so
  // they stay clickable.
  useEffect(() => {
    const header = headerRef.current;
    if (!header || !desktopWindow.isDesktop) return;
    const stopDrag = (event: Event) => event.stopPropagation();
    const interactive = header.querySelectorAll("a, button, nav, input, select, textarea");
    interactive.forEach((el) => el.addEventListener("mousedown", stopDrag, true));
    return () =>
      interactive.forEach((el) => el.removeEventListener("mousedown", stopDrag, true));
  }, [desktopWindow.isDesktop]);

  const handleDoubleClick = (event: React.MouseEvent) => {
    if (!desktopWindow.isDesktop) return;
    if ((event.target as HTMLElement).closest("a, button, nav")) return;
    desktopWindow.toggleMaximize();
  };

  return (
  <header
    ref={headerRef}
    onDoubleClick={handleDoubleClick}
    className={`relative z-20 flex h-[58px] shrink-0 items-center gap-2 border-b border-downly-border/70 bg-downly-bg/80 px-3 backdrop-blur-xl sm:gap-3 sm:px-4 lg:px-5 ${
      desktopWindow.isDesktop ? "pywebview-drag-region select-none" : ""
    }`}
  >
    {/* Brand */}
    <Link
      to="/"
      aria-label="DOWNLY Home"
      className="group flex shrink-0 items-center gap-2.5 transition-opacity hover:opacity-95"
    >
      <span className="relative inline-flex h-9 w-9 shrink-0 items-center justify-center">
        <DownlyLogo className="h-9 w-9 transition-transform duration-200 group-hover:scale-105" />
      </span>
      <span className="hidden min-w-0 flex-col md:flex">
        <span className="text-[15px] font-bold leading-tight tracking-[0.1em] text-downly-text">
          DOWNLY
        </span>
        <span className="text-[9px] font-semibold uppercase tracking-[0.22em] text-downly-accent">
          Desktop Studio
        </span>
      </span>
    </Link>

    <span aria-hidden="true" className="hidden h-7 w-px shrink-0 bg-downly-border/70 lg:block" />

    {/* Current page title */}
    <div className="hidden min-w-0 shrink-0 items-center gap-2.5 min-[960px]:flex">
      <span className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-lg border border-downly-accent/25 bg-downly-accent/10">
        <span className="h-1.5 w-1.5 rounded-full bg-downly-cyan shadow-[0_0_8px_rgba(34,211,238,0.9)]" />
      </span>
      <span className="truncate text-[13px] font-semibold tracking-[-0.01em] text-downly-text">
        {title}
      </span>
    </div>

    {/* Original pill navbar */}
    <nav
      aria-label="Primary navigation"
      className="mx-auto flex min-w-0 items-center gap-0.5 overflow-x-auto whitespace-nowrap rounded-full border border-downly-border/80 bg-downly-bgSecondary/70 p-1 shadow-[inset_0_1px_0_rgba(255,255,255,0.04)] backdrop-blur [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
    >
      {NAV_ITEMS.map((item) => (
        <NavLink
          key={item.to}
          to={item.to}
          end={item.end}
          className={({ isActive }) =>
            `relative shrink-0 whitespace-nowrap rounded-full px-3 py-1.5 text-[12.5px] font-medium transition-colors duration-200 lg:px-3.5 lg:text-[13px] ${
              isActive ? "text-downly-text" : "text-downly-textSecondary hover:text-downly-text"
            }`
          }
        >
          {({ isActive }) => (
            <>
              {isActive && (
                <motion.span
                  layoutId="topbar-active-pill"
                  aria-hidden="true"
                  className="absolute inset-0 rounded-full border border-downly-accent/35 bg-gradient-to-r from-downly-accent/20 to-downly-cyan/10 shadow-[0_0_20px_-8px_rgba(124,92,252,0.8)]"
                  transition={{ type: "spring", stiffness: 420, damping: 34 }}
                />
              )}
              <span className="relative z-10">{item.label}</span>
            </>
          )}
        </NavLink>
      ))}
    </nav>

    {/* Compact right-side action: About pill (Settings sits bottom-left of the shell).
        In the desktop app About shifts left to make room for the window controls. */}
    <div className="flex shrink-0 items-center gap-1.5">
      <NavLink
        to="/about"
        className={({ isActive }) =>
          `${ACTION_PILL_BASE} ${isActive ? ACTION_PILL_ACTIVE : ACTION_PILL_IDLE}`
        }
      >
        <Info className="h-3.5 w-3.5" />
        About
      </NavLink>
    </div>

    {/* Desktop-only minimize / maximize / close (frameless window) */}
    <WindowControls desktopWindow={desktopWindow} />
  </header>
  );
};
