import React, { useEffect } from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import "./styles/index.css";

interface DesktopUiApi {
  ui_ready?: (source: string) => void;
}

function desktopUiApi(): DesktopUiApi | undefined {
  const api = (window as { pywebview?: { api?: DesktopUiApi } }).pywebview?.api;
  return api && typeof api === "object" ? api : undefined;
}

const HEARTBEAT_POLL_MS = 100;
const HEARTBEAT_MAX_ATTEMPTS = 300;

/**
 * Desktop-shell heartbeat: tell the Python launcher the UI really rendered
 * and JavaScript is running. It must fire from a React effect (after the
 * component tree mounted) and only once the real API is available, so the
 * launcher's paint watchdog never gets a false "ready" from a crashed or
 * empty page. No-op on the website.
 */
let heartbeatSent = false;

function notifyDesktopShell(): boolean {
  const api = desktopUiApi();
  if (!api || typeof api.ui_ready !== "function") return false;
  if (heartbeatSent) return true;
  try {
    api.ui_ready("app");
    heartbeatSent = true;
    // Paint heartbeat: double rAF means the compositor produced frames.
    requestAnimationFrame(() =>
      requestAnimationFrame(() => {
        try {
          desktopUiApi()?.ui_ready?.("paint");
        } catch {
          /* ignore */
        }
      }),
    );
    return true;
  } catch {
    heartbeatSent = false;
    return false;
  }
}

const DesktopHeartbeat: React.FC = () => {
  useEffect(() => {
    let stopped = false;
    let timer: number | undefined;
    let attempts = 0;

    const attempt = () => {
      if (stopped || heartbeatSent) return;
      if (notifyDesktopShell()) return;
      attempts += 1;
      if (attempts < HEARTBEAT_MAX_ATTEMPTS) {
        timer = window.setTimeout(attempt, HEARTBEAT_POLL_MS);
      }
    };

    const onReady = () => {
      window.clearTimeout(timer);
      attempt();
    };

    attempt();
    window.addEventListener("pywebviewready", onReady);
    return () => {
      stopped = true;
      window.clearTimeout(timer);
      window.removeEventListener("pywebviewready", onReady);
    };
  }, []);

  return null;
};

interface ErrorBoundaryState {
  error: Error | null;
}

/**
 * Last line of defence: a render-time exception used to leave an empty
 * dark frameless window. Show a readable recovery screen instead.
 */
class AppErrorBoundary extends React.Component<
  { children: React.ReactNode },
  ErrorBoundaryState
> {
  state: ErrorBoundaryState = { error: null };

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { error };
  }

  componentDidCatch(error: Error, info: React.ErrorInfo): void {
    console.error("DOWNLY UI crashed", error, info);
  }

  render(): React.ReactNode {
    if (!this.state.error) return this.props.children;
    const message = String(this.state.error.message || this.state.error);
    return (
      <div
        role="alert"
        style={{
          minHeight: "100vh",
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "center",
          gap: 14,
          padding: 24,
          textAlign: "center",
          background: "#0b0d12",
          color: "#e5e7eb",
          fontFamily: "'Segoe UI', system-ui, sans-serif",
        }}
      >
        <div style={{ fontSize: 28, fontWeight: 800, letterSpacing: 2 }}>
          DOWN<span style={{ color: "#8b6cff" }}>LY</span>
        </div>
        <div style={{ fontSize: 16, fontWeight: 600 }}>
          The interface hit an unexpected error.
        </div>
        <div style={{ maxWidth: 620, fontSize: 13, opacity: 0.8, wordBreak: "break-word" }}>
          {message}
        </div>
        <button
          type="button"
          onClick={() => window.location.reload()}
          style={{
            marginTop: 6,
            padding: "8px 18px",
            borderRadius: 10,
            border: "1px solid #8b6cff",
            background: "#161a26",
            color: "#e5e7eb",
            cursor: "pointer",
            fontSize: 13,
          }}
        >
          Reload DOWNLY
        </button>
      </div>
    );
  }
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <AppErrorBoundary>
      <App />
      <DesktopHeartbeat />
    </AppErrorBoundary>
  </React.StrictMode>,
);
