/* DOWNLY settings page. */
(function () {
  "use strict";

  const Protocol = globalThis.DownlyProtocol;
  if (!Protocol) return;

  const $ = (id) => document.getElementById(id);
  const POSITION_LABELS = {
    "top-right": "Top right (default)",
    "top-left": "Top left",
    "bottom-right": "Bottom right",
    "bottom-left": "Bottom left",
  };

  const state = {
    settings: { ...Protocol.DEFAULT_SETTINGS },
    settingsLoaded: false,
    status: null,
    statusLoaded: false,
    statusLoading: false,
    starting: false,
  };
  let statusSeq = 0;
  let savedTimer = null;
  let folderBusy = false;

  function el(tag, options, ...children) {
    const node = document.createElement(tag);
    if (options) {
      for (const [key, value] of Object.entries(options)) {
        if (value === undefined || value === null || value === false) continue;
        if (key === "class") node.className = value;
        else if (key === "text") node.textContent = value;
        else if (key === "attrs") {
          for (const [attr, attrValue] of Object.entries(value)) {
            if (attrValue === undefined || attrValue === null || attrValue === false) continue;
            node.setAttribute(attr, attrValue === true ? "" : String(attrValue));
          }
        } else if (key === "on") {
          for (const [eventName, handler] of Object.entries(value)) {
            if (typeof handler === "function") node.addEventListener(eventName, handler);
          }
        } else {
          node.setAttribute(key, String(value));
        }
      }
    }
    for (const child of children) {
      if (child === null || child === undefined || child === false) continue;
      if (child.nodeType) node.append(child);
      else node.append(document.createTextNode(String(child)));
    }
    return node;
  }

  function sendBackground(message) {
    return new Promise((resolve) => {
      try {
        chrome.runtime.sendMessage(message, (response) => {
          let lastError = "";
          try {
            lastError = chrome.runtime.lastError ? chrome.runtime.lastError.message || "" : "";
          } catch (_error) {
            lastError = "";
          }
          if (lastError) {
            resolve({ ok: false, error: { code: "native_error", message: lastError } });
            return;
          }
          if (response && typeof response === "object") resolve(response);
          else resolve({ ok: false, error: { code: "native_error", message: "DOWNLY did not respond." } });
        });
      } catch (error) {
        resolve({
          ok: false,
          error: { code: "extension_context_invalid", message: String((error && error.message) || error) },
        });
      }
    });
  }

  // ----------------------------------------------------------------- settings
  function showSavedNote(text) {
    const note = $("savedNote");
    note.textContent = text;
    if (savedTimer) clearTimeout(savedTimer);
    savedTimer = setTimeout(() => {
      if (note.textContent === text) note.textContent = "";
    }, 2000);
  }

  function populatePositions() {
    const select = $("positionSelect");
    select.replaceChildren();
    for (const value of Protocol.BUTTON_POSITIONS) {
      select.append(el("option", { attrs: { value }, text: POSITION_LABELS[value] || value }));
    }
  }

  function applySettingsToForm() {
    $("floatingToggle").checked = Boolean(state.settings.floatingButtonEnabled);
    $("autoStartToggle").checked = Boolean(state.settings.autoStartDesktop);
    $("positionSelect").value = state.settings.buttonPosition;
    updatePreview();
  }

  function updatePreview() {
    const page = $("previewPage");
    const fab = $("previewFab");
    const hint = $("previewHint");
    if (!page || !fab) return;
    const pos = state.settings.buttonPosition;
    page.className = `preview-page pos-${pos}`;
    fab.hidden = !state.settings.floatingButtonEnabled;
    if (!state.settings.floatingButtonEnabled) {
      hint.textContent = "The floating button is off. You can still use the toolbar icon.";
    } else {
      hint.textContent = `The DOWNLY button appears at the ${(POSITION_LABELS[pos] || pos).replace(" (default)", "").toLowerCase()} of supported pages.`;
    }
  }

  function saveSettings() {
    if (!state.settingsLoaded) return;
    state.settings = Protocol.normalizeSettings({
      floatingButtonEnabled: $("floatingToggle").checked,
      autoStartDesktop: $("autoStartToggle").checked,
      buttonPosition: $("positionSelect").value,
    });
    applySettingsToForm();
    try {
      chrome.storage.local.set({ settings: state.settings }, () => {
        try {
          void chrome.runtime.lastError;
        } catch (_error) {
          /* ignore */
        }
        showSavedNote("Saved");
      });
    } catch (_error) {
      showSavedNote("Could not save");
    }
  }

  function loadSettings() {
    return new Promise((resolve) => {
      try {
        chrome.storage.local.get({ settings: Protocol.DEFAULT_SETTINGS }, (items) => {
          try {
            void chrome.runtime.lastError;
          } catch (_error) {
            /* ignore */
          }
          state.settings = Protocol.normalizeSettings(items && items.settings);
          state.settingsLoaded = true;
          applySettingsToForm();
          resolve();
        });
      } catch (_error) {
        state.settings = { ...Protocol.DEFAULT_SETTINGS };
        state.settingsLoaded = true;
        applySettingsToForm();
        resolve();
      }
    });
  }

  // ------------------------------------------------------------------- engine
  function needsInstallLink(code) {
    return [
      "native_host_missing",
      "native_host_forbidden",
      "native_error",
      "desktop_not_installed",
      "desktop_start_failed",
      "host_error",
    ].includes(code);
  }

  function renderEngine() {
    const pill = $("enginePill");
    const titleEl = $("engineTitle");
    const detailEl = $("engineDetail");
    const actions = $("engineActions");
    actions.replaceChildren();

    if (!state.statusLoaded) {
      pill.textContent = "Checking\u2026";
      pill.setAttribute("data-state", "checking");
      titleEl.textContent = "Checking DOWNLY Desktop\u2026";
      detailEl.textContent = "Looking for the local DOWNLY helper on this PC.";
      return;
    }

    const st = state.status || {
      available: false,
      error: { code: "native_error", message: "DOWNLY Desktop is not available." },
    };

    if (state.starting) {
      pill.textContent = "Starting\u2026";
      pill.setAttribute("data-state", "warn");
      titleEl.textContent = "Starting DOWNLY Desktop\u2026";
      detailEl.textContent = "This can take a few seconds on first launch. DOWNLY will open in its own window.";
      return;
    }

    if (st.available) {
      pill.textContent = "Ready";
      pill.setAttribute("data-state", "ok");
      const version = st.desktop && st.desktop.version ? `v${st.desktop.version}` : "";
      titleEl.textContent = version ? `DOWNLY Desktop ${version} is ready` : "DOWNLY Desktop is ready";
      const parts = ["Media is inspected and downloaded by the local engine on this PC."];
      const engine = st.desktop && st.desktop.engine;
      if (engine) {
        const tools = [];
        tools.push(engine.yt_dlp ? "yt-dlp ready" : "yt-dlp missing");
        tools.push(engine.ffmpeg ? "FFmpeg ready" : "FFmpeg missing");
        if (engine.ffprobe === false) tools.push("FFprobe missing");
        if (engine.js_runtime) tools.push(`JS runtime: ${engine.js_runtime}`);
        parts.push(tools.join(" \u00b7 "));
      }
      const downloads = st.downloads;
      if (downloads && Number.isFinite(downloads.active) && downloads.active > 0) {
        parts.push(`${downloads.active} active download${downloads.active === 1 ? "" : "s"}.`);
      }
      detailEl.textContent = parts.join(" ");
      actions.append(
        el(
          "button",
          {
            class: "btn btn-ghost btn-compact",
            attrs: { type: "button", disabled: state.statusLoading },
            on: { click: () => void loadStatus(true) },
          },
          state.statusLoading ? "Checking\u2026" : "Reconnect"
        )
      );
      return;
    }

    const err = st.error || { code: "native_error", message: "DOWNLY Desktop is not available." };
    const desc = Protocol.describeError(err, "DOWNLY Desktop is not available.");
    const installed = Boolean(st.desktop && st.desktop.installed);
    let pillText = "Not connected";
    let tone = "error";
    if (err.code === "desktop_not_running") {
      pillText = "Not running";
      tone = "warn";
    } else if (err.code === "desktop_not_installed") {
      pillText = "Not installed";
    } else if (err.code === "native_host_missing") {
      pillText = "Helper missing";
    } else if (err.code === "native_host_forbidden") {
      pillText = "Not allowed";
    } else if (err.code === "engine_unavailable") {
      pillText = "Engine missing";
    }
    pill.textContent = pillText;
    pill.setAttribute("data-state", tone);
    titleEl.textContent = desc.message;
    detailEl.textContent = desc.hint || "";
    if (err.code === "desktop_not_running" || (installed && !(st.desktop && st.desktop.running))) {
      actions.append(
        el(
          "button",
          {
            class: "btn btn-primary btn-compact",
            attrs: { type: "button" },
            on: { click: () => void startDesktop() },
          },
          "Start DOWNLY"
        )
      );
    }
    if (needsInstallLink(err.code)) {
      actions.append(
        el(
          "a",
          {
            class: "btn btn-ghost btn-compact",
            attrs: { href: Protocol.RELEASES_URL, target: "_blank", rel: "noopener noreferrer" },
          },
          err.code === "desktop_not_installed" ? "Get DOWNLY for Windows" : "Reinstall helper"
        )
      );
    }
    actions.append(
      el(
        "button",
        {
          class: "btn btn-ghost btn-compact",
          attrs: { type: "button", disabled: state.statusLoading },
          on: { click: () => void loadStatus(true) },
        },
        state.statusLoading ? "Checking\u2026" : "Reconnect"
      )
    );
  }

  async function loadStatus(force) {
    const seq = ++statusSeq;
    state.statusLoading = true;
    renderEngine();
    const response = await sendBackground({ type: "downly:status", force: Boolean(force) });
    if (seq !== statusSeq) return;
    state.statusLoading = false;
    if (response && response.ok && response.status && typeof response.status === "object") {
      state.status = response.status;
    } else {
      state.status = {
        available: false,
        error:
          (response && response.error) || { code: "native_error", message: "DOWNLY Desktop is not available." },
        desktop: null,
        host: null,
      };
    }
    state.statusLoaded = true;
    renderEngine();
  }

  async function startDesktop() {
    if (state.starting) return;
    state.starting = true;
    renderEngine();
    const response = await sendBackground({ type: "downly:start-desktop" });
    state.starting = false;
    if (response && response.ok && response.status && typeof response.status === "object") {
      state.status = response.status;
    } else {
      state.status = {
        available: false,
        error:
          (response && response.error) || { code: "desktop_start_failed", message: "DOWNLY Desktop could not be started." },
        desktop: state.status ? state.status.desktop : null,
        host: state.status ? state.status.host : null,
      };
    }
    state.statusLoaded = true;
    renderEngine();
  }

  async function openDownloadsFolder() {
    if (folderBusy) return;
    folderBusy = true;
    const btn = $("openDownloadsBtn");
    btn.disabled = true;
    const response = await sendBackground({ type: "downly:rpc", op: "open_downloads_folder", params: {} });
    folderBusy = false;
    btn.disabled = false;
    if (!response || !response.ok) {
      const desc = Protocol.describeError(
        (response && response.error) || { code: "native_error", message: "The downloads folder could not be opened." },
        "The downloads folder could not be opened."
      );
      setFineprint(`${desc.message}${desc.hint ? ` ${desc.hint}` : ""}`);
    }
  }

  function baseFineprint() {
    const version = chrome.runtime.getManifest().version;
    return `DOWNLY extension v${version} \u00b7 Native host: ${Protocol.HOST_NAME} \u00b7 Local-first: no analytics, no remote server, no browsing data collection.`;
  }

  function setFineprint(text) {
    $("fineprint").textContent = text;
  }

  async function init() {
    $("versionLabel").textContent = `Extension v${chrome.runtime.getManifest().version}`;
    $("helpLink").href = Protocol.HELP_URL;
    $("releasesLink").href = Protocol.RELEASES_URL;
    setFineprint(baseFineprint());
    populatePositions();
    renderEngine();
    $("floatingToggle").addEventListener("change", saveSettings);
    $("positionSelect").addEventListener("change", saveSettings);
    $("autoStartToggle").addEventListener("change", saveSettings);
    $("openDownloadsBtn").addEventListener("click", () => {
      setFineprint(baseFineprint());
      void openDownloadsFolder();
    });
    try {
      chrome.storage.onChanged.addListener((changes, areaName) => {
        if (areaName !== "local" || !changes.settings || !state.settingsLoaded) return;
        state.settings = Protocol.normalizeSettings(changes.settings.newValue);
        applySettingsToForm();
      });
    } catch (_error) {
      /* ignore */
    }
    await loadSettings();
    await loadStatus(false);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => void init());
  } else {
    void init();
  }
})();
