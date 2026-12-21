import React, { useEffect } from "react";
import { BrowserRouter, NavLink, Route, Routes, useLocation } from "react-router-dom";
import { MotionConfig } from "framer-motion";
import { SlidersHorizontal } from "lucide-react";
import { ParticleBackground } from "./components/ParticleBackground";
import { InputContextMenu } from "./components/InputContextMenu";
import { TopBar } from "./components/TopBar";
import { useTheme, type ThemeMode } from "./hooks/useTheme";
import { AboutPage } from "./pages/AboutPage";
import { ContactPage } from "./pages/ContactPage";
import { FaqPage } from "./pages/FaqPage";
import { HomePage } from "./pages/HomePage";
import { HowItWorksPage } from "./pages/HowItWorksPage";
import { PrivacyPolicyPage } from "./pages/PrivacyPolicyPage";
import { RecentDownloadsPage } from "./pages/RecentDownloadsPage";
import { SettingsPage } from "./pages/SettingsPage";
import { SupportedPlatformsPage } from "./pages/SupportedPlatformsPage";
import { TermsOfServicePage } from "./pages/TermsOfServicePage";

const DEFAULT_TITLE = "DOWNLY — Media Preview & Downloader";

interface PageMeta {
  title: string;
  heading: string;
}

const PAGE_META: Record<string, PageMeta> = {
  "/": { title: DEFAULT_TITLE, heading: "Downloader" },
  "/recent": { title: "Recent Downloads — DOWNLY", heading: "Recent Downloads" },
  "/platforms": { title: "Supported Platforms — DOWNLY", heading: "Supported Platforms" },
  "/settings": { title: "Settings — DOWNLY", heading: "Settings" },
  "/how-it-works": { title: "How It Works — DOWNLY", heading: "How It Works" },
  "/about": { title: "About — DOWNLY", heading: "About" },
  "/privacy": { title: "Privacy Policy — DOWNLY", heading: "Privacy Policy" },
  "/terms": { title: "Terms of Service — DOWNLY", heading: "Terms of Service" },
  "/faq": { title: "FAQ — DOWNLY", heading: "FAQ" },
  "/contact": { title: "Contact & Copyright Takedown — DOWNLY", heading: "Contact & Takedown" },
};

const FALLBACK_META = PAGE_META["/"];

const RouteEffects: React.FC = () => {
  const { pathname, hash } = useLocation();

  useEffect(() => {
    document.title = (PAGE_META[pathname] ?? FALLBACK_META).title;

    if (hash) {
      const target = document.getElementById(hash.slice(1));
      target?.scrollIntoView?.({ behavior: "smooth", block: "start" });
    }
  }, [pathname, hash]);

  return null;
};

/** Inner pages scroll inside their own panel; the desktop window itself never scrolls. */
const ScrollPage: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <div className="thin-scrollbar h-full min-h-0 overflow-y-auto">
    <div className="page-enter">{children}</div>
  </div>
);

const AppRoutes: React.FC<{ theme: ThemeMode; onToggleTheme: () => void }> = ({
  theme,
  onToggleTheme,
}) => (
  <main className="h-full min-h-0 min-w-0 overflow-hidden">
    <Routes>
      <Route path="/" element={<HomePage />} />
      <Route path="/recent" element={<RecentDownloadsPage />} />
      <Route
        path="/settings"
        element={<SettingsPage theme={theme} onToggleTheme={onToggleTheme} />}
      />
      <Route
        path="/platforms"
        element={<SupportedPlatformsPage />}
      />
      <Route
        path="/about"
        element={<AboutPage />}
      />
      <Route path="/how-it-works" element={<HowItWorksPage />} />
      <Route
        path="/privacy"
        element={
          <ScrollPage>
            <PrivacyPolicyPage />
          </ScrollPage>
        }
      />
      <Route
        path="/terms"
        element={
          <ScrollPage>
            <TermsOfServicePage />
          </ScrollPage>
        }
      />
      <Route
        path="/faq"
        element={
          <ScrollPage>
            <FaqPage />
          </ScrollPage>
        }
      />
      <Route
        path="/contact"
        element={
          <ScrollPage>
            <ContactPage />
          </ScrollPage>
        }
      />
      <Route path="*" element={<HomePage />} />
    </Routes>
  </main>
);

export const AppShell: React.FC = () => {
  const { theme, toggleTheme } = useTheme();
  const location = useLocation();
  const meta = PAGE_META[location.pathname] ?? FALLBACK_META;

  return (
    <MotionConfig reducedMotion="user">
      {/* Fixed particle-network backdrop sits at z-0 behind everything; the app
          shell is lifted above it (relative z-10) and keeps a transparent
          background so the light particle canvas (or dark variant) shows through. */}
      <ParticleBackground />
      <InputContextMenu />
      <div className="relative z-10 flex h-screen w-screen flex-col overflow-hidden text-downly-text">
        <TopBar title={meta.heading} />
        <div className="relative min-h-0 flex-1 overflow-hidden">
          <RouteEffects />
          <AppRoutes theme={theme} onToggleTheme={toggleTheme} />
          {/* Settings button floats at the bottom-left corner of the workspace, where the
              old sidebar used to keep it. */}
          <NavLink
            to="/settings"
            aria-label="Settings"
            title="Settings"
            className={({ isActive }) =>
              `group absolute bottom-3 left-3 z-30 inline-flex items-center gap-1.5 rounded-full border px-3.5 py-2 text-xs font-semibold shadow-[0_12px_32px_-14px_rgba(0,0,0,0.75)] backdrop-blur-xl transition-all duration-200 ${
                isActive
                  ? "border-downly-accent/55 bg-downly-card text-downly-text shadow-[0_0_24px_-10px_rgba(124,92,252,0.9)]"
                  : "border-downly-border bg-downly-card/95 text-downly-textSecondary hover:-translate-y-0.5 hover:border-downly-accent/45 hover:text-downly-text"
              }`
            }
          >
            <SlidersHorizontal className="h-3.5 w-3.5 text-downly-accent transition-transform duration-200 group-hover:-rotate-6" />
            Settings
          </NavLink>
        </div>
      </div>
    </MotionConfig>
  );
};

export function App() {
  return (
    <BrowserRouter>
      <AppShell />
    </BrowserRouter>
  );
}

export default App;
