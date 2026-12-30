/* Shadow DOM styles for the in-page DOWNLY floating button and panel.
 * Exposed as a string (not injected into the page's own stylesheets).
 */
globalThis.DownlyOverlayStyles = `
:host {
  all: initial;
}
*, *::before, *::after {
  box-sizing: border-box;
}
[hidden] {
  display: none !important;
}
.dl-layer {
  --dl-bg: #070913;
  --dl-bg-2: #0b1020;
  --dl-card: #101528;
  --dl-card-2: #151c33;
  --dl-accent: #7c5cfc;
  --dl-accent-2: #a78bfa;
  --dl-cyan: #22d3ee;
  --dl-text: #f8fafc;
  --dl-muted: #9aa7c2;
  --dl-faint: #6f7d99;
  --dl-border: #212b47;
  --dl-green: #34d399;
  --dl-red: #fb7185;
  --dl-amber: #fbbf24;
  position: fixed !important;
  inset: 0 !important;
  z-index: 2147483647 !important;
  pointer-events: none !important;
  display: block !important;
  color: var(--dl-text);
  font-family: Inter, ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif;
  font-size: 14px;
  line-height: 1.4;
  text-align: left;
  -webkit-font-smoothing: antialiased;
  color-scheme: dark;
}
.dl-layer button, .dl-layer select, .dl-layer input {
  font-family: inherit;
}
.dl-fab {
  position: absolute;
  top: calc(84px + env(safe-area-inset-top, 0px));
  right: 18px;
  pointer-events: auto;
  display: inline-flex;
  align-items: center;
  gap: 9px;
  height: 44px;
  padding: 5px 15px 5px 6px;
  margin: 0;
  border: 1px solid rgba(167, 139, 250, 0.55);
  border-radius: 999px;
  background: linear-gradient(135deg, #6d4aff 0%, #7c5cfc 52%, #4f46e5 100%);
  color: #ffffff;
  font-size: 13px;
  font-weight: 800;
  letter-spacing: 0.06em;
  cursor: pointer;
  box-shadow: 0 12px 30px rgba(15, 10, 60, 0.48), 0 0 0 1px rgba(255, 255, 255, 0.06) inset;
  transition: transform 140ms ease, box-shadow 140ms ease, filter 140ms ease;
  user-select: none;
  -webkit-tap-highlight-color: transparent;
}
.dl-fab:hover {
  transform: translateY(-1px);
  filter: brightness(1.06);
  box-shadow: 0 16px 34px rgba(15, 10, 60, 0.55), 0 0 0 3px rgba(124, 92, 252, 0.24);
}
.dl-fab:active {
  transform: translateY(0);
}
.dl-fab:focus-visible {
  outline: 2px solid #22d3ee;
  outline-offset: 3px;
}
.dl-fab[aria-expanded="true"] {
  box-shadow: 0 12px 30px rgba(15, 10, 60, 0.48), 0 0 0 3px rgba(34, 211, 238, 0.35);
}
.dl-fab-logo {
  width: 32px;
  height: 32px;
  border-radius: 50%;
  background: #ffffff;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  flex: 0 0 auto;
  box-shadow: 0 2px 8px rgba(7, 9, 19, 0.3);
}
.dl-fab-logo img {
  width: 92%;
  height: 92%;
  object-fit: contain;
  display: block;
  border: 0;
}
.dl-fab-label {
  white-space: nowrap;
  padding-right: 2px;
}
.dl-pos-top-left .dl-fab { left: 18px; right: auto; }
.dl-pos-bottom-right .dl-fab { top: auto; right: 18px; bottom: calc(22px + env(safe-area-inset-bottom, 0px)); }
.dl-pos-bottom-left .dl-fab { top: auto; right: auto; bottom: calc(22px + env(safe-area-inset-bottom, 0px)); left: 18px; }

.dl-panel {
  position: absolute;
  top: calc(138px + env(safe-area-inset-top, 0px));
  right: 18px;
  width: 392px;
  max-width: calc(100vw - 24px);
  max-height: min(660px, calc(100vh - 152px));
  pointer-events: auto;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  background:
    radial-gradient(120% 70% at 100% 0%, rgba(124, 92, 252, 0.2) 0%, rgba(124, 92, 252, 0) 55%),
    linear-gradient(180deg, #0d1226 0%, #090d1c 100%);
  border: 1px solid rgba(94, 112, 160, 0.32);
  border-radius: 18px;
  box-shadow: 0 26px 70px rgba(0, 0, 0, 0.62), 0 0 0 1px rgba(255, 255, 255, 0.04) inset;
  color: var(--dl-text);
  outline: none;
  animation: dl-panel-in 150ms ease-out;
}
@keyframes dl-panel-in {
  from { opacity: 0; transform: translateY(-6px) scale(0.985); }
  to { opacity: 1; transform: translateY(0) scale(1); }
}
.dl-pos-top-left .dl-panel { left: 18px; right: auto; }
.dl-pos-bottom-right .dl-panel {
  top: auto;
  bottom: calc(78px + env(safe-area-inset-bottom, 0px));
  right: 18px;
  animation-name: dl-panel-in-up;
}
.dl-pos-bottom-left .dl-panel {
  top: auto;
  bottom: calc(78px + env(safe-area-inset-bottom, 0px));
  left: 18px;
  right: auto;
  animation-name: dl-panel-in-up;
}
@keyframes dl-panel-in-up {
  from { opacity: 0; transform: translateY(6px) scale(0.985); }
  to { opacity: 1; transform: translateY(0) scale(1); }
}

/* Compact placement inside cross-origin embed iframes. */
.dl-layer--embed .dl-fab {
  top: 48px;
  right: 10px;
  height: 38px;
  padding: 4px;
  gap: 0;
}
.dl-layer--embed .dl-fab-logo { width: 30px; height: 30px; }
.dl-layer--embed .dl-fab-label { display: none; }
.dl-layer--embed.dl-pos-top-left .dl-fab { left: 10px; right: auto; }
.dl-layer--embed.dl-pos-bottom-right .dl-fab { top: auto; bottom: 48px; right: 10px; }
.dl-layer--embed.dl-pos-bottom-left .dl-fab { top: auto; bottom: 48px; left: 10px; right: auto; }
.dl-layer--embed .dl-panel {
  top: 92px;
  right: 10px;
  width: min(356px, calc(100vw - 20px));
  max-height: calc(100vh - 102px);
  border-radius: 14px;
}
.dl-layer--embed.dl-pos-top-left .dl-panel { left: 10px; right: auto; }
.dl-layer--embed.dl-pos-bottom-right .dl-panel { top: auto; bottom: 92px; right: 10px; }
.dl-layer--embed.dl-pos-bottom-left .dl-panel { top: auto; bottom: 92px; left: 10px; right: auto; }

/* Header + tabs */
.dl-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 13px 14px 10px 14px;
  flex: 0 0 auto;
}
.dl-brand {
  display: inline-flex;
  align-items: center;
  gap: 9px;
  min-width: 0;
}
.dl-brand-mark {
  width: 28px;
  height: 28px;
  border-radius: 9px;
  background: #ffffff;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  flex: 0 0 auto;
}
.dl-brand-mark img { width: 92%; height: 92%; object-fit: contain; display: block; border: 0; }
.dl-brand-name {
  font-size: 15px;
  font-weight: 900;
  letter-spacing: 0.08em;
  background: linear-gradient(100deg, #b79cff 0%, #8b6cff 45%, #22d3ee 100%);
  -webkit-background-clip: text;
  background-clip: text;
  color: transparent;
}
.dl-local-pill {
  font-size: 9px;
  font-weight: 800;
  letter-spacing: 0.1em;
  color: #a5f3fc;
  border: 1px solid rgba(34, 211, 238, 0.32);
  background: rgba(34, 211, 238, 0.1);
  padding: 2px 6px;
  border-radius: 999px;
  white-space: nowrap;
}
.dl-icon-btn {
  width: 30px;
  height: 30px;
  border: 1px solid transparent;
  border-radius: 9px;
  background: transparent;
  color: var(--dl-muted);
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 0;
  margin: 0;
  font-size: 18px;
  line-height: 1;
  transition: background 120ms ease, color 120ms ease;
}
.dl-icon-btn:hover { background: rgba(148, 163, 184, 0.12); color: var(--dl-text); }
.dl-icon-btn:focus-visible { outline: 2px solid var(--dl-cyan); outline-offset: 1px; }
.dl-icon-btn:disabled { opacity: 0.45; cursor: default; }
.dl-tabs {
  display: flex;
  gap: 4px;
  padding: 0 12px 9px 12px;
  border-bottom: 1px solid rgba(148, 163, 184, 0.13);
  flex: 0 0 auto;
}
.dl-tab {
  appearance: none;
  border: 0;
  background: transparent;
  color: var(--dl-muted);
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 0.01em;
  padding: 6px 11px;
  border-radius: 8px;
  cursor: pointer;
}
.dl-tab:hover { color: var(--dl-text); background: rgba(148, 163, 184, 0.09); }
.dl-tab:focus-visible { outline: 2px solid var(--dl-cyan); outline-offset: 1px; }
.dl-tab--active { color: #ede9fe; background: rgba(124, 92, 252, 0.2); }
.dl-body {
  padding: 14px;
  overflow-y: auto;
  overscroll-behavior: contain;
  flex: 1 1 auto;
  min-height: 0;
  scrollbar-width: thin;
  scrollbar-color: rgba(124, 92, 252, 0.45) transparent;
}
.dl-body::-webkit-scrollbar { width: 8px; }
.dl-body::-webkit-scrollbar-thumb { background: rgba(124, 92, 252, 0.42); border-radius: 999px; }
.dl-body::-webkit-scrollbar-track { background: transparent; }

/* States */
.dl-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: 8px;
  padding: 22px 10px 18px 10px;
}
.dl-spinner {
  width: 28px;
  height: 28px;
  border-radius: 50%;
  border: 3px solid rgba(124, 92, 252, 0.22);
  border-top-color: #a78bfa;
  border-right-color: #22d3ee;
  animation: dl-spin 0.8s linear infinite;
  margin-bottom: 4px;
}
@keyframes dl-spin { to { transform: rotate(360deg); } }
.dl-state-title { font-size: 14px; font-weight: 750; color: var(--dl-text); }
.dl-state-text { font-size: 12.5px; color: var(--dl-muted); max-width: 290px; overflow-wrap: anywhere; }
.dl-state--compact { padding: 14px 6px; }
.dl-error-box {
  width: 100%;
  text-align: left;
  border: 1px solid rgba(251, 113, 133, 0.28);
  background: rgba(251, 113, 133, 0.08);
  border-radius: 12px;
  padding: 11px 12px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.dl-error-title { font-size: 12.5px; font-weight: 750; color: #fecdd3; }
.dl-error-msg { font-size: 12.5px; color: #ffe4e6; overflow-wrap: anywhere; }
.dl-error-hint { font-size: 11.5px; color: #fda4af; overflow-wrap: anywhere; }
.dl-error-code { font-size: 10.5px; color: rgba(253, 164, 175, 0.7); font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; overflow-wrap: anywhere; }
.dl-link {
  color: #7dd3fc;
  text-decoration: underline;
  text-underline-offset: 2px;
  cursor: pointer;
  font-weight: 600;
}
.dl-link:hover { color: #bae6fd; }
.dl-link:focus-visible { outline: 2px solid var(--dl-cyan); outline-offset: 2px; border-radius: 3px; }

/* Media view */
.dl-view { display: flex; flex-direction: column; gap: 12px; }
.dl-thumb {
  position: relative;
  width: 100%;
  height: 150px;
  border-radius: 12px;
  overflow: hidden;
  background: linear-gradient(135deg, #17203c 0%, #0d1226 60%, #1a1440 100%);
  border: 1px solid rgba(148, 163, 184, 0.14);
  flex: 0 0 auto;
}
.dl-thumb-fallback {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  opacity: 0.55;
}
.dl-thumb-fallback img { width: 62px; height: 62px; object-fit: contain; display: block; border: 0; }
.dl-thumb-img {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
  border: 0;
  background: #0b1020;
}
.dl-badge-platform, .dl-badge-duration {
  position: absolute;
  z-index: 1;
  font-size: 10.5px;
  font-weight: 750;
  letter-spacing: 0.02em;
  padding: 4px 8px;
  border-radius: 999px;
  background: rgba(7, 9, 19, 0.78);
  color: var(--dl-text);
  border: 1px solid rgba(255, 255, 255, 0.12);
  backdrop-filter: blur(6px);
}
.dl-badge-platform { top: 9px; left: 9px; color: #ddd6fe; border-color: rgba(167, 139, 250, 0.35); }
.dl-badge-duration { bottom: 9px; right: 9px; font-variant-numeric: tabular-nums; }
.dl-title {
  margin: 0;
  font-size: 14.5px;
  font-weight: 750;
  line-height: 1.35;
  color: var(--dl-text);
  overflow-wrap: anywhere;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.dl-submeta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 5px 8px;
  font-size: 11.5px;
  color: var(--dl-muted);
  margin-top: -5px;
}
.dl-dot-sep { color: var(--dl-faint); }
.dl-notice {
  border: 1px solid rgba(148, 163, 184, 0.18);
  background: rgba(148, 163, 184, 0.08);
  color: #cbd5e1;
  border-radius: 10px;
  padding: 9px 10px;
  font-size: 11.5px;
  line-height: 1.45;
  overflow-wrap: anywhere;
}
.dl-notice--warn {
  border-color: rgba(251, 191, 36, 0.28);
  background: rgba(251, 191, 36, 0.08);
  color: #fde68a;
}
.dl-field { display: flex; flex-direction: column; gap: 6px; }
.dl-label {
  font-size: 11px;
  font-weight: 750;
  letter-spacing: 0.05em;
  text-transform: uppercase;
  color: var(--dl-muted);
}
.dl-select {
  width: 100%;
  appearance: none;
  -webkit-appearance: none;
  border: 1px solid rgba(124, 92, 252, 0.36);
  background-color: #0d1328;
  background-image: linear-gradient(45deg, transparent 50%, #a78bfa 50%), linear-gradient(135deg, #a78bfa 50%, transparent 50%);
  background-position: calc(100% - 17px) 50%, calc(100% - 12px) 50%;
  background-size: 5px 5px, 5px 5px;
  background-repeat: no-repeat;
  color: var(--dl-text);
  border-radius: 10px;
  padding: 10px 34px 10px 11px;
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1.3;
  cursor: pointer;
  outline: none;
}
.dl-select:focus-visible { border-color: var(--dl-cyan); box-shadow: 0 0 0 2px rgba(34, 211, 238, 0.25); }
.dl-select:disabled { opacity: 0.55; cursor: default; }
.dl-select option { background: #0d1328; color: var(--dl-text); }
.dl-format-note {
  margin: 0;
  font-size: 11.5px;
  color: var(--dl-muted);
  min-height: 0;
  overflow-wrap: anywhere;
}
.dl-format-note:empty { display: none; }
.dl-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}
.dl-btn {
  appearance: none;
  border: 1px solid transparent;
  border-radius: 10px;
  height: 38px;
  padding: 0 14px;
  font-size: 12.5px;
  font-weight: 750;
  letter-spacing: 0.01em;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  white-space: nowrap;
  transition: transform 120ms ease, filter 120ms ease, background 120ms ease;
  user-select: none;
}
.dl-btn:focus-visible { outline: 2px solid var(--dl-cyan); outline-offset: 2px; }
.dl-btn:hover:not(:disabled) { filter: brightness(1.08); }
.dl-btn:active:not(:disabled) { transform: translateY(1px); }
.dl-btn:disabled { opacity: 0.5; cursor: default; }
.dl-btn--primary {
  flex: 1 1 auto;
  background: linear-gradient(135deg, #6d4aff 0%, #7c5cfc 55%, #4f46e5 100%);
  color: #ffffff;
  box-shadow: 0 8px 20px rgba(80, 60, 220, 0.32);
}
.dl-btn--secondary {
  background: rgba(124, 92, 252, 0.16);
  border-color: rgba(124, 92, 252, 0.35);
  color: #ede9fe;
}
.dl-btn--ghost {
  background: rgba(148, 163, 184, 0.08);
  border-color: rgba(148, 163, 184, 0.2);
  color: #dbe4f5;
}
.dl-btn--danger {
  background: rgba(251, 113, 133, 0.1);
  border-color: rgba(251, 113, 133, 0.3);
  color: #fecdd3;
}
.dl-btn--wide { width: 100%; flex: 1 1 100%; }
.dl-btn-text {
  appearance: none;
  border: 0;
  background: transparent;
  color: #a5b4fc;
  font-size: 11.5px;
  font-weight: 650;
  padding: 5px 2px;
  cursor: pointer;
  border-radius: 6px;
}
.dl-btn-text:hover:not(:disabled) { color: #c7d2fe; text-decoration: underline; text-underline-offset: 2px; }
.dl-btn-text:focus-visible { outline: 2px solid var(--dl-cyan); outline-offset: 2px; }
.dl-btn-text:disabled { opacity: 0.5; cursor: default; }
.dl-link-row { display: flex; flex-wrap: wrap; gap: 4px 14px; align-items: center; justify-content: center; }

/* Job view */
.dl-job { display: flex; flex-direction: column; gap: 12px; }
.dl-job-title {
  margin: 0;
  font-size: 14.5px;
  font-weight: 750;
  line-height: 1.35;
  color: var(--dl-text);
  overflow-wrap: anywhere;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.dl-job-meta { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-top: -6px; }
.dl-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  max-width: 100%;
  font-size: 10.5px;
  font-weight: 700;
  padding: 3px 8px;
  border-radius: 999px;
  background: rgba(124, 92, 252, 0.15);
  border: 1px solid rgba(124, 92, 252, 0.28);
  color: #ddd6fe;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.dl-chip--plain { background: rgba(148, 163, 184, 0.1); border-color: rgba(148, 163, 184, 0.18); color: #cbd5e1; }
.dl-progress-card {
  border: 1px solid rgba(148, 163, 184, 0.16);
  background: rgba(9, 13, 28, 0.62);
  border-radius: 13px;
  padding: 12px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.dl-row { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.dl-status-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  font-weight: 800;
  letter-spacing: 0.01em;
  color: #ddd6fe;
}
.dl-status-dot { width: 8px; height: 8px; border-radius: 50%; background: #a78bfa; flex: 0 0 auto; }
.dl-status-pill[data-status="running"] .dl-status-dot { background: #22d3ee; box-shadow: 0 0 0 4px rgba(34, 211, 238, 0.14); animation: dl-pulse 1.4s ease-in-out infinite; }
.dl-status-pill[data-status="queued"] .dl-status-dot { background: #fbbf24; }
.dl-status-pill[data-status="paused"] .dl-status-dot { background: #fbbf24; }
.dl-status-pill[data-status="completed"] .dl-status-dot { background: #34d399; }
.dl-status-pill[data-status="failed"] .dl-status-dot { background: #fb7185; }
.dl-status-pill[data-status="cancelled"] .dl-status-dot { background: #94a3b8; }
@keyframes dl-pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.45; } }
.dl-percent { font-size: 13px; font-weight: 800; color: var(--dl-text); font-variant-numeric: tabular-nums; }
.dl-progress {
  width: 100%;
  height: 8px;
  border-radius: 999px;
  background: rgba(148, 163, 184, 0.15);
  overflow: hidden;
}
.dl-progress-fill {
  height: 100%;
  border-radius: inherit;
  background: linear-gradient(90deg, #6d4aff 0%, #8b6cff 55%, #22d3ee 100%);
  transition: width 260ms ease;
  min-width: 2px;
}
.dl-progress-fill--paused { background: linear-gradient(90deg, #d97706, #fbbf24); }
.dl-progress-fill--failed { background: linear-gradient(90deg, #e11d48, #fb7185); }
.dl-progress-fill--cancelled { background: #64748b; }
.dl-progress-fill--completed { background: linear-gradient(90deg, #059669, #34d399); }
.dl-detail {
  font-size: 11.5px;
  color: var(--dl-muted);
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
}
.dl-detail:empty { display: none; }
.dl-status-text {
  font-size: 11.5px;
  color: #cbd5e1;
  overflow-wrap: anywhere;
}
.dl-status-text:empty { display: none; }
.dl-banner {
  border-radius: 11px;
  padding: 10px 11px;
  font-size: 12px;
  display: flex;
  flex-direction: column;
  gap: 6px;
  overflow-wrap: anywhere;
}
.dl-banner--error {
  border: 1px solid rgba(251, 113, 133, 0.3);
  background: rgba(251, 113, 133, 0.08);
  color: #ffe4e6;
}
.dl-banner--warn {
  border: 1px solid rgba(251, 191, 36, 0.3);
  background: rgba(251, 191, 36, 0.08);
  color: #fde68a;
}
.dl-banner-title { font-size: 12px; font-weight: 800; }
.dl-banner-text { font-size: 11.5px; opacity: 0.92; }
.dl-banner-actions { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 2px; }
.dl-banner-actions .dl-btn { height: 30px; padding: 0 10px; font-size: 11.5px; }
.dl-saved {
  display: flex;
  align-items: flex-start;
  gap: 9px;
  border: 1px solid rgba(52, 211, 153, 0.26);
  background: rgba(52, 211, 153, 0.08);
  border-radius: 12px;
  padding: 10px 11px;
}
.dl-saved-icon {
  width: 22px;
  height: 22px;
  border-radius: 50%;
  background: rgba(52, 211, 153, 0.2);
  color: #6ee7b7;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: 0 0 auto;
  font-size: 13px;
  font-weight: 900;
}
.dl-saved-main { min-width: 0; display: flex; flex-direction: column; gap: 2px; }
.dl-saved-label { font-size: 12px; font-weight: 750; color: #a7f3d0; }
.dl-saved-file { font-size: 11.5px; color: #d1fae5; overflow-wrap: anywhere; }

/* Recent list */
.dl-recent { display: flex; flex-direction: column; gap: 10px; }
.dl-recent-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.dl-recent-title { font-size: 12.5px; font-weight: 750; color: var(--dl-text); }
.dl-history { display: flex; flex-direction: column; gap: 8px; }
.dl-history-item {
  display: flex;
  align-items: flex-start;
  gap: 9px;
  border: 1px solid rgba(148, 163, 184, 0.15);
  background: rgba(15, 21, 44, 0.72);
  border-radius: 12px;
  padding: 9px 10px;
}
.dl-history-icon {
  width: 24px;
  height: 24px;
  border-radius: 8px;
  flex: 0 0 auto;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
  font-weight: 900;
  background: rgba(124, 92, 252, 0.16);
  color: #c4b5fd;
}
.dl-history-icon[data-status="completed"] { background: rgba(52, 211, 153, 0.15); color: #6ee7b7; }
.dl-history-icon[data-status="failed"] { background: rgba(251, 113, 133, 0.14); color: #fda4af; }
.dl-history-icon[data-status="running"] { background: rgba(34, 211, 238, 0.14); color: #67e8f9; }
.dl-history-icon[data-status="paused"], .dl-history-icon[data-status="queued"] { background: rgba(251, 191, 36, 0.13); color: #fcd34d; }
.dl-history-main { flex: 1 1 auto; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
.dl-history-title {
  font-size: 12.5px;
  font-weight: 700;
  color: var(--dl-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.dl-history-meta { font-size: 10.5px; color: var(--dl-faint); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.dl-history-status { font-size: 11px; color: var(--dl-muted); overflow-wrap: anywhere; }
.dl-history-status--error { color: #fda4af; }
.dl-history-actions { display: flex; flex-wrap: wrap; gap: 5px; margin-top: 4px; }
.dl-mini-btn {
  appearance: none;
  border: 1px solid rgba(124, 92, 252, 0.3);
  background: rgba(124, 92, 252, 0.13);
  color: #ddd6fe;
  border-radius: 7px;
  padding: 3px 8px;
  font-size: 10.5px;
  font-weight: 700;
  cursor: pointer;
}
.dl-mini-btn:hover:not(:disabled) { background: rgba(124, 92, 252, 0.24); }
.dl-mini-btn:focus-visible { outline: 2px solid var(--dl-cyan); outline-offset: 1px; }
.dl-mini-btn:disabled { opacity: 0.5; cursor: default; }
.dl-recent-foot { padding-top: 2px; }

@media (max-width: 480px) {
  .dl-panel { width: calc(100vw - 20px); right: 10px; }
  .dl-pos-top-left .dl-panel { left: 10px; right: auto; }
  .dl-pos-top-right .dl-panel { right: 10px; }
  .dl-pos-bottom-right .dl-panel { right: 10px; }
  .dl-pos-bottom-left .dl-panel { left: 10px; right: auto; }
  .dl-pos-top-right .dl-fab { right: 12px; }
  .dl-pos-top-left .dl-fab { left: 12px; }
}
@media (prefers-reduced-motion: reduce) {
  .dl-panel, .dl-fab, .dl-progress-fill, .dl-spinner, .dl-status-pill[data-status="running"] .dl-status-dot {
    animation: none !important;
    transition: none !important;
  }
}
`;
