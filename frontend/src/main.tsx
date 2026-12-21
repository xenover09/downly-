import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import "./styles/index.css";

/**
 * Desktop-shell heartbeat: tell the Python launcher the UI really loaded
 * and JavaScript is running. Without it, a WebView2 surface that fails to
 * paint looks like a pure black frameless window and the launcher's
 * watchdog offers the browser fallback instead. No-op on the website.
 */
function notifyDesktopShell(): void {
  const api = (
    window as { pywebview?: { api?: { ui_ready?: (source: string) => void } } }
  ).pywebview?.api;
  try {
    api?.ui_ready?.("app");
    // Paint heartbeat: double rAF means the compositor produced frames.
    requestAnimationFrame(() =>
      requestAnimationFrame(() => {
        try { api?.ui_ready?.("paint"); } catch { /* ignore */ }
      }),
    );
  } catch {
    /* desktop shell only; ignore on web */
  }
}
window.addEventListener("pywebviewready", notifyDesktopShell);
notifyDesktopShell();

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);
