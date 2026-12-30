/* DOWNLY extension MV3 service worker.
 *
 * Responsibilities:
 *  - own the single native messaging port (via NativeBridge)
 *  - answer content-script / popup / settings requests
 *  - cache engine status briefly and optionally auto-start DOWNLY Desktop
 *  - cache inspect results briefly and de-duplicate in-flight inspections
 *  - validate the small RPC surface before forwarding to the native host
 *
 * There is no background polling and no remote network access.
 */

importScripts("../shared/protocol.js", "../shared/platforms.js", "native-bridge.js");

const Protocol = globalThis.DownlyProtocol;
const Platforms = globalThis.DownlyPlatforms;
const Bridge = globalThis.DownlyNativeBridge;

const INSPECT_CACHE_TTL_MS = 90000;
const INSPECT_CACHE_MAX = 20;
const STATUS_TTL_AVAILABLE_MS = 12000;
const STATUS_TTL_UNAVAILABLE_MS = 6000;
const MAX_STATUS_SUBSCRIBERS = 250;

const bridge = new Bridge.NativeBridge(
  () => chrome.runtime.connectNative(Protocol.HOST_NAME),
  () => (chrome.runtime.lastError ? chrome.runtime.lastError.message : "")
);

// ------------------------------------------------------------------ settings
let settings = { ...Protocol.DEFAULT_SETTINGS };

function storageGet(key) {
  return new Promise((resolve) => {
    try {
      chrome.storage.local.get(key, (items) => resolve(items || {}));
    } catch (_error) {
      resolve({});
    }
  });
}

function storageSet(items) {
  return new Promise((resolve) => {
    try {
      chrome.storage.local.set(items, () => resolve());
    } catch (_error) {
      resolve();
    }
  });
}

async function loadSettings() {
  const items = await storageGet("settings");
  const hasStored = items && items.settings && typeof items.settings === "object";
  settings = Protocol.normalizeSettings(items ? items.settings : undefined);
  if (!hasStored) await storageSet({ settings });
  return settings;
}

const settingsReady = loadSettings();

chrome.storage.onChanged.addListener((changes, areaName) => {
  if (areaName === "local" && changes.settings) {
    settings = Protocol.normalizeSettings(changes.settings.newValue);
  }
});

// --------------------------------------------------------------- host status
let statusValue = null;
let statusAt = 0;
let statusPromise = null;
const statusSubscribers = new Set();

function errorToObject(error) {
  if (error && typeof error === "object") {
    const code = typeof error.code === "string" && /^[a-z0-9_]+$/i.test(error.code) ? error.code : "native_error";
    const result = {
      code,
      message: typeof error.message === "string" && error.message ? error.message : "Something went wrong.",
    };
    if (typeof error.detail === "string" && error.detail) result.detail = error.detail;
    return result;
  }
  return { code: "native_error", message: "Something went wrong." };
}

function normalizeHost(raw) {
  if (!raw || typeof raw !== "object") return null;
  return {
    name: typeof raw.name === "string" ? raw.name : Protocol.HOST_NAME,
    version: typeof raw.version === "string" ? raw.version : "",
    protocol_version: Number.isFinite(Number(raw.protocol_version)) ? Number(raw.protocol_version) : 1,
  };
}

function normalizeDesktop(raw) {
  if (!raw || typeof raw !== "object") return null;
  const desktop = {
    installed: Boolean(raw.installed),
    running: Boolean(raw.running),
    version: typeof raw.version === "string" ? raw.version : null,
  };
  if (raw.engine && typeof raw.engine === "object") {
    desktop.engine = {
      yt_dlp: Boolean(raw.engine.yt_dlp),
      ffmpeg: Boolean(raw.engine.ffmpeg),
      ffprobe: Boolean(raw.engine.ffprobe),
      js_runtime: typeof raw.engine.js_runtime === "string" ? raw.engine.js_runtime : null,
    };
  }
  return desktop;
}

function normalizeDownloads(raw) {
  const active = raw && Number.isFinite(Number(raw.active)) ? Math.max(0, Number(raw.active)) : 0;
  const recorded = raw && Number.isFinite(Number(raw.recorded)) ? Math.max(0, Number(raw.recorded)) : 0;
  return { active, recorded };
}

function unavailableStatus(host, desktop, error, downloads, hostConnected) {
  return {
    available: false,
    hostConnected: typeof hostConnected === "boolean" ? hostConnected : Boolean(host),
    host: host || null,
    desktop: desktop || null,
    downloads: downloads || { active: 0, recorded: 0 },
    error: errorToObject(error),
    checkedAt: Date.now(),
  };
}

function statusFromHostPayload(raw) {
  if (!raw || typeof raw !== "object") {
    return unavailableStatus(null, null, { code: "native_error", message: "DOWNLY helper returned an invalid status." });
  }
  const host = normalizeHost(raw.host);
  const desktop = normalizeDesktop(raw.desktop);
  const downloads = normalizeDownloads(raw.downloads);
  if (!desktop) {
    return unavailableStatus(host, null, { code: "native_error", message: "DOWNLY helper returned an invalid status." }, downloads, true);
  }
  if (!desktop.running) {
    if (!desktop.installed) {
      return unavailableStatus(host, desktop, { code: "desktop_not_installed", message: "DOWNLY Desktop is not installed on this PC." }, downloads, true);
    }
    return unavailableStatus(host, desktop, { code: "desktop_not_running", message: "DOWNLY Desktop is not running." }, downloads, true);
  }
  if (desktop.engine && desktop.engine.yt_dlp === false) {
    return unavailableStatus(host, desktop, { code: "engine_unavailable", message: "The DOWNLY media engine is not available." }, downloads, true);
  }
  return {
    available: true,
    hostConnected: true,
    host,
    desktop,
    downloads,
    error: null,
    checkedAt: Date.now(),
  };
}

function statusFingerprint(status) {
  if (!status) return "";
  return [
    status.available ? "1" : "0",
    status.error ? status.error.code : "",
    status.desktop && status.desktop.version ? status.desktop.version : "",
    status.host && status.host.version ? status.host.version : "",
  ].join("|");
}

function broadcastStatus(status) {
  for (const tabId of Array.from(statusSubscribers)) {
    try {
      chrome.tabs.sendMessage(tabId, { type: "downly:engine-status", status }, () => {
        // Reading lastError prevents "Unchecked runtime.lastError" noise for
        // tabs that navigated away or have no content script.
        void chrome.runtime.lastError;
      });
    } catch (_error) {
      statusSubscribers.delete(tabId);
    }
  }
}

function rememberStatus(next) {
  const previous = statusValue;
  statusValue = next;
  statusAt = Date.now();
  if (previous && statusFingerprint(previous) !== statusFingerprint(next)) {
    broadcastStatus(next);
  }
  return next;
}

async function refreshStatus(force) {
  await settingsReady;
  const now = Date.now();
  if (!force && statusValue) {
    const ttl = statusValue.available ? STATUS_TTL_AVAILABLE_MS : STATUS_TTL_UNAVAILABLE_MS;
    if (now - statusAt < ttl) return statusValue;
  }
  if (statusPromise) return statusPromise;
  statusPromise = (async () => {
    let result;
    try {
      const raw = await bridge.request("get_status", {}, Protocol.timeoutFor("get_status"));
      result = statusFromHostPayload(raw);
      if (
        !result.available &&
        result.error &&
        result.error.code === "desktop_not_running" &&
        result.desktop &&
        result.desktop.installed &&
        settings.autoStartDesktop
      ) {
        try {
          const started = await bridge.request(
            "start_desktop",
            {},
            Protocol.timeoutFor("start_desktop")
          );
          result = statusFromHostPayload(started);
        } catch (error) {
          result = unavailableStatus(result.host, result.desktop, errorToObject(error), result.downloads, true);
        }
      }
    } catch (error) {
      const code = error && error.code ? error.code : "";
      const hostConnected = code === "host_error" || code === "invalid_response";
      result = unavailableStatus(null, null, errorToObject(error), null, hostConnected);
    }
    return result;
  })();
  try {
    const result = await statusPromise;
    return rememberStatus(result);
  } finally {
    statusPromise = null;
  }
}

async function startDesktop() {
  await settingsReady;
  let result;
  try {
    const raw = await bridge.request("start_desktop", {}, Protocol.timeoutFor("start_desktop"));
    result = statusFromHostPayload(raw);
  } catch (error) {
    const previous = statusValue;
    result = unavailableStatus(
      previous ? previous.host : null,
      previous ? previous.desktop : null,
      errorToObject(error),
      previous ? previous.downloads : null,
      previous ? previous.hostConnected : false
    );
  }
  return rememberStatus(result);
}

// -------------------------------------------------------------- inspect cache
const inspectCache = new Map();
const inspectInFlight = new Map();

function cacheInspection(key, value) {
  inspectCache.delete(key);
  inspectCache.set(key, { value, expiresAt: Date.now() + INSPECT_CACHE_TTL_MS });
  while (inspectCache.size > INSPECT_CACHE_MAX) {
    const oldest = inspectCache.keys().next().value;
    inspectCache.delete(oldest);
  }
}

async function inspectMedia(rawUrl, force) {
  const detected = Platforms.detectPageUrl(rawUrl);
  if (!detected.supported) {
    const code = detected.reason === "not_media_page" ? "unsupported_page" : "unsupported_platform";
    const error = new Error(detected.message || "This page is not supported by DOWNLY.");
    error.code = code;
    throw error;
  }
  const target = detected.inspectUrl;
  if (!force) {
    const cached = inspectCache.get(target);
    if (cached && cached.expiresAt > Date.now()) {
      return {
        inspection: cached.value,
        target,
        pageType: detected.pageType,
        label: detected.label,
        cached: true,
      };
    }
    if (cached) inspectCache.delete(target);
  }
  let pending = inspectInFlight.get(target);
  if (!pending) {
    pending = (async () => {
      const data = await bridge.request("inspect_media", { url: target }, Protocol.timeoutFor("inspect_media"));
      if (!data || typeof data !== "object" || !Array.isArray(data.formats)) {
        const error = new Error("DOWNLY Desktop returned an invalid media result.");
        error.code = "backend_error";
        throw error;
      }
      return data;
    })();
    inspectInFlight.set(target, pending);
    pending.finally(() => inspectInFlight.delete(target)).catch(() => {});
  }
  const inspection = await pending;
  cacheInspection(target, inspection);
  return { inspection, target, pageType: detected.pageType, label: detected.label, cached: false };
}

// ------------------------------------------------------------- RPC allowlist
const JOB_ID_RE = /^[A-Za-z0-9_-]{8,64}$/;
const TOKEN_RE = /^[A-Za-z0-9_-]{10,4096}\.[A-Za-z0-9_-]{16,2048}$/;
const FORMAT_ID_RE = /^[a-z0-9_]{2,24}$/;
const SUPPORTED_PLATFORM_IDS = ["youtube", "instagram", "facebook", "tiktok", "pinterest"];

function invalidParams(detail) {
  const error = new Error(detail || "Invalid request.");
  error.code = "invalid_params";
  return error;
}

function cleanText(value, maxLength) {
  if (typeof value !== "string") return "";
  return value.replace(/[\u0000-\u001f\u007f]+/g, " ").replace(/\s+/g, " ").trim().slice(0, maxLength);
}

function buildRpcParams(op, raw) {
  const params = raw && typeof raw === "object" ? raw : {};
  switch (op) {
    case "start_download": {
      const token = typeof params.token === "string" ? params.token.trim() : "";
      if (!TOKEN_RE.test(token)) throw invalidParams("Invalid download format token.");
      const clean = { token };
      if (typeof params.format === "string" && FORMAT_ID_RE.test(params.format.trim().toLowerCase())) {
        clean.format = params.format.trim().toLowerCase();
      }
      const formatLabel = cleanText(params.format_label, 80);
      if (formatLabel) clean.format_label = formatLabel;
      const title = cleanText(params.title, 240);
      if (title) clean.title = title;
      if (SUPPORTED_PLATFORM_IDS.includes(params.platform)) clean.platform = params.platform;
      return clean;
    }
    case "get_download_status":
    case "pause_download":
    case "resume_download":
    case "cancel_download":
    case "retry_download":
    case "open_file":
    case "reveal_file": {
      const jobId = typeof params.job_id === "string" ? params.job_id : "";
      if (!JOB_ID_RE.test(jobId)) throw invalidParams("Invalid download job id.");
      return { job_id: jobId };
    }
    case "get_download_history": {
      if (params.limit == null) return {};
      if (!Number.isInteger(params.limit) || params.limit < 1 || params.limit > 50) {
        throw invalidParams("Invalid history limit.");
      }
      return { limit: params.limit };
    }
    case "open_downloads_folder":
      return {};
    default:
      throw invalidParams("Unsupported operation.");
  }
}

const ALLOWED_RPC_OPS = new Set([
  "start_download",
  "get_download_status",
  "pause_download",
  "resume_download",
  "cancel_download",
  "retry_download",
  "get_download_history",
  "open_file",
  "reveal_file",
  "open_downloads_folder",
]);

async function handleRpc(payload) {
  const op = payload && typeof payload.op === "string" ? payload.op : "";
  if (!ALLOWED_RPC_OPS.has(op)) {
    const error = new Error("Unsupported operation.");
    error.code = "invalid_params";
    throw error;
  }
  const params = buildRpcParams(op, payload.params);
  try {
    return await bridge.request(op, params, Protocol.timeoutFor(op));
  } catch (error) {
    const code = error && error.code;
    if (op === "start_download" && (code === "invalid_download_token" || code === "download_token_expired")) {
      // The engine restarted or the token aged out: cached inspection results
      // hold tokens signed by the previous engine instance and must not be reused.
      inspectCache.clear();
    }
    if (
      code === "desktop_unreachable" ||
      code === "desktop_timeout" ||
      code === "desktop_not_running" ||
      code === "desktop_start_failed" ||
      code === "desktop_not_installed" ||
      code === "native_host_disconnected" ||
      code === "native_timeout" ||
      code === "native_host_missing" ||
      code === "native_host_forbidden"
    ) {
      statusAt = 0;
    }
    throw error;
  }
}

// ------------------------------------------------------------- message router
async function handleMessage(message, sender) {
  switch (message.type) {
    case "downly:status": {
      const tabId = sender && sender.tab && Number.isInteger(sender.tab.id) ? sender.tab.id : null;
      if (tabId != null) {
        if (statusSubscribers.size >= MAX_STATUS_SUBSCRIBERS) statusSubscribers.clear();
        statusSubscribers.add(tabId);
      }
      const status = await refreshStatus(Boolean(message.force));
      return { ok: true, status };
    }
    case "downly:start-desktop": {
      const status = await startDesktop();
      return { ok: true, status };
    }
    case "downly:inspect": {
      const result = await inspectMedia(message.url, Boolean(message.force));
      return { ok: true, ...result };
    }
    case "downly:rpc": {
      const data = await handleRpc(message);
      return { ok: true, data };
    }
    default: {
      const error = new Error("Unknown request.");
      error.code = "unknown_message";
      throw error;
    }
  }
}

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (!message || typeof message !== "object" || typeof message.type !== "string" || !message.type.startsWith("downly:")) {
    return false;
  }
  handleMessage(message, sender)
    .then((response) => sendResponse(response))
    .catch((error) => sendResponse({ ok: false, error: errorToObject(error) }));
  return true;
});

chrome.runtime.onInstalled.addListener(() => {
  loadSettings().catch(() => {});
  inspectCache.clear();
});
