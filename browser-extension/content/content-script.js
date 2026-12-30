/* DOWNLY in-page content script.
 *
 * Runs only on supported platform hosts (declared in manifest.json). It
 * renders a Shadow DOM floating button + download panel, asks the background
 * service worker to inspect the page URL through the local DOWNLY engine, and
 * shows only real formats / progress values returned by the native host.
 *
 * No page scripts are injected, no page media URLs are scraped, and no
 * cookies, credentials or browsing history are read.
 */
(function () {
  "use strict";

  const Protocol = globalThis.DownlyProtocol;
  const Platforms = globalThis.DownlyPlatforms;
  if (!Protocol || !Platforms) return;
  if (globalThis.__downlyContentBooted) return;
  globalThis.__downlyContentBooted = true;

  const STYLE_TEXT = globalThis.DownlyOverlayStyles || "";
  const ROOT_ID = "downly-extension-root";
  const POLL_INTERVAL_MS = 900;
  const POLL_RETRY_MS = 1800;
  const MAX_POLL_FAILURES = 2;

  let isTopFrame = false;
  try {
    isTopFrame = window.top === window;
  } catch (_error) {
    isTopFrame = false;
  }

  function runtimeIconUrl(path) {
    try {
      return chrome.runtime.getURL(path);
    } catch (_error) {
      return "";
    }
  }

  const ICON_48 = runtimeIconUrl("icons/icon-48.png");
  const ICON_128 = runtimeIconUrl("icons/icon-128.png");

  // ------------------------------------------------------------------ state
  let extensionAlive = true;
  let settings = { ...Protocol.DEFAULT_SETTINGS };
  let sessionId = 0;
  let statusSeq = 0;
  let inspectSeq = 0;
  let jobSeq = 0;
  let recentSeq = 0;

  let current = null; // { supported, platform, pageType, label, inspectUrl, pageUrl, key }
  let engineStatus = null;

  let hostEl = null;
  let shadow = null;
  let layer = null;
  let fab = null;
  let panel = null;
  let panelBody = null;
  let tabButtons = [];

  let panelOpen = false;
  let activeTab = "media";
  let lastFocus = null;

  let inspect = { status: "idle", data: null, error: null, key: null };
  let selectedFormatId = null;
  let startError = null;

  let job = null;
  let jobError = null;
  let actionPending = "";
  let pollTimer = null;
  let pollFailures = 0;
  let pollInFlight = false;

  let recent = { loading: false, loaded: false, items: [], error: null };
  let recentPending = "";

  // ------------------------------------------------------------------ utils
  function el(tag, options, ...children) {
    const node = document.createElement(tag);
    if (options) {
      for (const [key, value] of Object.entries(options)) {
        if (value === undefined || value === null || value === false) continue;
        if (key === "class") {
          node.className = value;
        } else if (key === "text") {
          node.textContent = value;
        } else if (key === "attrs") {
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
    appendChildren(node, children);
    return node;
  }

  function appendChildren(node, children) {
    for (const child of children) {
      if (child === null || child === undefined || child === false) continue;
      if (Array.isArray(child)) {
        appendChildren(node, child);
      } else if (child.nodeType) {
        node.append(child);
      } else {
        node.append(document.createTextNode(String(child)));
      }
    }
  }

  function isHttpUrl(value) {
    return typeof value === "string" && /^https?:\/\//i.test(value);
  }

  function pageKeyOf(detected) {
    return `${detected.platform}|${detected.pageType}|${detected.inspectUrl}`;
  }

  // The URL an inspection result belongs to. `current.key` is the broader
  // platform|pageType|url navigation key; inspect results are keyed by the
  // canonical inspect URL, so compare against `current.inspectUrl` here.
  function currentPageKey() {
    return current ? current.inspectUrl : null;
  }

  function sendBackground(message) {
    return new Promise((resolve) => {
      let runtime;
      try {
        runtime = chrome.runtime;
        if (!runtime || !runtime.id) {
          resolve({
            ok: false,
            error: { code: "extension_context_invalid", message: "The DOWNLY extension was reloaded." },
          });
          return;
        }
      } catch (_error) {
        resolve({
          ok: false,
          error: { code: "extension_context_invalid", message: "The DOWNLY extension was reloaded." },
        });
        return;
      }
      try {
        runtime.sendMessage(message, (response) => {
          let lastError = "";
          try {
            lastError = runtime.lastError ? runtime.lastError.message || "Extension messaging failed." : "";
          } catch (_error) {
            lastError = "";
          }
          if (lastError) {
            const contextInvalid = /extension context invalidated/i.test(lastError);
            resolve({
              ok: false,
              error: {
                code: contextInvalid ? "extension_context_invalid" : "native_error",
                message: contextInvalid ? "The DOWNLY extension was reloaded." : lastError,
              },
            });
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

  function isFatalContextResponse(response) {
    return Boolean(
      response &&
        response.ok === false &&
        response.error &&
        response.error.code === "extension_context_invalid"
    );
  }

  function handleInvalidContext() {
    extensionAlive = false;
    stopPolling();
    unmountUi();
    current = null;
    engineStatus = null;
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

  function shouldPollJob(target) {
    if (!target) return false;
    if (Protocol.isActiveStatus(target.status)) return true;
    return target.status === "completed" && !target.saved && !target.save_error;
  }

  function retryBlockedCodes() {
    return [
      "job_expired",
      "download_token_expired",
      "invalid_token",
      "invalid_download_token",
      "job_not_found",
      "job_file_expired",
    ];
  }

  function canRetryJob(target) {
    if (!target) return false;
    if (target.status !== "failed" && target.status !== "cancelled") return false;
    if (target.error && retryBlockedCodes().includes(target.error.code)) return false;
    return true;
  }

  // ---------------------------------------------------------------- settings
  function readSettings() {
    return new Promise((resolve) => {
      try {
        chrome.storage.local.get({ settings: Protocol.DEFAULT_SETTINGS }, (items) => {
          try {
            void chrome.runtime.lastError;
          } catch (_error) {
            /* ignore */
          }
          resolve(Protocol.normalizeSettings(items && items.settings));
        });
      } catch (_error) {
        resolve({ ...Protocol.DEFAULT_SETTINGS });
      }
    });
  }

  function onStorageChanged(changes, areaName) {
    if (!extensionAlive) return;
    if (areaName !== "local" || !changes.settings) return;
    settings = Protocol.normalizeSettings(changes.settings.newValue);
    applySettingsToUi();
  }

  function applySettingsToUi() {
    if (!current) return;
    const available = Boolean(engineStatus && engineStatus.available);
    if (!settings.floatingButtonEnabled || !available) {
      if (hostEl) unmountUi();
      return;
    }
    if (!hostEl) mountUi();
    else renderLayerClasses();
    if (panelOpen) renderBody();
  }

  // -------------------------------------------------------------- navigation
  function resetPageState() {
    sessionId += 1;
    statusSeq += 1;
    inspectSeq += 1;
    jobSeq += 1;
    recentSeq += 1;
    stopPolling();
    unmountUi();
    current = null;
    engineStatus = null;
    inspect = { status: "idle", data: null, error: null, key: null };
    selectedFormatId = null;
    startError = null;
    job = null;
    jobError = null;
    actionPending = "";
    pollFailures = 0;
    pollInFlight = false;
    recent = { loading: false, loaded: false, items: [], error: null };
    recentPending = "";
    activeTab = "media";
    lastFocus = null;
  }

  function handleLocationChange() {
    if (!extensionAlive) return;
    const detected = Platforms.detectPageUrl(location.href);
    if (!detected.supported) {
      if (current) resetPageState();
      return;
    }
    const key = pageKeyOf(detected);
    if (current && current.key === key) {
      current.pageUrl = detected.pageUrl;
      return;
    }
    resetPageState();
    current = { ...detected, key };
    void refreshEngineAvailability(false);
  }

  function observeNavigation() {
    const schedule = () => handleLocationChange();
    window.addEventListener("popstate", schedule);
    window.addEventListener("hashchange", schedule);
    window.addEventListener("yt-navigate-finish", schedule);
    window.addEventListener("yt-page-data-updated", schedule);
    let usesNavigationApi = false;
    try {
      if (window.navigation && typeof window.navigation.addEventListener === "function") {
        window.navigation.addEventListener("currententrychange", schedule);
        usesNavigationApi = true;
      }
    } catch (_error) {
      usesNavigationApi = false;
    }
    if (!usesNavigationApi) {
      // Older browsers without the Navigation API: minimal URL check, paused
      // while the tab is hidden.
      window.setInterval(() => {
        if (!document.hidden) schedule();
      }, 1200);
    }
  }

  // ----------------------------------------------------------- engine status
  async function refreshEngineAvailability(force) {
    if (!current || !extensionAlive) return;
    const seq = ++statusSeq;
    const pageKey = current.key;
    const response = await sendBackground({ type: "downly:status", force: Boolean(force) });
    if (!extensionAlive) return;
    if (seq !== statusSeq || !current || current.key !== pageKey) return;
    if (!response) return;
    if (!response.ok) {
      if (isFatalContextResponse(response)) {
        handleInvalidContext();
        return;
      }
      engineStatus = {
        available: false,
        error: response.error || { code: "native_error", message: "DOWNLY is not available." },
      };
    } else {
      engineStatus =
        response.status && typeof response.status === "object"
          ? response.status
          : { available: false, error: { code: "native_error", message: "DOWNLY is not available." } };
    }
    applyEngineStatus();
  }

  function applyEngineStatus() {
    if (!current || !extensionAlive) return;
    if (engineStatus && engineStatus.available && settings.floatingButtonEnabled) {
      if (!hostEl) mountUi();
      else renderLayerClasses();
    } else if (hostEl) {
      unmountUi();
    }
  }

  function onEngineStatusMessage(message) {
    if (!extensionAlive) return;
    if (!message || !message.status || typeof message.status !== "object") return;
    if (!current) return;
    engineStatus = message.status;
    applyEngineStatus();
    if (panelOpen) renderBody();
  }

  // ------------------------------------------------------------------ UI DOM
  function mountUi() {
    if (!extensionAlive || !current || hostEl) return;
    document.querySelectorAll(`#${ROOT_ID}`).forEach((node) => node.remove());

    hostEl = document.createElement("div");
    hostEl.id = ROOT_ID;
    hostEl.setAttribute("data-downly-root", "true");
    hostEl.style.cssText =
      "position:fixed!important;inset:0!important;width:auto!important;height:auto!important;" +
      "z-index:2147483647!important;display:block!important;pointer-events:none!important;" +
      "margin:0!important;padding:0!important;border:0!important;background:transparent!important;" +
      "overflow:visible!important;transform:none!important;filter:none!important;contain:layout style!important;" +
      "visibility:visible!important;opacity:1!important;";
    shadow = hostEl.attachShadow({ mode: "open" });
    const styleEl = document.createElement("style");
    styleEl.textContent = STYLE_TEXT;
    shadow.appendChild(styleEl);

    layer = el("div", { class: "dl-layer" });
    fab = el(
      "button",
      {
        class: "dl-fab",
        attrs: {
          type: "button",
          "aria-label": "Open DOWNLY download panel",
          "aria-haspopup": "dialog",
          "aria-expanded": "false",
          title: "Download with DOWNLY",
        },
        on: { click: onFabClick },
      },
      el(
        "span",
        { class: "dl-fab-logo" },
        el("img", { attrs: { src: ICON_48, alt: "", draggable: "false" } })
      ),
      el("span", { class: "dl-fab-label", text: "DOWNLY" })
    );

    const closeBtn = el(
      "button",
      {
        class: "dl-icon-btn",
        attrs: { type: "button", "aria-label": "Close DOWNLY panel", title: "Close" },
        on: { click: () => closePanel() },
      },
      "\u00d7"
    );
    const brand = el(
      "div",
      { class: "dl-brand" },
      el(
        "span",
        { class: "dl-brand-mark" },
        el("img", { attrs: { src: ICON_48, alt: "", draggable: "false" } })
      ),
      el("span", { class: "dl-brand-name", text: "DOWNLY" }),
      el("span", { class: "dl-local-pill", text: "LOCAL" })
    );
    const head = el("div", { class: "dl-head" }, brand, closeBtn);
    tabButtons = [
      el(
        "button",
        {
          class: "dl-tab",
          attrs: { type: "button", role: "tab", "aria-selected": "true", "data-tab": "media" },
          on: { click: () => switchTab("media") },
        },
        "Media"
      ),
      el(
        "button",
        {
          class: "dl-tab",
          attrs: { type: "button", role: "tab", "aria-selected": "false", "data-tab": "recent" },
          on: { click: () => switchTab("recent") },
        },
        "Recent"
      ),
    ];
    const tabs = el(
      "div",
      { class: "dl-tabs", attrs: { role: "tablist", "aria-label": "DOWNLY sections" } },
      tabButtons
    );
    panelBody = el("div", { class: "dl-body" });
    panel = el(
      "section",
      {
        class: "dl-panel",
        attrs: { role: "dialog", "aria-label": "DOWNLY download panel", tabindex: "-1" },
      },
      head,
      tabs,
      panelBody
    );
    panel.hidden = true;
    layer.append(fab, panel);
    shadow.appendChild(layer);

    isolateHostEvents();
    ensureAttached();
    document.addEventListener("pointerdown", onDocumentPointerDown, true);
    document.addEventListener("keydown", onDocumentKeyDown, true);
    document.addEventListener("fullscreenchange", onFullscreenChange, true);
    document.addEventListener("webkitfullscreenchange", onFullscreenChange, true);

    renderLayerClasses();
    renderTabs();
    updatePanelVisibility();
    if (panelOpen) renderBody();
  }

  function unmountUi() {
    stopPolling();
    panelOpen = false;
    if (hostEl) {
      document.removeEventListener("pointerdown", onDocumentPointerDown, true);
      document.removeEventListener("keydown", onDocumentKeyDown, true);
      document.removeEventListener("fullscreenchange", onFullscreenChange, true);
      document.removeEventListener("webkitfullscreenchange", onFullscreenChange, true);
      try {
        hostEl.remove();
      } catch (_error) {
        /* ignore */
      }
    }
    hostEl = null;
    shadow = null;
    layer = null;
    fab = null;
    panel = null;
    panelBody = null;
    tabButtons = [];
    lastFocus = null;
  }

  function isolateHostEvents() {
    if (!hostEl) return;
    const stop = (event) => {
      if (event.type === "keydown" && event.key === "Escape") return;
      event.stopPropagation();
    };
    [
      "keydown",
      "keyup",
      "keypress",
      "mousedown",
      "mouseup",
      "click",
      "dblclick",
      "pointerdown",
      "pointerup",
      "wheel",
    ].forEach((type) => hostEl.addEventListener(type, stop));
  }

  function onDocumentPointerDown(event) {
    if (!panelOpen) return;
    const path = typeof event.composedPath === "function" ? event.composedPath() : [];
    if (hostEl && path.includes(hostEl)) return;
    closePanel();
  }

  function onDocumentKeyDown(event) {
    if (!panelOpen) return;
    if (event.key !== "Escape") return;
    event.preventDefault();
    event.stopPropagation();
    closePanel();
  }

  function fullscreenHostTarget() {
    const fs = document.fullscreenElement || document.webkitFullscreenElement || null;
    if (!fs || fs.nodeType !== 1) return null;
    const tag = String(fs.tagName || "").toUpperCase();
    if (
      ["VIDEO", "IFRAME", "FRAME", "IMG", "CANVAS", "AUDIO", "OBJECT", "EMBED", "INPUT", "TEXTAREA", "SELECT"].includes(
        tag
      )
    ) {
      return null;
    }
    return fs;
  }

  function ensureAttached() {
    if (!hostEl) return;
    const target = fullscreenHostTarget() || document.documentElement;
    if (target && hostEl.parentNode !== target) target.appendChild(hostEl);
  }

  function onFullscreenChange() {
    if (!extensionAlive) return;
    if (hostEl) ensureAttached();
  }

  function renderLayerClasses() {
    if (!layer) return;
    ensureAttached();
    const pos = Protocol.BUTTON_POSITIONS.includes(settings.buttonPosition)
      ? settings.buttonPosition
      : "top-right";
    layer.className = `dl-layer dl-pos-${pos}${isTopFrame ? "" : " dl-layer--embed"}`;
  }

  function updatePanelVisibility() {
    if (!panel || !fab) return;
    panel.hidden = !panelOpen;
    fab.setAttribute("aria-expanded", panelOpen ? "true" : "false");
    fab.setAttribute("aria-label", panelOpen ? "Close DOWNLY download panel" : "Open DOWNLY download panel");
  }

  function renderTabs() {
    for (const btn of tabButtons) {
      const isActive = btn.getAttribute("data-tab") === activeTab;
      btn.classList.toggle("dl-tab--active", isActive);
      btn.setAttribute("aria-selected", isActive ? "true" : "false");
    }
  }

  function renderAll() {
    renderLayerClasses();
    renderTabs();
    updatePanelVisibility();
    if (panelOpen) renderBody();
  }

  // -------------------------------------------------------------- panel open
  function onFabClick() {
    if (!extensionAlive) return;
    if (panelOpen) closePanel();
    else openPanel();
  }

  function openPanel() {
    if (!hostEl || !current || panelOpen) return;
    ensureAttached();
    panelOpen = true;
    activeTab = "media";
    try {
      lastFocus = shadow && shadow.activeElement ? shadow.activeElement : document.activeElement;
    } catch (_error) {
      lastFocus = null;
    }
    updatePanelVisibility();
    renderTabs();
    renderBody();
    try {
      if (panel) panel.focus({ preventScroll: true });
    } catch (_error) {
      /* ignore */
    }
    if (job) {
      if (shouldPollJob(job)) {
        jobError = null;
        pollFailures = 0;
        void refreshJobStatus({ fromPoll: false });
      }
    } else if (inspect.key !== current.inspectUrl || (inspect.status === "idle" && !inspect.error)) {
      void startInspect(false);
    }
  }

  function closePanel() {
    if (!panelOpen) return;
    panelOpen = false;
    stopPolling();
    updatePanelVisibility();
    const target = lastFocus && lastFocus.isConnected ? lastFocus : fab;
    lastFocus = null;
    if (target && typeof target.focus === "function") {
      try {
        target.focus({ preventScroll: true });
      } catch (_error) {
        /* ignore */
      }
    }
  }

  function switchTab(tab) {
    if (!panelOpen || !hostEl) return;
    if (tab !== "media" && tab !== "recent") return;
    if (activeTab === tab) return;
    activeTab = tab;
    if (panelBody) panelBody.scrollTop = 0;
    renderTabs();
    if (tab === "recent") {
      reloadRecent();
    } else {
      renderBody();
    }
  }

  // ------------------------------------------------------- inspect lifecycle
  async function startInspect(force) {
    if (!current || !extensionAlive) return;
    const session = sessionId;
    const seq = ++inspectSeq;
    const key = current.inspectUrl;
    const pageUrl = current.pageUrl;
    inspect = { status: "loading", data: null, error: null, key };
    selectedFormatId = null;
    startError = null;
    renderBody();
    const response = await sendBackground({
      type: "downly:inspect",
      url: pageUrl,
      force: Boolean(force),
    });
    if (!extensionAlive) return;
    if (session !== sessionId || seq !== inspectSeq || !current || current.inspectUrl !== key) return;
    if (isFatalContextResponse(response)) {
      handleInvalidContext();
      return;
    }
    if (!response.ok) {
      inspect = {
        status: "error",
        data: null,
        error: response.error || { code: "native_error", message: "DOWNLY could not inspect this media." },
        key,
      };
      renderBody();
      return;
    }
    const data = response.inspection;
    inspect = { status: "loaded", data, error: null, key };
    selectedFormatId = defaultFormatId(formatsOf(data));
    renderBody();
  }

  function formatsOf(data) {
    if (!data || !Array.isArray(data.formats)) return [];
    return data.formats.filter((item) => item && typeof item === "object" && typeof item.id === "string");
  }

  function defaultFormatId(formats) {
    if (!formats.length) return null;
    const downloadable = formats.filter((item) => item.downloadable && item.download_token);
    const best = downloadable.find((item) => item.id === "best");
    return (best || downloadable[0] || formats[0]).id;
  }

  function selectedFormat() {
    const data = inspect && inspect.status === "loaded" ? inspect.data : null;
    const formats = formatsOf(data);
    if (!formats.length) return null;
    return formats.find((item) => item.id === selectedFormatId) || formats[0];
  }

  function formatNoteFor(format) {
    if (!format) return "";
    if (!format.downloadable || !format.download_token) {
      return format.source_note || "This format is not available on this PC.";
    }
    return format.source_note || "";
  }

  // --------------------------------------------------------- job interaction
  function stopPolling() {
    if (pollTimer) {
      clearTimeout(pollTimer);
      pollTimer = null;
    }
  }

  function schedulePoll(delay) {
    if (pollTimer) {
      clearTimeout(pollTimer);
      pollTimer = null;
    }
    if (!extensionAlive || !panelOpen || !job || !shouldPollJob(job)) return;
    const session = sessionId;
    const seq = jobSeq;
    const jobId = job.job_id;
    pollTimer = setTimeout(() => {
      pollTimer = null;
      if (!extensionAlive || !panelOpen || session !== sessionId || seq !== jobSeq) return;
      if (!job || job.job_id !== jobId) return;
      if (document.hidden) return;
      if (actionPending) {
        schedulePoll(300);
        return;
      }
      void refreshJobStatus({ fromPoll: true });
    }, Math.max(0, delay));
  }

  async function refreshJobStatus(options) {
    if (!job || !job.job_id || !extensionAlive || pollInFlight) return;
    pollInFlight = true;
    const session = sessionId;
    const seq = jobSeq;
    const jobId = job.job_id;
    const fromPoll = Boolean(options && options.fromPoll);
    try {
      const response = await sendBackground({
        type: "downly:rpc",
        op: "get_download_status",
        params: { job_id: jobId },
      });
      if (!extensionAlive) return;
      if (session !== sessionId || seq !== jobSeq || !job || job.job_id !== jobId) return;
      if (isFatalContextResponse(response)) {
        handleInvalidContext();
        return;
      }
      if (!response.ok) {
        pollFailures += 1;
        jobError = response.error || { code: "native_error", message: "Could not refresh the download status." };
        if (fromPoll && pollFailures < MAX_POLL_FAILURES && shouldPollJob(job) && panelOpen) {
          renderBody();
          schedulePoll(POLL_RETRY_MS);
        } else {
          renderBody();
        }
        return;
      }
      const updated = Protocol.normalizeJob(response.data);
      if (!updated) {
        jobError = { code: "backend_error", message: "DOWNLY returned an invalid download status." };
        renderBody();
        return;
      }
      pollFailures = 0;
      jobError = null;
      job = updated;
      renderBody();
      if (shouldPollJob(job) && panelOpen) schedulePoll(POLL_INTERVAL_MS);
    } finally {
      pollInFlight = false;
    }
  }

  function retryCurrentStatus() {
    if (!job || actionPending) return;
    jobError = null;
    pollFailures = 0;
    renderBody();
    void refreshJobStatus({ fromPoll: false });
  }

  function startDownloadRequest(format, inspectData) {
    return sendBackground({
      type: "downly:rpc",
      op: "start_download",
      params: {
        token: format.download_token,
        format: format.format,
        format_label: format.label,
        title: inspectData.title,
        platform: inspectData.platform,
      },
    });
  }

  async function startDownload() {
    if (!current || actionPending) return;
    if (!inspect || inspect.status !== "loaded") return;
    const format = selectedFormat();
    if (!format || !format.downloadable || !format.download_token) return;
    const session = sessionId;
    const currentInspect = inspect;
    const wantedFormat = { id: format.id, format: format.format };
    actionPending = "start";
    startError = null;
    renderBody();
    let response = await startDownloadRequest(format, currentInspect.data);
    if (!extensionAlive || session !== sessionId) return;
    const tokenCode = !response.ok && response.error ? response.error.code : "";
    let finalError = null;
    if (tokenCode === "invalid_download_token" || tokenCode === "download_token_expired") {
      // DOWNLY Desktop restarted or the engine-issued token aged out. Refresh
      // the formats once and retry the download the user asked for, so a
      // restart does not leave the panel stuck on an unusable token.
      const refreshed = await sendBackground({
        type: "downly:inspect",
        url: current.pageUrl,
        force: true,
      });
      if (!extensionAlive || session !== sessionId || !current) return;
      if (isFatalContextResponse(refreshed)) {
        handleInvalidContext();
        return;
      }
      if (!refreshed.ok || !refreshed.inspection || typeof refreshed.inspection !== "object") {
        finalError = (refreshed && refreshed.error) || {
          code: tokenCode,
          message: "The download link expired and fresh formats could not be loaded. Click Refresh, then try again.",
        };
      } else {
        inspect = { status: "loaded", data: refreshed.inspection, error: null, key: currentPageKey() };
        const freshFormats = formatsOf(refreshed.inspection);
        const fresh =
          freshFormats.find((item) => item.id === wantedFormat.id && item.downloadable && item.download_token) ||
          freshFormats.find((item) => item.format === wantedFormat.format && item.downloadable && item.download_token) ||
          freshFormats.find((item) => item.downloadable && item.download_token) ||
          null;
        selectedFormatId = fresh ? fresh.id : defaultFormatId(freshFormats);
        if (fresh) {
          response = await startDownloadRequest(fresh, refreshed.inspection);
          if (!extensionAlive || session !== sessionId) return;
        } else {
          finalError = {
            code: "no_downloadable_format",
            message: "No downloadable format is available for this media on this PC.",
          };
        }
      }
    }
    actionPending = "";
    if (isFatalContextResponse(response)) {
      handleInvalidContext();
      return;
    }
    if (finalError || !response.ok) {
      startError = finalError || response.error || { code: "native_error", message: "The download could not be started." };
      renderBody();
      return;
    }
    const normalized = Protocol.normalizeJob(response.data);
    if (!normalized) {
      startError = { code: "backend_error", message: "DOWNLY returned an invalid download job." };
      renderBody();
      return;
    }
    job = normalized;
    jobError = null;
    pollFailures = 0;
    startError = null;
    jobSeq += 1;
    activeTab = "media";
    renderTabs();
    renderBody();
    if (shouldPollJob(job)) schedulePoll(250);
  }

  async function runJobAction(op, pendingKey) {
    if (!job || actionPending || !current) return;
    const session = sessionId;
    const seq = jobSeq;
    const jobId = job.job_id;
    actionPending = pendingKey;
    jobError = null;
    renderBody();
    const response = await sendBackground({
      type: "downly:rpc",
      op,
      params: { job_id: jobId },
    });
    if (!extensionAlive || session !== sessionId) return;
    actionPending = "";
    if (seq !== jobSeq || !job || job.job_id !== jobId) {
      renderBody();
      return;
    }
    if (isFatalContextResponse(response)) {
      handleInvalidContext();
      return;
    }
    if (!response.ok) {
      jobError = response.error || { code: "native_error", message: "The download action failed." };
      renderBody();
      if (shouldPollJob(job) && panelOpen) schedulePoll(POLL_RETRY_MS);
      return;
    }
    const updated = Protocol.normalizeJob(response.data);
    if (!updated) {
      jobError = { code: "backend_error", message: "DOWNLY returned an invalid download status." };
      renderBody();
      return;
    }
    job = updated;
    jobError = null;
    pollFailures = 0;
    if (shouldPollJob(job) && panelOpen) schedulePoll(350);
    else stopPolling();
    renderBody();
  }

  async function retryCurrentJob() {
    if (!job || actionPending || !current) return;
    const session = sessionId;
    const oldJobId = job.job_id;
    actionPending = "retry";
    jobError = null;
    renderBody();
    const response = await sendBackground({
      type: "downly:rpc",
      op: "retry_download",
      params: { job_id: oldJobId },
    });
    if (!extensionAlive || session !== sessionId) return;
    actionPending = "";
    if (isFatalContextResponse(response)) {
      handleInvalidContext();
      return;
    }
    if (!response.ok) {
      jobError = response.error || { code: "native_error", message: "The download could not be retried." };
      renderBody();
      return;
    }
    const updated = Protocol.normalizeJob(response.data);
    if (!updated) {
      jobError = { code: "backend_error", message: "DOWNLY returned an invalid download status." };
      renderBody();
      return;
    }
    job = updated;
    jobError = null;
    pollFailures = 0;
    jobSeq += 1;
    activeTab = "media";
    renderTabs();
    renderBody();
    if (shouldPollJob(job)) schedulePoll(250);
  }

  function chooseFormatAgain(forceInspect) {
    stopPolling();
    job = null;
    jobError = null;
    actionPending = "";
    jobSeq += 1;
    pollFailures = 0;
    activeTab = "media";
    const needsReload =
      Boolean(forceInspect) ||
      inspect.status !== "loaded" ||
      !current ||
      inspect.key !== current.inspectUrl;
    if (needsReload) {
      void startInspect(Boolean(forceInspect));
    } else {
      selectedFormatId = defaultFormatId(formatsOf(inspect.data));
      startError = null;
      renderBody();
    }
  }

  async function openSavedFile(op, pendingKey) {
    if (!job || actionPending || !job.saved) return;
    const session = sessionId;
    const seq = jobSeq;
    actionPending = pendingKey;
    jobError = null;
    renderBody();
    const response = await sendBackground({
      type: "downly:rpc",
      op,
      params: { job_id: job.job_id },
    });
    if (!extensionAlive || session !== sessionId) return;
    actionPending = "";
    if (isFatalContextResponse(response)) {
      handleInvalidContext();
      return;
    }
    if (seq !== jobSeq) return;
    if (!response.ok) {
      jobError = response.error || { code: "native_error", message: "The saved file could not be opened." };
    }
    renderBody();
  }

  // ------------------------------------------------------------- recent list
  function reloadRecent() {
    if (!panelOpen || !hostEl) return;
    if (recent.loading) {
      renderBody();
      return;
    }
    recent = { ...recent, loading: true, error: null };
    renderBody();
    const session = sessionId;
    const seq = ++recentSeq;
    void (async () => {
      const response = await sendBackground({
        type: "downly:rpc",
        op: "get_download_history",
        params: { limit: 12 },
      });
      if (!extensionAlive || session !== sessionId || seq !== recentSeq) return;
      if (isFatalContextResponse(response)) {
        handleInvalidContext();
        return;
      }
      if (!response.ok) {
        recent = {
          ...recent,
          loading: false,
          error: response.error || { code: "native_error", message: "Could not load recent downloads." },
        };
      } else {
        const rawItems = response.data && Array.isArray(response.data.items) ? response.data.items : [];
        const items = rawItems.map((item) => Protocol.normalizeJob(item)).filter(Boolean);
        recent = { loading: false, loaded: true, items, error: null };
      }
      if (panelOpen && activeTab === "recent") renderBody();
    })();
  }

  function openJobFromHistory(item) {
    stopPolling();
    job = Protocol.normalizeJob(item);
    jobError = null;
    actionPending = "";
    pollFailures = 0;
    jobSeq += 1;
    activeTab = "media";
    renderTabs();
    renderBody();
    if (shouldPollJob(job)) {
      void refreshJobStatus({ fromPoll: false });
    }
  }

  async function recentOpenEntry(item, op) {
    if (recentPending) return;
    const session = sessionId;
    recentPending = `${op}`;
    recent = { ...recent, error: null };
    renderBody();
    const response = await sendBackground({
      type: "downly:rpc",
      op,
      params: { job_id: item.job_id },
    });
    if (!extensionAlive || session !== sessionId) return;
    recentPending = "";
    if (isFatalContextResponse(response)) {
      handleInvalidContext();
      return;
    }
    if (!response.ok) {
      recent = {
        ...recent,
        error: response.error || { code: "native_error", message: "The saved file could not be opened." },
      };
    }
    if (panelOpen && activeTab === "recent") renderBody();
  }

  async function recentOpenFolder() {
    if (recentPending) return;
    const session = sessionId;
    recentPending = "folder";
    recent = { ...recent, error: null };
    renderBody();
    const response = await sendBackground({
      type: "downly:rpc",
      op: "open_downloads_folder",
      params: {},
    });
    if (!extensionAlive || session !== sessionId) return;
    recentPending = "";
    if (isFatalContextResponse(response)) {
      handleInvalidContext();
      return;
    }
    if (!response.ok) {
      recent = {
        ...recent,
        error: response.error || { code: "native_error", message: "The downloads folder could not be opened." },
      };
    }
    if (panelOpen && activeTab === "recent") renderBody();
  }

  // --------------------------------------------------------------- rendering
  function renderBody() {
    if (!panelBody || !panelOpen) return;
    ensureAttached();
    renderTabs();
    const content = activeTab === "recent" ? buildRecentView() : buildMediaView();
    panelBody.replaceChildren(content);
  }

  function buildLoadingView() {
    return el(
      "div",
      { class: "dl-state" },
      el("div", { class: "dl-spinner", attrs: { "aria-hidden": "true" } }),
      el("div", { class: "dl-state-title", text: "Reading media details" }),
      el("div", {
        class: "dl-state-text",
        text: "Asking your local DOWNLY engine for the real available formats.",
      })
    );
  }

  function buildErrorBox(desc, title) {
    return el(
      "div",
      { class: "dl-error-box", attrs: { role: "alert" } },
      title ? el("div", { class: "dl-error-title", text: title }) : null,
      el("div", { class: "dl-error-msg", text: desc.message }),
      desc.hint ? el("div", { class: "dl-error-hint", text: desc.hint }) : null,
      desc.code ? el("div", { class: "dl-error-code", text: `Code: ${desc.code}` }) : null
    );
  }

  function buildInstallLink() {
    return el(
      "a",
      {
        class: "dl-link",
        attrs: {
          href: Protocol.RELEASES_URL,
          target: "_blank",
          rel: "noopener noreferrer",
        },
      },
      "Get DOWNLY for Windows"
    );
  }

  function buildBanner(kind, desc, options) {
    const opts = options || {};
    const banner = el("div", {
      class: `dl-banner dl-banner--${kind === "warn" ? "warn" : "error"}`,
      attrs: { role: kind === "warn" ? "status" : "alert" },
    });
    banner.append(el("div", { class: "dl-banner-title", text: opts.title || desc.message }));
    if (opts.title) banner.append(el("div", { class: "dl-banner-text", text: desc.message }));
    if (desc.hint) banner.append(el("div", { class: "dl-banner-text", text: desc.hint }));
    if (opts.actions && opts.actions.length) {
      const actions = el("div", { class: "dl-banner-actions" });
      for (const action of opts.actions) actions.append(action);
      banner.append(actions);
    }
    return banner;
  }

  function buildInspectErrorView() {
    const desc = Protocol.describeError(inspect.error, "DOWNLY could not read this media.");
    const wrap = el("div", { class: "dl-view" }, buildErrorBox(desc, "Couldn't read this media"));
    const actions = el("div", { class: "dl-actions" });
    actions.append(
      el(
        "button",
        {
          class: "dl-btn dl-btn--primary",
          attrs: { type: "button" },
          on: { click: () => void startInspect(true) },
        },
        "Retry"
      )
    );
    wrap.append(actions);
    if (needsInstallLink(desc.code)) {
      wrap.append(el("div", { class: "dl-link-row" }, buildInstallLink()));
    }
    return wrap;
  }

  function buildInspectView() {
    const data = inspect.data || {};
    const formats = formatsOf(data);
    let selected = formats.find((item) => item.id === selectedFormatId) || null;
    if (!selected && formats.length) {
      selected = formats.find((item) => item.id === defaultFormatId(formats)) || formats[0] || null;
      selectedFormatId = selected ? selected.id : null;
    }
    const wrap = el("div", { class: "dl-view" });

    // Thumbnail (only when the engine returned a real http(s) thumbnail URL).
    const thumb = el("div", { class: "dl-thumb" });
    thumb.append(
      el(
        "div",
        { class: "dl-thumb-fallback", attrs: { "aria-hidden": "true" } },
        el("img", { attrs: { src: ICON_128, alt: "", draggable: "false" } })
      )
    );
    if (isHttpUrl(data.thumbnail_url)) {
      const img = el("img", {
        class: "dl-thumb-img",
        attrs: {
          src: data.thumbnail_url,
          alt: "",
          referrerpolicy: "no-referrer",
          loading: "lazy",
          decoding: "async",
        },
      });
      img.addEventListener("error", () => img.remove());
      thumb.append(img);
    }
    const platformName = data.platform_display_name || Platforms.platformDisplayName(data.platform || (current && current.platform));
    thumb.append(el("span", { class: "dl-badge-platform", text: platformName }));
    const duration = data.duration_formatted || Protocol.formatDuration(data.duration_seconds);
    if (duration) thumb.append(el("span", { class: "dl-badge-duration", text: duration }));
    wrap.append(thumb);

    wrap.append(el("h3", { class: "dl-title", text: data.title || "Media" }));

    const metaParts = [];
    metaParts.push(platformName);
    if (current && current.label) metaParts.push(current.label);
    if (data.creator_name) metaParts.push(`by ${data.creator_name}`);
    const submeta = el("div", { class: "dl-submeta" });
    metaParts.forEach((part, index) => {
      if (index > 0) submeta.append(el("span", { class: "dl-dot-sep", text: "\u00b7" }));
      submeta.append(el("span", { text: part }));
    });
    wrap.append(submeta);

    const downloadable = formats.filter((item) => item.downloadable && item.download_token);
    if (data.limitation_reason && data.download_capability !== "available") {
      wrap.append(el("div", { class: "dl-notice dl-notice--warn", text: data.limitation_reason }));
    }
    if (!formats.length) {
      wrap.append(
        el("div", {
          class: "dl-notice dl-notice--warn",
          text: data.limitation_reason || "DOWNLY did not return any downloadable formats for this media.",
        })
      );
    } else if (!downloadable.length) {
      wrap.append(
        el("div", {
          class: "dl-notice dl-notice--warn",
          text: data.limitation_reason || "No downloadable format is available for this media on this PC.",
        })
      );
    }

    if (formats.length) {
      const field = el("div", { class: "dl-field" });
      field.append(el("label", { class: "dl-label", attrs: { for: "dl-format-select" }, text: "Format & quality" }));
      const select = el("select", {
        class: "dl-select",
        attrs: { id: "dl-format-select", "aria-label": "Download format and quality" },
      });
      for (const format of formats) {
        const option = el("option", {
          attrs: { value: format.id },
          props: {
            disabled: !(format.downloadable && format.download_token),
            selected: Boolean(selected && format.id === selected.id),
          },
        });
        option.textContent = Protocol.formatOptionLabel(format);
        select.append(option);
      }
      const noteEl = el("p", { class: "dl-format-note" });
      const dlBtn = el(
        "button",
        {
          class: "dl-btn dl-btn--primary",
          attrs: { type: "button" },
          on: { click: () => void startDownload() },
        },
        "Download"
      );
      const refreshBtn = el(
        "button",
        {
          class: "dl-btn dl-btn--ghost",
          attrs: { type: "button", title: "Fetch fresh formats and download links" },
          on: { click: () => void startInspect(true) },
        },
        "Refresh"
      );

      const syncControls = () => {
        const chosen = formats.find((item) => item.id === select.value) || null;
        const canDownload = Boolean(chosen && chosen.downloadable && chosen.download_token);
        const starting = actionPending === "start";
        dlBtn.disabled = !canDownload || Boolean(actionPending);
        dlBtn.textContent = starting ? "Starting..." : "Download";
        refreshBtn.disabled = Boolean(actionPending);
        select.disabled = Boolean(actionPending);
        noteEl.textContent = formatNoteFor(chosen);
      };
      select.addEventListener("change", () => {
        selectedFormatId = select.value;
        startError = null;
        syncControls();
      });
      syncControls();
      field.append(select, noteEl);
      wrap.append(field);

      if (startError) {
        const desc = Protocol.describeError(startError, "The download could not be started.");
        wrap.append(buildErrorBox(desc, "Couldn't start the download"));
      }

      const actions = el("div", { class: "dl-actions" }, dlBtn, refreshBtn);
      wrap.append(actions);

      if (!downloadable.length && isHttpUrl(data.authorized_alternative_url)) {
        const linkRow = el("div", { class: "dl-link-row" });
        linkRow.append(
          el(
            "a",
            {
              class: "dl-link",
              attrs: {
                href: data.authorized_alternative_url,
                target: "_blank",
                rel: "noopener noreferrer",
              },
            },
            data.authorized_alternative_label || "Open original media"
          )
        );
        wrap.append(linkRow);
      }
    } else if (startError) {
      wrap.append(
        buildErrorBox(
          Protocol.describeError(startError, "The download could not be started."),
          "Couldn't start the download"
        )
      );
    }
    return wrap;
  }

  function buildMediaView() {
    if (job) return buildJobView();
    if (inspect.status === "loaded" && inspect.key === currentPageKey()) {
      if (!inspect.data || typeof inspect.data !== "object") return buildLoadingView();
      return buildInspectView();
    }
    if (inspect.status === "error" && inspect.key === currentPageKey()) {
      return buildInspectErrorView();
    }
    return buildLoadingView();
  }

  function jobPlatformName(platform) {
    return Platforms.platformDisplayName(platform);
  }

  function buildJobView() {
    const wrap = el("div", { class: "dl-job" });
    const title = job.title || (inspect.data && inspect.data.title) || "Downloaded media";
    wrap.append(el("h3", { class: "dl-job-title", text: title }));

    const meta = el("div", { class: "dl-job-meta" });
    meta.append(el("span", { class: "dl-chip", text: jobPlatformName(job.platform) }));
    const formatLabel = [job.format ? String(job.format).toUpperCase() : "", job.format_label]
      .filter(Boolean)
      .join(" \u00b7 ");
    if (formatLabel) meta.append(el("span", { class: "dl-chip dl-chip--plain", text: formatLabel }));
    wrap.append(meta);

    const progress = Protocol.clampProgress(job.progress);
    const pct = Math.round(progress);
    const label = Protocol.statusLabel(job);
    const pausing = job.status === "running" && /pausing/i.test(job.status_text || "");

    const card = el("div", { class: "dl-progress-card" });
    const row = el(
      "div",
      { class: "dl-row" },
      el(
        "span",
        { class: "dl-status-pill", attrs: { "data-status": job.status } },
        el("span", { class: "dl-status-dot", attrs: { "aria-hidden": "true" } }),
        el("span", { text: label })
      ),
      el("span", { class: "dl-percent", text: `${pct}%` })
    );
    card.append(row);

    let fillClass = "dl-progress-fill";
    if (job.status === "paused") fillClass += " dl-progress-fill--paused";
    else if (job.status === "failed") fillClass += " dl-progress-fill--failed";
    else if (job.status === "cancelled") fillClass += " dl-progress-fill--cancelled";
    else if (job.status === "completed") fillClass += " dl-progress-fill--completed";
    const fill = el("div", { class: fillClass });
    fill.style.width = `${progress}%`;
    card.append(
      el(
        "div",
        {
          class: "dl-progress",
          attrs: {
            role: "progressbar",
            "aria-label": "Download progress",
            "aria-valuemin": "0",
            "aria-valuemax": "100",
            "aria-valuenow": String(pct),
            "aria-valuetext": `${pct}%`,
          },
        },
        fill
      )
    );
    const details = Protocol.progressDetails(job);
    if (details) card.append(el("div", { class: "dl-detail", text: details }));
    const showStatusText =
      job.status_text && !(job.status === "completed" && job.saved) && job.status_text !== label;
    if (showStatusText) card.append(el("div", { class: "dl-status-text", text: job.status_text }));
    wrap.append(card);

    if (job.status === "failed") {
      const desc = Protocol.describeError(
        job.error || { code: "download_failed", message: "The download failed. Try again or choose another format." },
        "The download failed."
      );
      const box = buildErrorBox(desc, "Download failed");
      wrap.append(box);
    }

    if (job.save_error) {
      const desc = Protocol.describeError(job.save_error, "The file could not be saved to the DOWNLY folder.");
      wrap.append(buildBanner("warn", desc, { title: "Couldn't save the file" }));
    }

    if (jobError) {
      const desc = Protocol.describeError(jobError, "Couldn't update this download.");
      const polling = shouldPollJob(job);
      const retryBtn = el(
        "button",
        {
          class: "dl-btn dl-btn--secondary",
          attrs: { type: "button" },
          on: {
            click: () => {
              if (polling) retryCurrentStatus();
              else {
                jobError = null;
                renderBody();
              }
            },
          },
        },
        polling ? "Retry" : "Dismiss"
      );
      wrap.append(buildBanner("error", desc, { title: desc.message, actions: [retryBtn] }));
    }

    if (job.status === "completed" && job.saved) {
      const saved = job.saved;
      const size = Protocol.formatBytes(saved.size_bytes);
      const fileLine = size ? `${saved.filename} \u00b7 ${size}` : saved.filename;
      wrap.append(
        el(
          "div",
          { class: "dl-saved" },
          el("span", { class: "dl-saved-icon", attrs: { "aria-hidden": "true" } }, "\u2713"),
          el(
            "div",
            { class: "dl-saved-main" },
            el("div", { class: "dl-saved-label", text: "Saved to the DOWNLY folder" }),
            el("div", { class: "dl-saved-file", text: fileLine || "Downloaded file" })
          )
        )
      );
    }

    // Action buttons
    const busy = Boolean(actionPending);
    const actions = el("div", { class: "dl-actions" });
    const addBtn = (labelText, variant, handler, options) => {
      const opts = options || {};
      const btn = el(
        "button",
        {
          class: `dl-btn dl-btn--${variant}${opts.wide ? " dl-btn--wide" : ""}`,
          attrs: { type: "button", disabled: busy || Boolean(opts.disabled) },
          on: { click: handler },
        },
        labelText
      );
      actions.append(btn);
      return btn;
    };

    const retryBlocked = Boolean(
      jobError && retryBlockedCodes().includes(jobError.code) && !shouldPollJob(job)
    );

    if (job.status === "queued") {
      addBtn(actionPending === "cancel" ? "Cancelling..." : "Cancel", "danger", () => void runJobAction("cancel_download", "cancel"), {
        wide: true,
      });
    } else if (job.status === "running") {
      if (pausing || actionPending === "pause") {
        addBtn("Pausing...", "secondary", () => {}, { disabled: true });
      } else {
        addBtn("Pause", "secondary", () => void runJobAction("pause_download", "pause"));
      }
      addBtn(actionPending === "cancel" ? "Cancelling..." : "Cancel", "danger", () => void runJobAction("cancel_download", "cancel"));
    } else if (job.status === "paused") {
      addBtn(actionPending === "resume" ? "Resuming..." : "Resume", "primary", () => void runJobAction("resume_download", "resume"));
      addBtn(actionPending === "cancel" ? "Cancelling..." : "Cancel", "danger", () => void runJobAction("cancel_download", "cancel"));
    } else if (job.status === "failed") {
      if (canRetryJob(job) && !retryBlocked) {
        addBtn(actionPending === "retry" ? "Retrying..." : "Retry", "primary", () => void retryCurrentJob());
        addBtn("Choose format", "ghost", () => chooseFormatAgain(false));
      } else {
        addBtn("Refresh formats", "primary", () => chooseFormatAgain(true));
        addBtn("Recent", "ghost", () => switchTab("recent"));
      }
    } else if (job.status === "cancelled") {
      if (canRetryJob(job) && !retryBlocked) {
        addBtn(actionPending === "retry" ? "Retrying..." : "Retry", "primary", () => void retryCurrentJob());
        addBtn("Choose format", "ghost", () => chooseFormatAgain(false));
      } else {
        addBtn("Refresh formats", "primary", () => chooseFormatAgain(true));
        addBtn("Recent", "ghost", () => switchTab("recent"));
      }
    } else if (job.status === "completed") {
      if (job.saved) {
        addBtn(actionPending === "open_file" ? "Opening..." : "Open file", "primary", () => void openSavedFile("open_file", "open_file"));
        addBtn(
          actionPending === "reveal_file" ? "Opening..." : "Show in folder",
          "secondary",
          () => void openSavedFile("reveal_file", "reveal_file")
        );
      } else if (job.save_error) {
        addBtn("Start over", "primary", () => chooseFormatAgain(true));
        addBtn("Recent", "ghost", () => switchTab("recent"));
      } else {
        addBtn("Refresh", "secondary", () => retryCurrentStatus());
      }
    }
    if (actions.childNodes.length) wrap.append(actions);

    if (job.status === "completed" && job.saved) {
      const textRow = el("div", { class: "dl-link-row" });
      textRow.append(
        el(
          "button",
          {
            class: "dl-btn-text",
            attrs: { type: "button", disabled: busy },
            on: { click: () => chooseFormatAgain(false) },
          },
          "Choose another format"
        ),
        el(
          "button",
          {
            class: "dl-btn-text",
            attrs: { type: "button", disabled: busy },
            on: { click: () => switchTab("recent") },
          },
          "Recent downloads"
        )
      );
      wrap.append(textRow);
    }

    return wrap;
  }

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

  function historyStatusLine(item) {
    if (item.status === "completed") {
      if (item.saved) return "Saved to the DOWNLY folder";
      if (item.save_error) {
        return Protocol.describeError(item.save_error, "The downloaded file could not be saved.").message;
      }
      return "Completed, finishing save...";
    }
    if (item.status === "failed") {
      const desc = Protocol.describeError(
        item.error || { code: "download_failed", message: "Download failed." },
        "Download failed."
      );
      return desc.message;
    }
    if (item.status === "cancelled") return "Cancelled";
    return `${Protocol.statusLabel(item)} \u00b7 ${Math.round(Protocol.clampProgress(item.progress))}%`;
  }

  function buildRecentView() {
    const wrap = el("div", { class: "dl-recent" });
    const refreshBtn = el(
      "button",
      {
        class: "dl-btn-text",
        attrs: { type: "button", disabled: recent.loading || Boolean(recentPending) },
        on: { click: () => reloadRecent() },
      },
      recent.loading ? "Refreshing..." : "Refresh"
    );
    wrap.append(
      el(
        "div",
        { class: "dl-recent-head" },
        el("span", { class: "dl-recent-title", text: "Recent downloads" }),
        refreshBtn
      )
    );

    if (recent.error) {
      const desc = Protocol.describeError(recent.error, "Couldn't load recent downloads.");
      const retry = el(
        "button",
        {
          class: "dl-btn dl-btn--secondary",
          attrs: { type: "button", disabled: Boolean(recentPending) },
          on: { click: () => reloadRecent() },
        },
        "Retry"
      );
      wrap.append(buildBanner("error", desc, { title: desc.message, actions: [retry] }));
    }

    if (recent.loading && !recent.items.length) {
      wrap.append(
        el(
          "div",
          { class: "dl-state dl-state--compact" },
          el("div", { class: "dl-spinner", attrs: { "aria-hidden": "true" } }),
          el("div", { class: "dl-state-text", text: "Loading recent downloads..." })
        )
      );
    } else if (!recent.loading && !recent.items.length) {
      wrap.append(
        el(
          "div",
          { class: "dl-state dl-state--compact" },
          el("div", { class: "dl-state-title", text: "No downloads yet" }),
          el("div", {
            class: "dl-state-text",
            text: "Downloads you start from DOWNLY will appear here with Open file and Show in folder actions.",
          })
        )
      );
    } else if (recent.items.length) {
      const list = el("div", { class: "dl-history" });
      for (const item of recent.items) {
        const row = el("div", { class: "dl-history-item" });
        row.append(
          el("span", {
            class: "dl-history-icon",
            attrs: { "data-status": item.status, "aria-hidden": "true" },
            text: historyIcon(item.status),
          })
        );
        const main = el("div", { class: "dl-history-main" });
        main.append(el("div", { class: "dl-history-title", text: item.title || "Downloaded media" }));
        const metaParts = [jobPlatformName(item.platform)];
        if (item.format_label) metaParts.push(item.format_label);
        if (item.format) metaParts.push(String(item.format).toUpperCase());
        main.append(el("div", { class: "dl-history-meta", text: metaParts.join(" \u00b7 ") }));
        const statusLine = el("div", {
          class: `dl-history-status${item.status === "failed" ? " dl-history-status--error" : ""}`,
          text: historyStatusLine(item),
        });
        main.append(statusLine);

        const itemActions = el("div", { class: "dl-history-actions" });
        const disabledAll = Boolean(recentPending);
        if (item.status === "completed" && item.saved) {
          itemActions.append(
            el(
              "button",
              {
                class: "dl-mini-btn",
                attrs: { type: "button", disabled: disabledAll },
                on: { click: () => void recentOpenEntry(item, "open_file") },
              },
              recentPending === "open_file" ? "Opening..." : "Open file"
            ),
            el(
              "button",
              {
                class: "dl-mini-btn",
                attrs: { type: "button", disabled: disabledAll },
                on: { click: () => void recentOpenEntry(item, "reveal_file") },
              },
              recentPending === "reveal_file" ? "Opening..." : "Show in folder"
            )
          );
        } else {
          itemActions.append(
            el(
              "button",
              {
                class: "dl-mini-btn",
                attrs: { type: "button", disabled: disabledAll },
                on: { click: () => openJobFromHistory(item) },
              },
              item.status === "failed" || item.status === "cancelled" ? "Open" : "View"
            )
          );
        }
        main.append(itemActions);
        row.append(main);
        list.append(row);
      }
      wrap.append(list);
    }

    const foot = el("div", { class: "dl-recent-foot dl-actions" });
    foot.append(
      el(
        "button",
        {
          class: "dl-btn dl-btn--ghost dl-btn--wide",
          attrs: { type: "button", disabled: Boolean(recentPending) && recentPending !== "folder" },
          on: { click: () => void recentOpenFolder() },
        },
        recentPending === "folder" ? "Opening folder..." : "Open downloads folder"
      )
    );
    wrap.append(foot);
    return wrap;
  }

  // -------------------------------------------------------- global listeners
  function onVisibilityChange() {
    if (!extensionAlive) return;
    if (document.hidden) {
      if (pollTimer) {
        clearTimeout(pollTimer);
        pollTimer = null;
      }
      return;
    }
    if (current && (!engineStatus || !engineStatus.available)) void refreshEngineAvailability(false);
    if (panelOpen && job && shouldPollJob(job) && !actionPending && !jobError) {
      void refreshJobStatus({ fromPoll: false });
    }
  }

  function onWindowFocus() {
    if (!extensionAlive || !current) return;
    if (!engineStatus || !engineStatus.available) void refreshEngineAvailability(false);
  }

  function onPageHide() {
    stopPolling();
  }

  function onPageShow() {
    if (!extensionAlive) return;
    handleLocationChange();
    if (current && (!engineStatus || !engineStatus.available)) void refreshEngineAvailability(false);
    if (panelOpen && job && shouldPollJob(job) && !actionPending && !jobError) {
      void refreshJobStatus({ fromPoll: false });
    }
  }

  function attachGlobalListeners() {
    try {
      chrome.storage.onChanged.addListener(onStorageChanged);
    } catch (_error) {
      /* ignore */
    }
    try {
      chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
        if (!message || typeof message !== "object") return false;
        if (message.type === "downly:engine-status") {
          onEngineStatusMessage(message);
          sendResponse({ ok: true });
          return false;
        }
        if (message.type === "downly:open-panel") {
          if (!extensionAlive) {
            sendResponse({ ok: false, error: { code: "extension_context_invalid", message: "Reload the page." } });
            return false;
          }
          if (!current) {
            sendResponse({ ok: false, error: { code: "unsupported_page", message: "This page is not a supported media page." } });
            return false;
          }
          if (!hostEl) {
            sendResponse({
              ok: false,
              error: {
                code: "engine_unavailable",
                message: "DOWNLY Desktop is not available yet. Use Reconnect in the popup, then try again.",
              },
            });
            return false;
          }
          if (!panelOpen) openPanel();
          sendResponse({ ok: true });
          return false;
        }
        return false;
      });
    } catch (_error) {
      /* ignore */
    }
    document.addEventListener("visibilitychange", onVisibilityChange);
    window.addEventListener("focus", onWindowFocus);
    window.addEventListener("pagehide", onPageHide);
    window.addEventListener("pageshow", onPageShow);
  }

  async function init() {
    document.querySelectorAll(`#${ROOT_ID}`).forEach((node) => node.remove());
    settings = await readSettings();
    if (!extensionAlive) return;
    attachGlobalListeners();
    observeNavigation();
    handleLocationChange();
  }

  void init();
})();
