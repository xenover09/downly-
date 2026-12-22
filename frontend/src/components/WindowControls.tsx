import React, { useCallback, useEffect, useState } from "react";
import { Copy, Minus, Square, X } from "lucide-react";

/**
 * Custom window controls for the frameless desktop app.
 *
 * The native title bar is removed in the desktop shell (pywebview
 * frameless=True), so the header renders minimize / maximize-restore /
 * close buttons that call window.pywebview.api. In a normal browser
 * window.pywebview does not exist and nothing here renders, so the web
 * header looks exactly as before.
 *
 * Defensive by design: pywebview injects its JS API asynchronously after
 * navigation, and older/newer shells may expose a different subset of
 * methods. Every call is feature-detected so a missing method can never
 * throw during render and blank the whole app.
 */

interface PywebviewApi {
  window_mode?: () => Promise<string> | string;
  minimize?: () => Promise<void> | void;
  toggle_maximize?: () => Promise<boolean> | boolean;
  is_maximized?: () => Promise<boolean> | boolean;
  close?: () => Promise<void> | void;
}

declare global {
  interface Window {
    pywebview?: { api?: PywebviewApi };
  }
}

function desktopApi(): PywebviewApi | undefined {
  if (typeof window === "undefined") return undefined;
  const api = window.pywebview?.api;
  return api && typeof api === "object" ? api : undefined;
}

function hasWindowMethods(api: PywebviewApi | undefined): api is PywebviewApi {
  return Boolean(
    api &&
      (typeof api.minimize === "function" ||
        typeof api.toggle_maximize === "function" ||
        typeof api.is_maximized === "function" ||
        typeof api.close === "function"),
  );
}

function callSafely<T>(fn: (() => Promise<T> | T) | undefined): Promise<T | undefined> {
  if (typeof fn !== "function") return Promise.resolve(undefined);
  try {
    return Promise.resolve(fn()).catch(() => undefined);
  } catch {
    return Promise.resolve(undefined);
  }
}

export interface DesktopWindow {
  isDesktop: boolean;
  isMaximized: boolean;
  minimize: () => void;
  toggleMaximize: () => void;
  close: () => void;
}

export function useDesktopWindow(): DesktopWindow {
  const [isDesktop, setIsDesktop] = useState<boolean>(() => hasWindowMethods(desktopApi()));
  const [isMaximized, setIsMaximized] = useState(false);

  useEffect(() => {
    let cancelled = false;
    let pollTimer: number | undefined;
    let resizeTimer: number | undefined;
    let attempts = 0;

    const syncMaximized = () => {
      const api = desktopApi();
      if (!api || typeof api.is_maximized !== "function") return;
      callSafely(() => api.is_maximized!()).then((value) => {
        if (!cancelled && typeof value === "boolean") setIsMaximized(value);
      });
    };

    const sync = () => {
      const api = desktopApi();
      if (!hasWindowMethods(api)) return false;
      if (typeof api.window_mode === "function") {
        // Only hide the custom controls when the shell explicitly reports a
        // native title bar; transient errors must not hide window buttons.
        callSafely(() => api.window_mode!()).then((mode) => {
          if (cancelled) return;
          if (typeof mode === "string") setIsDesktop(mode === "frameless");
          else setIsDesktop(true);
        });
      } else {
        setIsDesktop(true);
      }
      syncMaximized();
      return true;
    };

    const poll = () => {
      if (cancelled) return;
      if (sync()) return;
      attempts += 1;
      // pywebview injects its API after navigation; keep polling briefly.
      if (attempts < 200) pollTimer = window.setTimeout(poll, 100);
    };

    poll();
    window.addEventListener("pywebviewready", sync);

    // Keep the maximize/restore icon in sync when the OS maximizes or
    // restores the window (Win+Up, drag to edge, taskbar, double-click, ...).
    const onResize = () => {
      window.clearTimeout(resizeTimer);
      resizeTimer = window.setTimeout(syncMaximized, 150);
    };
    window.addEventListener("resize", onResize);

    return () => {
      cancelled = true;
      window.removeEventListener("pywebviewready", sync);
      window.removeEventListener("resize", onResize);
      window.clearTimeout(pollTimer);
      window.clearTimeout(resizeTimer);
    };
  }, []);

  const minimize = useCallback(() => {
    const api = desktopApi();
    if (api && typeof api.minimize === "function") void callSafely(() => api.minimize!());
  }, []);

  const toggleMaximize = useCallback(() => {
    const api = desktopApi();
    if (!api || typeof api.toggle_maximize !== "function") return;
    void callSafely(() => api.toggle_maximize!()).then((value) => {
      if (typeof value === "boolean") {
        setIsMaximized(value);
      } else if (typeof api.is_maximized === "function") {
        void callSafely(() => api.is_maximized!()).then((current) => {
          if (typeof current === "boolean") setIsMaximized(current);
        });
      }
    });
  }, []);

  const close = useCallback(() => {
    const api = desktopApi();
    if (api && typeof api.close === "function") void callSafely(() => api.close!());
  }, []);

  return { isDesktop, isMaximized, minimize, toggleMaximize, close };
}

const CONTROL_BUTTON =
  "inline-flex h-8 w-11 shrink-0 items-center justify-center rounded-lg text-downly-textSecondary transition-colors duration-150 hover:bg-downly-card hover:text-downly-text focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-downly-accent/50";

export const WindowControls: React.FC<{ desktopWindow: DesktopWindow }> = ({
  desktopWindow,
}) => {
  const { isDesktop, isMaximized, minimize, toggleMaximize, close } = desktopWindow;
  if (!isDesktop) return null;

  return (
    <div className="flex shrink-0 items-center gap-0.5" role="group" aria-label="Window controls">
      <button type="button" aria-label="Minimize" title="Minimize" className={CONTROL_BUTTON} onClick={minimize}>
        <Minus className="h-4 w-4" strokeWidth={1.8} />
      </button>
      <button
        type="button"
        aria-label={isMaximized ? "Restore" : "Maximize"}
        title={isMaximized ? "Restore" : "Maximize"}
        className={CONTROL_BUTTON}
        onClick={toggleMaximize}
      >
        {isMaximized ? (
          <Copy className="h-3.5 w-3.5 -scale-x-100" strokeWidth={1.8} />
        ) : (
          <Square className="h-3.5 w-3.5" strokeWidth={1.8} />
        )}
      </button>
      <button
        type="button"
        aria-label="Close"
        title="Close"
        className={`${CONTROL_BUTTON} hover:bg-red-500 hover:text-white`}
        onClick={close}
      >
        <X className="h-4 w-4" strokeWidth={1.8} />
      </button>
    </div>
  );
};
