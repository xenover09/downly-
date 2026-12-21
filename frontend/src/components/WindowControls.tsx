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
 */

interface PywebviewApi {
  window_mode?: () => Promise<string>;
  minimize: () => Promise<void>;
  toggle_maximize: () => Promise<boolean>;
  is_maximized: () => Promise<boolean>;
  close: () => Promise<void>;
}

declare global {
  interface Window {
    pywebview?: { api?: PywebviewApi };
  }
}

function desktopApi(): PywebviewApi | undefined {
  return typeof window !== "undefined" ? window.pywebview?.api : undefined;
}

export interface DesktopWindow {
  isDesktop: boolean;
  isMaximized: boolean;
  minimize: () => void;
  toggleMaximize: () => void;
  close: () => void;
}

export function useDesktopWindow(): DesktopWindow {
  const [isDesktop, setIsDesktop] = useState<boolean>(() => Boolean(desktopApi()));
  const [isMaximized, setIsMaximized] = useState(false);

  useEffect(() => {
    const sync = () => {
      const api = desktopApi();
      if (api?.window_mode) {
        // Native title bar present (v1.3.2+): hide custom controls.
        api
          .window_mode()
          .then((mode) => setIsDesktop(mode === "frameless"))
          .catch(() => setIsDesktop(false));
      } else {
        setIsDesktop(Boolean(api));
      }
      if (api) {
        api
          .is_maximized()
          .then(setIsMaximized)
          .catch(() => undefined);
      }
    };
    sync();
    // pywebview injects its API after page load and fires this event.
    window.addEventListener("pywebviewready", sync);
    // Keep the maximize/restore icon in sync when the OS maximizes or
    // restores the window (Win+Up, drag to edge, taskbar, ...).
    let timer: number | undefined;
    const onResize = () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(sync, 150);
    };
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("pywebviewready", sync);
      window.removeEventListener("resize", onResize);
      window.clearTimeout(timer);
    };
  }, []);

  const minimize = useCallback(() => {
    desktopApi()
      ?.minimize()
      .catch(() => undefined);
  }, []);

  const toggleMaximize = useCallback(() => {
    desktopApi()
      ?.toggle_maximize()
      .then(setIsMaximized)
      .catch(() => undefined);
  }, []);

  const close = useCallback(() => {
    desktopApi()
      ?.close()
      .catch(() => undefined);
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
