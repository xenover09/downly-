#!/usr/bin/env node
/* Live browser smoke tests for the DOWNLY MV3 extension.
 *
 * Prerequisites:
 *   - Chrome/Edge/Chromium started with --remote-debugging-port=<port>,
 *     the unpacked extension loaded (--load-extension / --disable-extensions-except),
 *     and the native messaging host registered for that browser profile.
 *   - DOWNLY Desktop installed locally (the extension/host auto-starts it).
 *
 * Usage:
 *   node browser-extension/tests/e2e/live-browser.mjs --port 9339 \
 *        --scenario inspect --url "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
 *
 * Scenarios: inspect, download, spa, unsupported, fullscreen, ui
 * Output: human readable log + a final line "E2E_RESULT <json>" (also written
 *         to --report <file> when provided). Exit code 0 only when checks pass.
 */
import fs from "node:fs";
import crypto from "node:crypto";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { listTargets, newPage, closePage, CDP, evaluate, sleep, waitFor } from "./cdp.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const argv = process.argv.slice(2);

function flag(name) {
  return argv.includes(`--${name}`);
}
function opt(name, fallback) {
  const idx = argv.indexOf(`--${name}`);
  if (idx >= 0 && idx + 1 < argv.length) return argv[idx + 1];
  const pref = `--${name}=`;
  const hit = argv.find((a) => a.startsWith(pref));
  if (hit) return hit.slice(pref.length);
  return process.env[name.toUpperCase().replace(/-/g, "_")] ?? fallback;
}

const PORT = Number(opt("port", "9339"));
const SCENARIO = opt("scenario", "inspect");
const URL_ARG = opt("url", "");
const TIMEOUT_MS = Number(opt("timeout", "270000"));
const PAGE_READY_TIMEOUT_MS = Number(opt("page-timeout", "120000"));
const EXPECT = opt("expect", "any");
const REPORT = opt("report", "");
const errors = [];

function log(...args) {
  console.log(...args);
}

function assert(condition, message) {
  if (!condition) throw new Error(message);
}

function findPageTarget(targets, predicate) {
  return targets.find((t) => t.type === "page" && predicate(t));
}

// Keep test pages quiet: never start media playback (even muted autoplay on
// YouTube) and pause anything that tries to play. Playback is not needed to
// exercise the extension, and surprise video/audio is undesirable during tests.
const NO_MEDIA_PLAYBACK = `(() => {
  try {
    const proto = HTMLMediaElement.prototype;
    if (!proto.__downlyNoPlay) {
      Object.defineProperty(proto, "__downlyNoPlay", { value: true, configurable: true });
      proto.play = function () {
        try { this.muted = true; this.pause(); } catch (_error) {}
        return Promise.resolve();
      };
      document.addEventListener("play", (event) => {
        const el = event.target;
        if (el && typeof el.pause === "function") {
          try { el.muted = true; el.pause(); } catch (_error) {}
        }
      }, true);
    }
    document.querySelectorAll("video,audio").forEach((el) => {
      try { el.autoplay = false; el.muted = true; el.pause(); } catch (_error) {}
    });
  } catch (_error) {}
})();`;

async function installNoPlayback(cdp) {
  try {
    await cdp.send("Page.addScriptToEvaluateOnNewDocument", { source: NO_MEDIA_PLAYBACK });
  } catch {
    /* older browsers: the evaluate below still runs on the current page */
  }
  try {
    await evaluate(cdp, NO_MEDIA_PLAYBACK, { awaitPromise: false });
  } catch {
    /* about:blank or restricted targets */
  }
}

async function openTarget(reuse) {
  if (reuse) {
    const targets = await listTargets(PORT);
    const existing = findPageTarget(
      targets,
      (t) => !t.url.startsWith("chrome-extension://") && t.url !== "about:blank" && !t.url.startsWith("devtools://")
    );
    if (!existing) throw new Error("No existing page target to reuse");
    const cdp = await CDP.connect(existing.webSocketDebuggerUrl);
    await cdp.send("Runtime.enable");
    await cdp.send("Page.enable");
    await installNoPlayback(cdp);
    return { target: existing, cdp, owned: false };
  }
  const target = await newPage(PORT, "about:blank");
  const cdp = await CDP.connect(target.webSocketDebuggerUrl);
  await cdp.send("Runtime.enable");
  await cdp.send("Page.enable");
  await cdp.send("Log.enable");
  await installNoPlayback(cdp);
  cdp.on("Runtime.exceptionThrown", (p) => {
    const desc = p.exceptionDetails.exception?.description || p.exceptionDetails.text;
    const source = p.exceptionDetails.url || "";
    errors.push(`EXCEPTION ${source}: ${desc}`);
  });
  cdp.on("Log.entryAdded", (p) => {
    // Console errors from platform pages are noisy (ads, DRM, network); keep
    // them for diagnostics but only extension-related exceptions fail a run.
    if (p.entry.level === "error") errors.push(`console.error[${p.entry.source}] ${p.entry.url || ""}: ${p.entry.text.slice(0, 200)}`);
  });
  return { target, cdp, owned: true };
}

const ROOT_SNAP = `(() => {
  const roots = Array.from(document.querySelectorAll("#downly-extension-root"));
  const root = roots[0];
  const sr = root && root.shadowRoot;
  const fab = sr && sr.querySelector(".dl-fab");
  const panel = sr && sr.querySelector(".dl-panel");
  const layer = sr && sr.querySelector(".dl-layer");
  const fr = fab ? fab.getBoundingClientRect() : null;
  const pr = panel ? panel.getBoundingClientRect() : null;
  const thumb = sr ? sr.querySelector(".dl-thumb-img") : null;
  return {
    url: location.href,
    title: document.title,
    readyState: document.readyState,
    rootCount: roots.length,
    hasFab: Boolean(fab),
    fab: fr ? { x: Math.round(fr.x), y: Math.round(fr.y), w: Math.round(fr.width), h: Math.round(fr.height) } : null,
    fabLabel: fab ? fab.getAttribute("aria-label") : null,
    layerClass: layer ? layer.className : null,
    panelHidden: panel ? panel.hidden : null,
    panelRect: pr ? { x: Math.round(pr.x), y: Math.round(pr.y), w: Math.round(pr.width), h: Math.round(pr.height) } : null,
    viewport: { w: innerWidth, h: innerHeight },
    text: panel ? panel.innerText.replace(/\\s+/g, " ").trim() : "",
    selects: sr ? Array.from(sr.querySelectorAll("select.dl-select")).map((s) => ({
      value: s.value,
      options: Array.from(s.options).map((o) => ({ v: o.value, t: o.textContent, disabled: o.disabled, selected: o.selected })),
    })) : [],
    buttons: panel ? Array.from(panel.querySelectorAll("button")).map((b) => ({
      cls: b.className.replace(/\\s+/g, " "), text: b.textContent.trim().slice(0, 80), disabled: b.disabled,
    })) : [],
    thumb: thumb ? { src: thumb.src.slice(0, 160), complete: thumb.complete, nw: thumb.naturalWidth, nh: thumb.naturalHeight } : null,
    errorBox: sr && sr.querySelector(".dl-error-box") ? sr.querySelector(".dl-error-box").innerText.replace(/\\s+/g, " ").trim().slice(0, 400) : "",
    formatNote: sr && sr.querySelector(".dl-format-note") ? sr.querySelector(".dl-format-note").textContent.trim() : "",
  };
})()`;

async function rootSnapshot(cdp) {
  return evaluate(cdp, ROOT_SNAP);
}

async function waitForFab(cdp, timeout = PAGE_READY_TIMEOUT_MS) {
  return waitFor(
    async () => {
      const s = await rootSnapshot(cdp);
      return s.hasFab && s.fab && s.fab.w > 0 && s.fab.h > 0 ? s : null;
    },
    { timeout, interval: 1000, label: "floating DOWNLY button" }
  );
}

async function clickFab(cdp) {
  const clicked = await evaluate(cdp, `(() => {
    const root = document.getElementById("downly-extension-root");
    const sr = root && root.shadowRoot;
    const fab = sr && sr.querySelector(".dl-fab");
    if (!fab) return false;
    fab.click();
    return true;
  })()`);
  assert(clicked, "Could not click the floating button");
}

async function waitForPanelSettled(cdp, timeout = TIMEOUT_MS) {
  const loadingRe = /Reading media details|Asking your local DOWNLY engine|Starting…|Checking…/;
  let stable = 0;
  let last = "";
  const started = Date.now();
  while (Date.now() - started < timeout) {
    await sleep(1200);
    let s;
    try {
      s = await rootSnapshot(cdp);
    } catch {
      continue;
    }
    if (!s.hasFab || s.panelHidden || !s.text) continue;
    if (loadingRe.test(s.text)) {
      stable = 0;
      last = s.text;
      continue;
    }
    if (s.text === last) stable += 1;
    else {
      stable = 1;
      last = s.text;
    }
    if (stable >= 2) return s;
  }
  throw new Error(`Panel did not settle within ${timeout}ms (last="${String(last).slice(0, 160)}")`);
}

function inspectVerdict(s) {
  const formats = s.selects[0] ? s.selects[0].options : [];
  const loaded = formats.length > 0 && Boolean(s.thumb);
  const errored = Boolean(s.errorBox) || /Couldn't read this media/i.test(s.text);
  return { formats, loaded, errored };
}

async function navigate(cdp, url) {
  log(`navigating -> ${url}`);
  await cdp.send("Page.navigate", { url });
}

async function scenarioInspect(cdp) {
  assert(URL_ARG, "--url is required");
  await navigate(cdp, URL_ARG);
  await waitForFab(cdp);
  await clickFab(cdp);
  const s = await waitForPanelSettled(cdp);
  const { formats, loaded, errored } = inspectVerdict(s);
  const thumbOk = Boolean(s.thumb && s.thumb.complete && s.thumb.nw > 0);
  let ok;
  if (EXPECT === "loaded") ok = loaded && thumbOk;
  else if (EXPECT === "error") ok = errored;
  else ok = loaded || errored;
  ok = ok && s.rootCount === 1;
  log("panel text:", s.text);
  if (formats.length) log("formats:", formats.map((o) => `${o.disabled ? "[x]" : ""}${o.v} :: ${o.t}`).join(" | "));
  if (s.errorBox) log("error box:", s.errorBox);
  return {
    ok, outcome: loaded ? "loaded" : errored ? "error" : "unknown", thumbOk,
    formats, buttons: s.buttons, text: s.text, thumb: s.thumb, rect: s.panelRect, fab: s.fab, rootCount: s.rootCount,
  };
}

async function scenarioDownload(cdp, target) {
  const reuse = flag("reuse");
  let before = await rootSnapshot(cdp);
  if (!reuse) {
    assert(URL_ARG, "--url is required unless --reuse is set");
    await navigate(cdp, URL_ARG);
    await waitForFab(cdp);
    await clickFab(cdp);
    before = await waitForPanelSettled(cdp);
  }
  if (!before.selects.length) {
    throw new Error(`No format selector visible (panel text: ${before.text.slice(0, 200)})`);
  }
  const formatWanted = opt("format", "");
  if (formatWanted) {
    const changed = await evaluate(cdp, `(() => {
      const sr = document.getElementById("downly-extension-root").shadowRoot;
      const sel = sr.querySelector("select.dl-select");
      const want = ${JSON.stringify(formatWanted)};
      const option = Array.from(sel.options).find((o) => o.value === want);
      if (!option) return { ok: false, why: "missing option", options: Array.from(sel.options).map((o) => o.value) };
      if (option.disabled) return { ok: false, why: "option disabled" };
      sel.value = want;
      sel.dispatchEvent(new Event("change", { bubbles: true }));
      const note = sr.querySelector(".dl-format-note");
      return { ok: true, value: sel.value, note: note ? note.textContent.trim() : "" };
    })()`);
    log("select format:", JSON.stringify(changed));
    assert(changed.ok, `Could not select format: ${JSON.stringify(changed)}`);
  }
  const clicked = await evaluate(cdp, `(() => {
    const sr = document.getElementById("downly-extension-root").shadowRoot;
    const panel = sr.querySelector(".dl-panel");
    const btn = Array.from(panel.querySelectorAll("button")).find((b) => b.textContent.trim() === "Download");
    if (!btn) return { ok: false, buttons: Array.from(panel.querySelectorAll("button")).map((b) => b.textContent.trim()) };
    if (btn.disabled) return { ok: false, why: "disabled" };
    btn.click();
    return { ok: true };
  })()`);
  log("click Download:", JSON.stringify(clicked));
  assert(clicked.ok, `Download button unavailable: ${JSON.stringify(clicked)}`);

  const JOB_SNAP = `(() => {
    const sr = document.getElementById("downly-extension-root").shadowRoot;
    const panel = sr.querySelector(".dl-panel");
    const pill = sr.querySelector(".dl-status-pill");
    const progress = sr.querySelector(".dl-progress");
    const detail = sr.querySelector(".dl-detail");
    const statusText = sr.querySelector(".dl-status-text");
    const savedFile = sr.querySelector(".dl-saved-file");
    const errBox = sr.querySelector(".dl-error-box");
    const banner = sr.querySelector(".dl-banner");
    return {
      status: pill ? pill.getAttribute("data-status") : null,
      pillText: pill ? pill.textContent.trim() : "",
      percent: progress ? progress.getAttribute("aria-valuenow") : null,
      detail: detail ? detail.textContent.trim() : "",
      statusText: statusText ? statusText.textContent.trim() : "",
      savedFile: savedFile ? savedFile.textContent.trim() : "",
      errText: errBox ? errBox.innerText.replace(/\\s+/g, " ").trim().slice(0, 300) : "",
      banner: banner ? banner.innerText.replace(/\\s+/g, " ").trim().slice(0, 300) : "",
      buttons: Array.from(panel.querySelectorAll("button")).map((b) => b.textContent.trim() + (b.disabled ? "[D]" : "")),
      text: panel.innerText.replace(/\\s+/g, " ").trim(),
    };
  })()`;

  // Allow time for an expired-token refresh (fresh inspection) before the job starts.
  await waitFor(async () => Boolean((await evaluate(cdp, JOB_SNAP)).status), { timeout: 90000, interval: 500, label: "job status pill" });
  const transitions = [];
  const progressSamples = [];
  let lastSig = "";
  let final = null;
  const started = Date.now();
  while (Date.now() - started < TIMEOUT_MS) {
    await sleep(700);
    const s = await evaluate(cdp, JOB_SNAP);
    const sig = JSON.stringify([s.status, s.percent, s.detail, s.statusText, s.savedFile, s.errText, s.banner, s.buttons]);
    if (sig !== lastSig) {
      const el = ((Date.now() - started) / 1000).toFixed(1);
      log(`t+${el}s ${s.status} ${s.percent}% | ${s.pillText} | ${s.detail} | ${s.statusText} | saved="${s.savedFile}" | err="${s.errText}" | buttons=${s.buttons.join(",")}`);
      transitions.push({ t: el, status: s.status, percent: s.percent, detail: s.detail });
      if (s.status === "running" && s.detail && /\/s|KB|MB|GB/.test(s.detail)) progressSamples.push(s.detail);
      lastSig = sig;
    }
    if (s.status === "completed" || s.status === "failed" || s.status === "cancelled") {
      if (s.status === "completed" && !s.savedFile && Date.now() - started < TIMEOUT_MS) continue;
      final = s;
      break;
    }
  }
  if (!final) {
    const s = await evaluate(cdp, JOB_SNAP);
    final = s;
  }
  const expectStatus = opt("expect-status", "completed");
  const ok = final.status === expectStatus && (expectStatus !== "completed" || Boolean(final.savedFile));
  const result = {
    ok, status: final.status, percent: final.percent, savedFile: final.savedFile, errText: final.errText,
    banner: final.banner, buttons: final.buttons, text: final.text, format: formatWanted || "default",
    transitions: transitions.slice(0, 60), progressSamples: progressSamples.slice(0, 12),
  };

  if (final.status === "completed" && final.savedFile && (flag("recent") || flag("click-open-file") || flag("click-show-folder") || flag("click-downloads-folder"))) {
    const RECENT_SNAP = `(() => {
      const sr = document.getElementById("downly-extension-root").shadowRoot;
      const panel = sr.querySelector(".dl-panel");
      const items = Array.from(sr.querySelectorAll(".dl-history-item")).map((row) => ({
        title: row.querySelector(".dl-history-title") ? row.querySelector(".dl-history-title").textContent.trim() : "",
        meta: row.querySelector(".dl-history-meta") ? row.querySelector(".dl-history-meta").textContent.trim() : "",
        status: row.querySelector(".dl-history-status") ? row.querySelector(".dl-history-status").textContent.trim() : "",
        buttons: Array.from(row.querySelectorAll("button")).map((b) => b.textContent.trim() + (b.disabled ? "[D]" : "")),
      }));
      const footBtn = Array.from(panel.querySelectorAll("button")).find((b) => /Open downloads folder/.test(b.textContent));
      const banner = sr.querySelector(".dl-banner");
      return {
        activeTab: (Array.from(sr.querySelectorAll(".dl-tab--active")).map((t) => t.textContent.trim())[0]) || "",
        items,
        footBtn: footBtn ? footBtn.textContent.trim() + (footBtn.disabled ? "[D]" : "") : "",
        error: banner ? banner.innerText.replace(/\\s+/g, " ").trim().slice(0, 300) : "",
        text: panel.innerText.replace(/\\s+/g, " ").trim(),
      };
    })()`;
    await evaluate(cdp, `(() => {
      const sr = document.getElementById("downly-extension-root").shadowRoot;
      const tab = Array.from(sr.querySelectorAll(".dl-tab")).find((t) => t.textContent.trim() === "Recent");
      if (tab) tab.click();
    })()`);
    const recent = await waitFor(
      async () => {
        const r = await evaluate(cdp, RECENT_SNAP);
        return r.activeTab === "Recent" && r.items.length > 0 ? r : null;
      },
      { timeout: 25000, interval: 700, label: "recent downloads list" }
    );
    result.recent = recent;

    async function clickInRecent(labelText, scopeSelector) {
      const clicked = await evaluate(cdp, `(() => {
        const sr = document.getElementById("downly-extension-root").shadowRoot;
        const scope = ${JSON.stringify(scopeSelector)} ? sr.querySelector(${JSON.stringify(scopeSelector)}) : sr;
        if (!scope) return { ok: false, why: "scope missing" };
        const btn = Array.from(scope.querySelectorAll("button")).find((b) => b.textContent.trim() === ${JSON.stringify(labelText)});
        if (!btn) return { ok: false, buttons: Array.from(scope.querySelectorAll("button")).map((b) => b.textContent.trim()) };
        if (btn.disabled) return { ok: false, why: "disabled" };
        btn.click();
        return { ok: true };
      })()`);
      if (!clicked.ok) return { clicked, error: "" };
      await sleep(800);
      // Wait until any pending label ("Opening...") disappears.
      const settled = await waitFor(
        async () => {
          const r = await evaluate(cdp, RECENT_SNAP);
          const pending = r.text.includes("Opening...") || r.text.includes("Opening…");
          return !pending ? r : null;
        },
        { timeout: 20000, interval: 500, label: `recent action ${labelText}` }
      ).catch(async () => evaluate(cdp, RECENT_SNAP));
      return { clicked, error: settled.error || "", statusLine: settled.items.map((i) => i.status).join(" | ") };
    }

    if (flag("click-open-file")) {
      result.clickOpenFile = await clickInRecent("Open file", ".dl-history-item");
      log("recent Open file:", JSON.stringify(result.clickOpenFile));
    }
    if (flag("click-show-folder")) {
      result.clickShowFolder = await clickInRecent("Show in folder", ".dl-history-item");
      log("recent Show in folder:", JSON.stringify(result.clickShowFolder));
    }
    if (flag("click-downloads-folder")) {
      result.clickDownloadsFolder = await clickInRecent("Open downloads folder", null);
      log("recent Open downloads folder:", JSON.stringify(result.clickDownloadsFolder));
    }
  }
  return result;
}

async function scenarioSpa(cdp) {
  const nextUrl = opt("next-url", "");
  const unsupportedUrl = opt("unsupported-url", "");
  assert(URL_ARG && nextUrl && unsupportedUrl, "--url, --next-url and --unsupported-url are required");
  await navigate(cdp, URL_ARG);
  const start = await waitForFab(cdp);
  assert(start.rootCount === 1, "expected exactly one host at start");
  const push = async (url) => {
    await evaluate(
      cdp,
      `(() => {
        history.pushState({}, "", ${JSON.stringify(url)});
        window.dispatchEvent(new Event("yt-navigate-finish"));
        window.dispatchEvent(new Event("popstate"));
        return location.href;
      })()`
    );
  };
  await push(nextUrl);
  const afterNext = await waitFor(
    async () => {
      const s = await rootSnapshot(cdp);
      return s.hasFab && s.rootCount === 1 ? s : null;
    },
    { timeout: 20000, interval: 700, label: "fab after SPA URL change" }
  );
  const dupAfterNext = await evaluate(cdp, `document.querySelectorAll("#downly-extension-root").length`);
  await push(unsupportedUrl);
  await waitFor(
    async () => (await evaluate(cdp, `document.querySelectorAll("#downly-extension-root").length`)) === 0,
    { timeout: 8000, interval: 400, label: "root removal on unsupported SPA page" }
  );
  const onUnsupported = await evaluate(cdp, `({ url: location.href, rootCount: document.querySelectorAll("#downly-extension-root").length })`);
  await push(URL_ARG);
  const afterReturn = await waitFor(
    async () => {
      const s = await rootSnapshot(cdp);
      return s.hasFab && s.rootCount === 1 ? s : null;
    },
    { timeout: 20000, interval: 700, label: "fab after returning to supported SPA URL" }
  );
  const ok = afterNext.rootCount === 1 && dupAfterNext === 1 && onUnsupported.rootCount === 0 && afterReturn.rootCount === 1;
  return {
    ok,
    startFab: start.fab,
    afterNext: { url: afterNext.url, rootCount: afterNext.rootCount, layerClass: afterNext.layerClass, fab: afterNext.fab },
    onUnsupported,
    afterReturn: { url: afterReturn.url, rootCount: afterReturn.rootCount, layerClass: afterReturn.layerClass, fab: afterReturn.fab },
  };
}

async function scenarioUnsupported(cdp) {
  assert(URL_ARG, "--url is required");
  await navigate(cdp, URL_ARG);
  await sleep(5000);
  const snap = await evaluate(cdp, `({
    url: location.href,
    title: document.title,
    readyState: document.readyState,
    rootCount: document.querySelectorAll("#downly-extension-root").length,
    hasShadowHost: Boolean(document.querySelector("#downly-extension-root")),
  })`);
  const ok = snap.rootCount === 0 && snap.hasShadowHost === false;
  return { ok, ...snap };
}

async function scenarioFullscreen(cdp) {
  assert(URL_ARG, "--url is required");
  await navigate(cdp, URL_ARG);
  await waitForFab(cdp);
  await clickFab(cdp);
  await sleep(1200);
  // Fullscreen requests are only granted to a focused, active page. Headless
  // targets are never the OS foreground window, so ask Chrome to emulate
  // focus for this target before requesting fullscreen.
  try {
    await cdp.send("Page.bringToFront");
  } catch (_error) {
    /* not fatal */
  }
  try {
    await cdp.send("Emulation.setFocusEmulationEnabled", { enabled: true });
  } catch (_error) {
    /* older browsers may not support focus emulation */
  }
  const entered = await evaluate(cdp, `(async () => {
    const el = document.querySelector("#movie_player") || document.querySelector(".html5-video-player");
    if (!el) return { ok: false, why: "no player container found" };
    try {
      await el.requestFullscreen();
    } catch (err) {
      return { ok: false, why: "requestFullscreen rejected: " + String(err && err.message || err) };
    }
    await new Promise((r) => setTimeout(r, 900));
    const root = document.getElementById("downly-extension-root");
    const sr = root && root.shadowRoot;
    const fab = sr && sr.querySelector(".dl-fab");
    const panel = sr && sr.querySelector(".dl-panel");
    const layer = sr && sr.querySelector(".dl-layer");
    const fr = fab ? fab.getBoundingClientRect() : null;
    const pr = panel ? panel.getBoundingClientRect() : null;
    const fs = document.fullscreenElement;
    return {
      ok: true,
      fsTag: fs ? fs.tagName : null,
      fsId: fs ? fs.id : null,
      fsClass: fs ? String(fs.className).slice(0, 100) : null,
      rootCount: document.querySelectorAll("#downly-extension-root").length,
      parentIsFullscreen: Boolean(root && fs && root.parentElement === fs),
      parentTag: root && root.parentElement ? root.parentElement.tagName : null,
      parentId: root && root.parentElement ? root.parentElement.id : null,
      layerClass: layer ? layer.className : null,
      fab: fr ? { x: Math.round(fr.x), y: Math.round(fr.y), w: Math.round(fr.width), h: Math.round(fr.height) } : null,
      panelHidden: panel ? panel.hidden : null,
      panel: pr ? { w: Math.round(pr.width), h: Math.round(pr.height), x: Math.round(pr.x), y: Math.round(pr.y) } : null,
    };
  })()`);
  let exited = null;
  if (entered.ok) {
    exited = await evaluate(cdp, `(async () => {
      if (document.fullscreenElement) document.exitFullscreen();
      await new Promise((r) => setTimeout(r, 800));
      const root = document.getElementById("downly-extension-root");
      const sr = root && root.shadowRoot;
      const fab = sr && sr.querySelector(".dl-fab");
      const fr = fab ? fab.getBoundingClientRect() : null;
      return {
        fullscreenElement: Boolean(document.fullscreenElement),
        rootCount: document.querySelectorAll("#downly-extension-root").length,
        parentIsDocumentElement: Boolean(root && root.parentElement === document.documentElement),
        parentTag: root && root.parentElement ? root.parentElement.tagName : null,
        fab: fr ? { w: Math.round(fr.width), h: Math.round(fr.height) } : null,
      };
    })()`);
  }
  const inFull = Boolean(
    entered.ok && entered.parentIsFullscreen && entered.rootCount === 1 && entered.fab && entered.fab.w > 0 &&
      entered.fab.h > 0 && entered.panelHidden === false && entered.panel && entered.panel.w > 0
  );
  const outFull = Boolean(exited && exited.parentIsDocumentElement && exited.rootCount === 1 && exited.fab && exited.fab.w > 0);
  return { ok: inFull && outFull, entered, exited };
}

function extensionIdFromManifest() {
  const manifest = JSON.parse(fs.readFileSync(path.join(__dirname, "..", "..", "manifest.json"), "utf8"));
  const digest = crypto.createHash("sha256").update(Buffer.from(manifest.key, "base64")).digest("hex").slice(0, 32);
  return [...digest].map((c) => String.fromCharCode(97 + parseInt(c, 16))).join("");
}

async function scenarioUi(cdp, target) {
  assert(URL_ARG, "--url is required (a supported YouTube page)");
  const extensionId = opt("extension-id", extensionIdFromManifest());
  const isChromePage = (u) => u.startsWith("chrome-extension://");
  const remote = (page) => CDP.connect(page.webSocketDebuggerUrl);

  // Tab A: supported YouTube page so live settings changes are observed.
  await navigate(cdp, URL_ARG);
  const initial = await waitForFab(cdp);

  // Tab B: the real settings page.
  const settingsTarget = await newPage(PORT, "about:blank");
  const settingsCdp = await remote(settingsTarget);
  await settingsCdp.send("Runtime.enable");
  await settingsCdp.send("Page.enable");
  const settingsErrors = [];
  settingsCdp.on("Runtime.exceptionThrown", (p) =>
    settingsErrors.push(String(p.exceptionDetails.exception?.description || p.exceptionDetails.text))
  );
  const settingsUrl = `chrome-extension://${extensionId}/settings/settings.html`;
  log("settings page ->", settingsUrl);
  await settingsCdp.send("Page.navigate", { url: settingsUrl });
  const settingsInfo = await waitFor(
    async () => {
      const s = await evaluate(settingsCdp, `(() => {
        const pill = document.getElementById("enginePill");
        if (!pill) return null;
        const state = pill.getAttribute("data-state") || "";
        return {
          ready: state !== "checking" || document.readyState === "complete",
          state,
          pill: pill.textContent.trim(),
          title: (document.getElementById("engineTitle") || {}).textContent || "",
          detail: (document.getElementById("engineDetail") || {}).textContent || "",
          version: (document.getElementById("versionLabel") || {}).textContent || "",
          floating: (document.getElementById("floatingToggle") || {}).checked,
          position: (document.getElementById("positionSelect") || {}).value,
          autoStart: (document.getElementById("autoStartToggle") || {}).checked,
          positions: Array.from((document.getElementById("positionSelect") || { options: [] }).options).map((o) => o.value),
          savedNote: (document.getElementById("savedNote") || {}).textContent || "",
          url: location.href,
        };
      })()`);
      return s && s.state !== "checking" && s.state !== "" ? s : null;
    },
    { timeout: 30000, interval: 600, label: "settings page engine status" }
  );

  async function changeSetting(expr) {
    return evaluate(settingsCdp, `(() => { ${expr}; return true; })()`);
  }
  async function getStoredSettings() {
    return evaluate(
      settingsCdp,
      `new Promise((resolve) => chrome.storage.local.get("settings", (items) => resolve(items.settings || null)))`
    );
  }
  async function waitSavedNote() {
    await waitFor(
      async () => ((await evaluate(settingsCdp, `(document.getElementById("savedNote") || {}).textContent || ""`)) || "").length > 0,
      { timeout: 6000, interval: 250, label: "settings saved note" }
    );
  }

  // Change position via the real settings controls and observe live update on Tab A.
  await changeSetting(`const sel = document.getElementById("positionSelect"); sel.value = "bottom-left"; sel.dispatchEvent(new Event("change", { bubbles: true }));`);
  await waitSavedNote();
  const storedBottomLeft = await getStoredSettings();
  const liveBottomLeft = await waitFor(
    async () => {
      const s = await rootSnapshot(cdp);
      return s.hasFab && /dl-pos-bottom-left/.test(s.layerClass || "") && s.fab && s.fab.x < 250 && s.fab.y > s.viewport.h - 300 ? s : null;
    },
    { timeout: 10000, interval: 400, label: "fab moved to bottom-left after settings change" }
  ).catch(async () => rootSnapshot(cdp));

  // Toggle floating button off, observe host removal, then on again.
  await changeSetting(`const t = document.getElementById("floatingToggle"); if (t.checked) t.click();`);
  const removed = await waitFor(
    async () => (await evaluate(cdp, `document.querySelectorAll("#downly-extension-root").length`)) === 0,
    { timeout: 8000, interval: 400, label: "host removal when floating button disabled" }
  ).then(() => true).catch(() => false);
  await changeSetting(`const t = document.getElementById("floatingToggle"); if (!t.checked) t.click();`);
  const remounted = await waitForFab(cdp, 15000).then((s) => ({ ok: true, fab: s.fab, layerClass: s.layerClass })).catch((e) => ({ ok: false, why: e.message }));

  // Restore default look while YouTube tab is still live.
  await changeSetting(`const sel = document.getElementById("positionSelect"); sel.value = "top-right"; sel.dispatchEvent(new Event("change", { bubbles: true }));`);
  await sleep(1200);
  const liveTopRight = await rootSnapshot(cdp);
  const storedFinal = await getStoredSettings();

  // Reuse Tab B for the popup page (loaded as a normal tab, so its "current page" is the extension page itself).
  const popupUrl = `chrome-extension://${extensionId}/popup/popup.html`;
  log("popup page ->", popupUrl);
  await settingsCdp.send("Page.navigate", { url: popupUrl });
  const popupInfo = await waitFor(
    async () => {
      const s = await evaluate(settingsCdp, `(() => {
        const pill = document.getElementById("enginePill");
        if (!pill) return null;
        return {
          ready: true,
          state: pill.getAttribute("data-state") || "",
          pill: pill.textContent.trim(),
          engineTitle: (document.getElementById("engineTitle") || {}).textContent || "",
          engineDetail: (document.getElementById("engineDetail") || {}).textContent || "",
          pageTitle: (document.getElementById("pageTitle") || {}).textContent || "",
          pageDetail: (document.getElementById("pageDetail") || {}).textContent || "",
          recentText: ((document.getElementById("recentList") || {}).innerText || "").replace(/\\s+/g, " ").trim().slice(0, 400),
          version: (document.getElementById("versionLabel") || {}).textContent || "",
          url: location.href,
        };
      })()`);
      return s && s.state && s.state !== "checking" ? s : null;
    },
    { timeout: 25000, interval: 600, label: "popup page engine status" }
  );

  const ok =
    settingsInfo.state === "ok" &&
    storedBottomLeft && storedBottomLeft.buttonPosition === "bottom-left" &&
    Boolean(liveBottomLeft.fab && /dl-pos-bottom-left/.test(liveBottomLeft.layerClass || "")) &&
    removed === true && remounted.ok === true &&
    storedFinal && storedFinal.buttonPosition === "top-right" && storedFinal.floatingButtonEnabled === true &&
    /dl-pos-top-right/.test(liveTopRight.layerClass || "") &&
    popupInfo.state === "ok" && settingsErrors.length === 0;

  return {
    ok, extensionId, settingsUrl, popupUrl, settingsInfo, storedBottomLeft, storedFinal,
    liveBottomLeft: { layerClass: liveBottomLeft.layerClass, fab: liveBottomLeft.fab, viewport: liveBottomLeft.viewport },
    removed, remounted, liveTopRight: { layerClass: liveTopRight.layerClass, fab: liveTopRight.fab },
    popupInfo, settingsErrors,
  };
}

async function main() {
  log(`scenario=${SCENARIO} port=${PORT} at ${new Date().toISOString()}`);
  if (SCENARIO === "ui") {
    const opened = await openTarget(false);
    try {
      const result = await scenarioUi(opened.cdp, opened.target);
      return decorate(result);
    } finally {
      await closePage(PORT, opened.target.id);
      opened.cdp.close();
    }
  }
  const reuse = flag("reuse");
  const opened = await openTarget(reuse);
  let result;
  try {
    if (SCENARIO === "inspect") result = await scenarioInspect(opened.cdp);
    else if (SCENARIO === "download") result = await scenarioDownload(opened.cdp, opened.target);
    else if (SCENARIO === "spa") result = await scenarioSpa(opened.cdp);
    else if (SCENARIO === "unsupported") result = await scenarioUnsupported(opened.cdp);
    else if (SCENARIO === "fullscreen") result = await scenarioFullscreen(opened.cdp);
    else throw new Error(`Unknown scenario: ${SCENARIO}`);
  } catch (err) {
    result = { ok: false, fatal: String(err && err.stack ? err.stack : err) };
  } finally {
    if (!reuse) {
      // --keep-open leaves the page (panel and formats) alive for a follow-up
      // --reuse run, e.g. testing token refresh after a desktop restart.
      if (opened.owned && !flag("keep-open")) await closePage(PORT, opened.target.id);
      opened.cdp.close();
    }
  }
  return decorate(result);
}

function decorate(result) {
  const decorated = {
    ...result,
    scenario: SCENARIO,
    url: URL_ARG || null,
    timestamp: new Date().toISOString(),
    pageErrors: errors.slice(-10),
  };
  const extensionErrors = errors.filter((e) => e.startsWith("EXCEPTION") && /chrome-extension|downly|content-script/i.test(e));
  decorated.extensionErrors = extensionErrors;
  decorated.ok = Boolean(decorated.ok) && extensionErrors.length === 0;
  if (!decorated.ok && extensionErrors.length && !decorated.fatal) decorated.failedBecause = "extension exception logged";
  log(`\nE2E_RESULT ${JSON.stringify(decorated)}`);
  if (REPORT) {
    fs.mkdirSync(path.dirname(path.resolve(REPORT)), { recursive: true });
    fs.writeFileSync(REPORT, JSON.stringify(decorated, null, 2));
    log(`report written: ${path.resolve(REPORT)}`);
  }
  return decorated;
}

const result = await main();
process.exit(result.ok ? 0 : 1);
