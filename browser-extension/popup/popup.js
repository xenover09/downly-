/* DOWNLY toolbar popup. */
(function () {
  "use strict";

  const Protocol = globalThis.DownlyProtocol;
  const Platforms = globalThis.DownlyPlatforms;
  if (!Protocol || !Platforms) return;

  const $ = (id) => document.getElementById(id);

  const state = {
    tab: null,
    page: null,
    status: null,
    statusLoaded: false,
    statusLoading: false,
    starting: false,
    opening: false,
    pageError: null,
    pageNeedsReload: false,
    recent: [],
    recentLoading: false,
    recentLoaded: false,
    recentError: null,
    recentActionError: null,
    recentActionErrorId: null,
    recentActionErrorOp: null,
    recentBusy: "",
    folderBusy: false,
  };
  let statusSeq = 0;
  let recentSeq = 0;
  const activeRefreshInFlight = new Set();

  // ------------------------------------------------------------------ helpers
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
        } else if (key === "props") {
          Object.assign(node, value);
        } else {
          node.setAttribute(key, String(value));
        }
      }
    }
    for (const child of children) {
      if (child === null || child === undefined || child === false) continue;
      if (Array.isArray(child)) {
        for (const inner of child) {
          if (inner && inner.nodeType) node.append(inner);
        }
      } else if (child.nodeType) {
        node.append(child);
      } else {
        node.append(document.createTextNode(String(child)));
      }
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

  function sendToTab(tabId, message) {
    return new Promise((resolve) => {
      try {
        chrome.tabs.sendMessage(tabId, message, (response) => {
          let lastError = "";
          try {
            lastError = chrome.runtime.lastError ? chrome.runtime.lastError.message || "" : "";
          } catch (_error) {
            lastError = "";
          }
          if (lastError) {
            resolve({
              ok: false,
              error: {
                code: "no_receiver",
                message: "DOWNLY cannot reach this page yet.",
                detail: "Reload the page once, then open DOWNLY again.",
              },
            });
            return;
          }
          if (response && typeof response === "object") resolve(response);
          else {
            resolve({
              ok: false,
              error: {
                code: "no_receiver",
                message: "DOWNLY cannot reach this page yet.",
                detail: "Reload the page once, then open DOWNLY again.",
              },
            });
          }
        });
      } catch (error) {
        resolve({
          ok: false,
          error: {
            code: "no_receiver",
            message: "DOWNLY cannot reach this page yet.",
            detail: String((error && error.message) || "Reload the page once, then try again."),
          },
        });
      }
    });
  }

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

  // ------------------------------------------------------------------- engine
  function pillInfo(st) {
    if (state.starting) return { text: "Starting\u2026", tone: "warn" };
    if (!st || st.available) return { text: "Ready", tone: "ok" };
    const code = st.error && st.error.code;
    if (code === "desktop_not_running") return { text: "Not running", tone: "warn" };
    if (code === "desktop_not_installed") return { text: "Not installed", tone: "error" };
    if (code === "native_host_missing") return { text: "Helper missing", tone: "error" };
    if (code === "native_host_forbidden") return { text: "Not allowed", tone: "error" };
    if (code === "engine_unavailable") return { text: "Engine missing", tone: "error" };
    return { text: "Not connected", tone: "error" };
  }

  function renderEngine() {
    const pill = $("enginePill");
    const titleEl = $("engineTitle");
    const detailEl = $("engineDetail");
    const actionsEl = $("engineActions");
    actionsEl.replaceChildren();

    if (!state.statusLoaded) {
      pill.textContent = "Checking\u2026";
      pill.setAttribute("data-state", "checking");
      titleEl.textContent = "Checking DOWNLY Desktop\u2026";
      detailEl.textContent = "Looking for the local DOWNLY helper on this PC.";
      return;
    }

    const st = state.status || { available: false, error: { code: "native_error", message: "DOWNLY is not available." } };
    if (state.starting) {
      pill.textContent = "Starting\u2026";
      pill.setAttribute("data-state", "warn");
      titleEl.textContent = "Starting DOWNLY Desktop\u2026";
      detailEl.textContent = "This can take a few seconds on first launch. Your browser stays responsive.";
      const disabled = el("button", { class: "btn btn-primary btn-compact", attrs: { type: "button", disabled: true } }, "Starting\u2026");
      actionsEl.append(disabled);
      return;
    }

    if (st.available) {
      const info = pillInfo(st);
      pill.textContent = info.text;
      pill.setAttribute("data-state", info.tone);
      const version = st.desktop && st.desktop.version ? `v${st.desktop.version}` : "";
      titleEl.textContent = version ? `DOWNLY Desktop ${version} is ready` : "DOWNLY Desktop is ready";
      let detail = "Media is inspected and downloaded by the local engine on this PC.";
      const engine = st.desktop && st.desktop.engine;
      if (engine) {
        const tools = [];
        tools.push(engine.yt_dlp ? "yt-dlp ready" : "yt-dlp missing");
        tools.push(engine.ffmpeg ? "FFmpeg ready" : "FFmpeg missing");
        detail = `${tools.join(" \u00b7 ")}. Nothing is sent to a cloud service.`;
      }
      detailEl.textContent = detail;
      const reconnect = el(
        "button",
        {
          class: "btn btn-ghost btn-compact",
          attrs: { type: "button", disabled: state.statusLoading },
          on: { click: () => void loadStatus(true) },
        },
        state.statusLoading ? "Checking\u2026" : "Reconnect"
      );
      actionsEl.append(reconnect);
      return;
    }

    const info = pillInfo(st);
    pill.textContent = info.text;
    pill.setAttribute("data-state", info.tone);
    const err = st.error || { code: "native_error", message: "DOWNLY Desktop is not available." };
    const desc = Protocol.describeError(err, "DOWNLY Desktop is not available.");
    titleEl.textContent = desc.message;
    detailEl.textContent = desc.hint || "";
    const installed = Boolean(st.desktop && st.desktop.installed);
    const canStart = err.code === "desktop_not_running" || (installed && !(st.desktop && st.desktop.running));
    if (canStart) {
      actionsEl.append(
        el(
          "button",
          {
            class: "btn btn-primary btn-compact",
            attrs: { type: "button", disabled: state.starting },
            on: { click: () => void startDesktop() },
          },
          "Start DOWNLY"
        )
      );
    }
    if (needsInstallLink(err.code)) {
      actionsEl.append(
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
    actionsEl.append(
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
    renderPage();
    if (state.status.available) void refreshActiveRecent();
  }

  async function startDesktop() {
    if (state.starting) return;
    state.starting = true;
    renderEngine();
    renderPage();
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
    renderPage();
    if (state.status.available) {
      void loadRecent();
      void refreshActiveRecent();
    }
  }

  // --------------------------------------------------------------------- page
  function renderPage() {
    const eyebrow = $("pageEyebrow");
    const titleEl = $("pageTitle");
    const detailEl = $("pageDetail");
    const errorEl = $("pageError");
    const actions = $("pageActions");
    actions.replaceChildren();
    errorEl.replaceChildren();
    errorEl.hidden = true;

    if (!state.tab || !state.tab.url) {
      eyebrow.textContent = "Current page";
      titleEl.textContent = "Page not available";
      detailEl.textContent = "Switch to a supported media page and open DOWNLY again.";
      return;
    }
    const page = state.page;
    if (!page || !page.supported) {
      eyebrow.textContent = "Current page";
      titleEl.textContent = "This page isn't supported";
      detailEl.textContent =
        (page && page.message) ||
        "Open a YouTube, Instagram, Facebook, TikTok or Pinterest media page to use DOWNLY.";
      return;
    }

    const platformName = Platforms.platformDisplayName(page.platform);
    eyebrow.textContent = `${platformName} \u00b7 ${page.label}`;
    const tabTitle = typeof state.tab.title === "string" ? state.tab.title.trim() : "";
    titleEl.textContent = tabTitle && tabTitle.length <= 120 ? tabTitle : page.label;
    const st = state.status;
    const available = Boolean(state.statusLoaded && st && st.available);

    if (!state.statusLoaded) {
      detailEl.textContent = "Checking whether DOWNLY Desktop is ready\u2026";
    } else if (available) {
      detailEl.textContent = "Real formats and file sizes are read live from your local DOWNLY engine.";
    } else {
      detailEl.textContent = "Start or reconnect DOWNLY Desktop above, then open the download panel.";
    }

    if (state.pageError) {
      const desc = Protocol.describeError(state.pageError, "The DOWNLY panel could not be opened.");
      errorEl.hidden = false;
      errorEl.append(el("div", { text: desc.message }));
      if (desc.hint) errorEl.append(el("div", { class: "alert-hint", text: desc.hint }));
    }

    const openBtn = el(
      "button",
      {
        class: "btn btn-primary btn-wide",
        attrs: { type: "button", disabled: !available || state.opening || state.starting },
        on: { click: () => void openPanel() },
      },
      state.opening ? "Opening panel\u2026" : "Open download panel"
    );
    actions.append(openBtn);
    if (state.pageNeedsReload && state.tab.id != null) {
      actions.append(
        el(
          "button",
          {
            class: "btn btn-ghost btn-compact",
            attrs: { type: "button" },
            on: {
              click: () => {
                try {
                  chrome.tabs.reload(state.tab.id, {}, () => window.close());
                } catch (_error) {
                  window.close();
                }
              },
            },
          },
          "Reload page"
        )
      );
    }
  }

  async function openPanel() {
    if (state.opening || !state.tab || state.tab.id == null || !state.page || !state.page.supported) return;
    state.opening = true;
    state.pageError = null;
    state.pageNeedsReload = false;
    renderPage();
    const response = await sendToTab(state.tab.id, { type: "downly:open-panel" });
    state.opening = false;
    if (response && response.ok) {
      window.close();
      return;
    }
    const error =
      response && response.error ? response.error : { code: "no_receiver", message: "DOWNLY could not reach this page." };
    state.pageError = error;
    if (error.code === "no_receiver") state.pageNeedsReload = true;
    renderPage();
    if (error.code === "engine_unavailable") void loadStatus(true);
  }

  // ------------------------------------------------------------------- recent
  function historyIcon(status) {
    switch (status) {
      case "completed":
        return "\u2713";
      case "failed":
        return "!";
      case "cancelled":
        return "\u00d7";
      case "paused":
        return "\u2161";
      case "running":
        return "\u2193";
      default:
        return "\u2026";
    }
  }

  function recentStatusLine(item) {
    if (item.status === "completed") {
      if (item.saved) return `Saved: ${item.saved.filename || "file"}`;
      if (item.save_error) {
        return Protocol.describeError(item.save_error, "The file could not be saved to the DOWNLY folder.").message;
      }
      return "Completed, saving to the DOWNLY folder\u2026";
    }
    if (item.status === "failed") {
      return Protocol.describeError(item.error || { code: "download_failed", message: "Download failed." }, "Download failed.")
        .message;
    }
    if (item.status === "cancelled") return "Cancelled";
    return `${Protocol.statusLabel(item)} \u00b7 ${Math.round(Protocol.clampProgress(item.progress))}%`;
  }

  function renderRecent() {
    const list = $("recentList");
    const refreshBtn = $("recentRefreshBtn");
    const folderBtn = $("openFolderBtn");
    list.replaceChildren();
    refreshBtn.disabled = state.recentLoading;
    refreshBtn.textContent = state.recentLoading ? "Refreshing\u2026" : "Refresh";
    folderBtn.disabled = state.folderBusy;

    if (state.recentError) {
      const desc = Protocol.describeError(state.recentError, "Could not load recent downloads.");
      const box = el("div", { class: "recent-error", attrs: { role: "alert" } });
      const textWrap = el(
        "div",
        null,
        el("div", { text: desc.message }),
        desc.hint ? el("div", { class: "alert-hint", text: desc.hint }) : null
      );
      const retry = el(
        "button",
        {
          class: "mini-btn",
          attrs: { type: "button", disabled: state.recentLoading },
          on: { click: () => void loadRecent() },
        },
        "Retry"
      );
      box.append(textWrap, retry);
      list.append(box);
    }

    if (state.recentLoading && !state.recent.length) {
      list.append(el("div", { class: "recent-empty", text: "Loading recent downloads\u2026" }));
      return;
    }
    if (!state.recent.length) {
      if (!state.recentError) {
        list.append(
          el("div", {
            class: "recent-empty",
            text: "No downloads yet. Open the panel on a supported page to start one.",
          })
        );
      }
      return;
    }

    for (const item of state.recent) {
      const row = el("div", { class: "recent-item" });
      row.append(
        el("span", {
          class: "recent-icon",
          attrs: { "data-status": item.status, "aria-hidden": "true" },
          text: historyIcon(item.status),
        })
      );
      const main = el("div", { class: "recent-main" });
      main.append(el("div", { class: "recent-title", text: item.title || "Downloaded media" }));
      const metaParts = [Platforms.platformDisplayName(item.platform)];
      if (item.format) metaParts.push(String(item.format).toUpperCase());
      if (item.format_label) metaParts.push(item.format_label);
      const when = Protocol.formatWhen(item.updated_at || item.created_at);
      if (when) metaParts.push(when);
      main.append(el("div", { class: "recent-meta", text: metaParts.join(" \u00b7 ") }));

      const statusLine = recentStatusLine(item);
      main.append(
        el("div", {
          class: "recent-status",
          attrs: { "data-error": item.status === "failed" || item.save_error ? "true" : "false" },
          text: statusLine,
        })
      );

      if (state.recentActionError && state.recentActionErrorId === item.job_id) {
        const desc = Protocol.describeError(state.recentActionError, "The saved file could not be opened.");
        main.append(el("div", { class: "recent-status", attrs: { "data-error": "true" }, text: desc.message }));
      }

      const busy = Boolean(state.recentBusy) || state.folderBusy;
      if (item.status === "completed" && item.saved) {
        const openKey = `${item.job_id}:open_file`;
        const revealKey = `${item.job_id}:reveal_file`;
        const actions = el("div", { class: "recent-actions" });
        actions.append(
          el(
            "button",
            {
              class: "mini-btn",
              attrs: { type: "button", disabled: busy },
              on: { click: () => void recentOpen(item, "open_file") },
            },
            state.recentBusy === openKey ? "Opening\u2026" : "Open file"
          ),
          el(
            "button",
            {
              class: "mini-btn",
              attrs: { type: "button", disabled: busy },
              on: { click: () => void recentOpen(item, "reveal_file") },
            },
            state.recentBusy === revealKey ? "Opening\u2026" : "Show in folder"
          )
        );
        main.append(actions);
      }
      row.append(main);
      list.append(row);
    }
  }

  async function loadRecent() {
    const seq = ++recentSeq;
    state.recentLoading = true;
    state.recentError = null;
    state.recentActionError = null;
    renderRecent();
    const response = await sendBackground({
      type: "downly:rpc",
      op: "get_download_history",
      params: { limit: 5 },
    });
    if (seq !== recentSeq) return;
    state.recentLoading = false;
    state.recentLoaded = true;
    if (!response || !response.ok) {
      state.recentError =
        (response && response.error) || { code: "native_error", message: "Could not load recent downloads." };
      renderRecent();
      return;
    }
    const rawItems = response.data && Array.isArray(response.data.items) ? response.data.items : [];
    state.recent = rawItems.map((item) => Protocol.normalizeJob(item)).filter(Boolean);
    renderRecent();
    void refreshActiveRecent();
  }

  async function refreshActiveRecent() {
    const active = state.recent
      .filter((item) => Protocol.isActiveStatus(item.status) && !activeRefreshInFlight.has(item.job_id))
      .slice(0, 3);
    if (!active.length) return;
    const gen = recentSeq;
    for (const item of active) activeRefreshInFlight.add(item.job_id);
    await Promise.all(
      active.map(async (item) => {
        try {
          const response = await sendBackground({
            type: "downly:rpc",
            op: "get_download_status",
            params: { job_id: item.job_id },
          });
          if (gen !== recentSeq) return;
          if (!response || !response.ok) return;
          const updated = Protocol.normalizeJob(response.data);
          if (!updated) return;
          const index = state.recent.findIndex((entry) => entry.job_id === updated.job_id);
          if (index >= 0) {
            state.recent[index] = updated;
            renderRecent();
          }
        } finally {
          activeRefreshInFlight.delete(item.job_id);
        }
      })
    );
  }

  async function recentOpen(item, op) {
    if (state.recentBusy) return;
    const key = `${item.job_id}:${op}`;
    state.recentBusy = key;
    state.recentActionError = null;
    state.recentActionErrorId = null;
    renderRecent();
    const response = await sendBackground({
      type: "downly:rpc",
      op,
      params: { job_id: item.job_id },
    });
    state.recentBusy = "";
    if (!response || !response.ok) {
      state.recentActionError =
        (response && response.error) || { code: "native_error", message: "The saved file could not be opened." };
      state.recentActionErrorId = item.job_id;
    }
    renderRecent();
  }

  async function openDownloadsFolder() {
    if (state.folderBusy) return;
    state.folderBusy = true;
    state.recentError = null;
    renderRecent();
    const response = await sendBackground({
      type: "downly:rpc",
      op: "open_downloads_folder",
      params: {},
    });
    state.folderBusy = false;
    if (!response || !response.ok) {
      state.recentError =
        (response && response.error) || { code: "native_error", message: "The downloads folder could not be opened." };
    }
    renderRecent();
  }

  // --------------------------------------------------------------------- init
  function loadActiveTab() {
    return new Promise((resolve) => {
      try {
        chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
          try {
            void chrome.runtime.lastError;
          } catch (_error) {
            /* ignore */
          }
          resolve(Array.isArray(tabs) && tabs.length ? tabs[0] : null);
        });
      } catch (_error) {
        resolve(null);
      }
    });
  }

  async function init() {
    $("versionLabel").textContent = `v${chrome.runtime.getManifest().version}`;
    $("helpLink").href = Protocol.HELP_URL;
    $("recentRefreshBtn").addEventListener("click", () => void loadRecent());
    $("openFolderBtn").addEventListener("click", () => void openDownloadsFolder());
    $("settingsBtn").addEventListener("click", () => {
      try {
        chrome.runtime.openOptionsPage();
      } catch (_error) {
        /* ignore */
      }
      window.close();
    });

    renderEngine();
    renderPage();
    renderRecent();

    const tab = await loadActiveTab();
    state.tab = tab ? { id: tab.id, url: tab.url || "", title: tab.title || "" } : null;
    if (state.tab && state.tab.url) {
      state.page = Platforms.detectPageUrl(state.tab.url);
    } else {
      state.page = null;
    }
    renderPage();

    await Promise.all([loadStatus(false), loadRecent()]);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => void init());
  } else {
    void init();
  }
})();
