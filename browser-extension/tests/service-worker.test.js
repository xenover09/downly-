"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const { loadServiceWorker, hostFromTable } = require("./helpers.js");

const HOST = { name: "com.downly.engine", version: "1.0.0", protocol_version: 1 };
const READY_PAYLOAD = {
  host: HOST,
  desktop: {
    installed: true,
    running: true,
    version: "1.4.1",
    engine: { yt_dlp: true, ffmpeg: true, ffprobe: true, js_runtime: "node" },
  },
  downloads: { active: 0, recorded: 2 },
};
const NOT_RUNNING_PAYLOAD = {
  host: HOST,
  desktop: { installed: true, running: false, version: null },
  downloads: { active: 0, recorded: 0 },
};
const NOT_INSTALLED_PAYLOAD = {
  host: HOST,
  desktop: { installed: false, running: false, version: null },
  downloads: { active: 0, recorded: 0 },
};
const TOKEN = "abcdefghijklmnop.qrstuvwxyz1234567";
const INSPECTION = {
  title: "Me at the zoo",
  platform: "youtube",
  formats: [
    {
      id: "best",
      format: "mp4",
      label: "Best quality (up to 1080p)",
      quality: "Best",
      file_size_bytes: 545677,
      downloadable: true,
      download_token: TOKEN,
    },
  ],
};

function readySw(table, options = {}) {
  const ops = [];
  const handlers = {
    get_status: () => READY_PAYLOAD,
    start_desktop: () => READY_PAYLOAD,
    ...table,
  };
  const wrapped = {};
  for (const [op, fn] of Object.entries(handlers)) {
    wrapped[op] = (params, message, port, runtime) => {
      ops.push({ op, params: JSON.parse(JSON.stringify(params || {})) });
      return fn(params, message, port, runtime);
    };
  }
  const sw = loadServiceWorker({ hostHandler: hostFromTable(wrapped), ...options });
  return { sw, ops };
}

async function status(sw, extra = {}, sender = {}) {
  return sw.send({ type: "downly:status", ...extra }, sender);
}

test("status auto-starts DOWNLY Desktop when installed but not running", async () => {
  let started = false;
  const { sw, ops } = readySw({
    get_status: () => (started ? READY_PAYLOAD : NOT_RUNNING_PAYLOAD),
    start_desktop: () => {
      started = true;
      return READY_PAYLOAD;
    },
  });

  const response = await status(sw);
  assert.equal(response.ok, true);
  assert.equal(response.status.available, true);
  assert.equal(response.status.hostConnected, true);
  assert.equal(response.status.desktop.version, "1.4.1");
  assert.equal(response.status.desktop.engine.yt_dlp, true);
  assert.deepEqual(response.status.downloads, { active: 0, recorded: 2 });
  assert.equal(response.status.error, null);
  assert.deepEqual(ops.map((entry) => entry.op), ["get_status", "start_desktop"]);
  assert.equal(sw.connectCount(), 1);
});

test("status does not auto-start when the setting is disabled or desktop is missing", async () => {
  const disabled = readySw(
    {
      get_status: () => NOT_RUNNING_PAYLOAD,
      start_desktop: () => READY_PAYLOAD,
    },
    {
      storage: {
        settings: { floatingButtonEnabled: true, buttonPosition: "top-right", autoStartDesktop: false },
      },
    }
  );
  const response = await status(disabled.sw);
  assert.equal(response.status.available, false);
  assert.equal(response.status.error.code, "desktop_not_running");
  assert.equal(response.status.desktop.installed, true);
  assert.deepEqual(disabled.ops.map((entry) => entry.op), ["get_status"]);

  const missing = readySw({ get_status: () => NOT_INSTALLED_PAYLOAD });
  const missingResponse = await status(missing.sw);
  assert.equal(missingResponse.status.available, false);
  assert.equal(missingResponse.status.error.code, "desktop_not_installed");
  assert.deepEqual(missing.ops.map((entry) => entry.op), ["get_status"]);
});

test("settings changes are picked up for auto-start decisions", async () => {
  let starts = 0;
  const { sw, ops } = readySw({
    get_status: () => NOT_RUNNING_PAYLOAD,
    start_desktop: () => {
      starts += 1;
      return READY_PAYLOAD;
    },
  });

  await status(sw);
  assert.equal(starts, 1);

  sw.chrome.storage.local.set({
    settings: { floatingButtonEnabled: true, buttonPosition: "top-right", autoStartDesktop: false },
  });
  const second = await status(sw, { force: true });
  assert.equal(starts, 1);
  assert.equal(second.status.error.code, "desktop_not_running");

  sw.chrome.storage.local.set({
    settings: { floatingButtonEnabled: false, buttonPosition: "bottom-left", autoStartDesktop: true },
  });
  const third = await status(sw, { force: true });
  assert.equal(starts, 2);
  assert.equal(third.status.available, true);
  assert.deepEqual(ops.map((entry) => entry.op), [
    "get_status",
    "start_desktop",
    "get_status",
    "get_status",
    "start_desktop",
  ]);
});

test("status is cached briefly and force bypasses the cache", async () => {
  const { sw, ops } = readySw({});
  const first = await status(sw);
  const second = await status(sw);
  assert.equal(first.status.available, true);
  assert.equal(second.status.available, true);
  assert.equal(ops.filter((entry) => entry.op === "get_status").length, 1);

  const third = await status(sw, { force: true });
  assert.equal(third.status.available, true);
  assert.equal(ops.filter((entry) => entry.op === "get_status").length, 2);
});

test("status broadcasts engine-status changes to subscribed tabs only when they change", async () => {
  let payload = READY_PAYLOAD;
  const { sw } = readySw({
    get_status: () => payload,
  });

  await status(sw, {}, { tab: { id: 7 } });
  assert.equal(sw.state.tabMessages.length, 0);

  payload = NOT_RUNNING_PAYLOAD;
  sw.chrome.storage.local.set({
    settings: { floatingButtonEnabled: true, buttonPosition: "top-right", autoStartDesktop: false },
  });
  const response = await status(sw, { force: true }, { tab: { id: 7 } });
  assert.equal(response.status.available, false);
  assert.equal(sw.state.tabMessages.length, 1);
  assert.equal(sw.state.tabMessages[0].tabId, 7);
  assert.equal(sw.state.tabMessages[0].message.type, "downly:engine-status");
  assert.equal(sw.state.tabMessages[0].message.status.error.code, "desktop_not_running");

  // Unchanged status does not spam tabs.
  await status(sw, { force: true }, { tab: { id: 7 } });
  assert.equal(sw.state.tabMessages.length, 1);
});

test("missing native host is reported and the bridge recovers on the next request", async () => {
  let mode = "disconnect";
  const { sw } = readySw({
    get_status: () => {
      if (mode === "disconnect") return { __disconnect: true };
      return READY_PAYLOAD;
    },
  });
  sw.setLastRuntimeError("Specified native messaging host not found.");

  const failed = await status(sw);
  assert.equal(failed.ok, true);
  assert.equal(failed.status.available, false);
  assert.equal(failed.status.error.code, "native_host_missing");
  assert.equal(failed.status.hostConnected, false);
  assert.equal(sw.connectCount(), 1);

  mode = "ready";
  sw.setLastRuntimeError("");
  const recovered = await status(sw, { force: true });
  assert.equal(recovered.status.available, true);
  assert.equal(sw.connectCount(), 2);
});

test("invalid status payloads and missing engines surface safe errors", async () => {
  const invalid = readySw({ get_status: () => ({ nope: true }) });
  const invalidResponse = await status(invalid.sw);
  assert.equal(invalidResponse.status.available, false);
  assert.equal(invalidResponse.status.error.code, "native_error");

  const noEngine = readySw({
    get_status: () => ({
      ...READY_PAYLOAD,
      desktop: {
        installed: true,
        running: true,
        version: "1.4.1",
        engine: { yt_dlp: false, ffmpeg: true, ffprobe: true, js_runtime: null },
      },
    }),
  });
  const engineResponse = await status(noEngine.sw);
  assert.equal(engineResponse.status.available, false);
  assert.equal(engineResponse.status.error.code, "engine_unavailable");
});

test("start-desktop request returns the fresh status", async () => {
  let started = false;
  const { sw, ops } = readySw({
    get_status: () => (started ? READY_PAYLOAD : NOT_RUNNING_PAYLOAD),
    start_desktop: () => {
      started = true;
      return READY_PAYLOAD;
    },
  });
  const response = await sw.send({ type: "downly:start-desktop" });
  assert.equal(response.ok, true);
  assert.equal(response.status.available, true);
  assert.deepEqual(ops.map((entry) => entry.op), ["start_desktop"]);
});

test("inspect canonicalizes URLs, caches results and dedupes concurrent requests", async () => {
  const inspected = [];
  let release = null;
  let deferNext = false;
  const { sw, ops } = readySw({
    inspect_media: (params) => {
      inspected.push(params.url);
      if (deferNext) {
        deferNext = false;
        return new Promise((resolve) => {
          release = () => resolve(INSPECTION);
        });
      }
      return INSPECTION;
    },
  });

  const first = await sw.send({
    type: "downly:inspect",
    url: "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=42s&list=PL1",
  });
  assert.equal(first.ok, true);
  assert.equal(first.cached, false);
  assert.equal(first.target, "https://www.youtube.com/watch?v=dQw4w9WgXcQ");
  assert.equal(first.pageType, "watch");
  assert.equal(first.inspection.title, "Me at the zoo");
  assert.deepEqual(inspected, ["https://www.youtube.com/watch?v=dQw4w9WgXcQ"]);

  const cached = await sw.send({
    type: "downly:inspect",
    url: "https://youtu.be/dQw4w9WgXcQ",
  });
  assert.equal(cached.ok, true);
  assert.equal(cached.cached, true);
  assert.equal(cached.target, "https://www.youtube.com/watch?v=dQw4w9WgXcQ");
  assert.equal(inspected.length, 1);

  const forced = await sw.send({
    type: "downly:inspect",
    url: "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
    force: true,
  });
  assert.equal(forced.cached, false);
  assert.equal(inspected.length, 2);

  // In-flight dedupe: two concurrent requests for a new URL hit the host once.
  deferNext = true;
  const a = sw.send({ type: "downly:inspect", url: "https://www.youtube.com/shorts/dQw4w9WgXcQ" });
  const b = sw.send({ type: "downly:inspect", url: "https://www.youtube.com/shorts/dQw4w9WgXcQ?feature=share" });
  await sw.flush();
  assert.equal(inspected.length, 3);
  assert.equal(inspected[2], "https://www.youtube.com/shorts/dQw4w9WgXcQ");
  assert.ok(typeof release === "function");
  release();
  const [ra, rb] = await Promise.all([a, b]);
  assert.equal(ra.ok, true);
  assert.equal(rb.ok, true);
  assert.equal(ra.inspection.title, "Me at the zoo");
  assert.equal(rb.inspection.title, "Me at the zoo");
  assert.equal(inspected.length, 3);

  // Embed URLs canonicalize to a normal watch URL before reaching the host.
  const embed = await sw.send({
    type: "downly:inspect",
    url: "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?rel=0",
  });
  assert.equal(embed.ok, true);
  assert.equal(embed.target, "https://www.youtube.com/watch?v=dQw4w9WgXcQ");
  assert.equal(embed.inspected, undefined);
  assert.ok(ops.some((entry) => entry.op === "inspect_media"));
});

test("inspect rejects unsupported pages locally and maps host errors", async () => {
  const { sw, ops } = readySw({
    inspect_media: () => ({
      __error: { code: "media_unavailable", message: "This media is private, unavailable, or requires an account.", detail: "No bypass." },
    }),
  });

  const direct = await sw.send({ type: "downly:inspect", url: "https://example.com/clip.mp4" });
  assert.equal(direct.ok, false);
  assert.equal(direct.error.code, "unsupported_platform");
  assert.match(direct.error.message, /Direct video or audio file links/);

  const page = await sw.send({ type: "downly:inspect", url: "https://www.youtube.com/feed/subscriptions" });
  assert.equal(page.ok, false);
  assert.equal(page.error.code, "unsupported_page");

  const site = await sw.send({ type: "downly:inspect", url: "https://example.com/" });
  assert.equal(site.ok, false);
  assert.equal(site.error.code, "unsupported_platform");
  assert.equal(ops.length, 0);

  const failed = await sw.send({ type: "downly:inspect", url: "https://www.youtube.com/watch?v=dQw4w9WgXcQ" });
  assert.equal(failed.ok, false);
  assert.equal(failed.error.code, "media_unavailable");
  assert.equal(failed.error.message, "This media is private, unavailable, or requires an account.");
  assert.equal(failed.error.detail, "No bypass.");
  assert.equal(ops.length, 1);
});

test("inspect rejects malformed host responses", async () => {
  const { sw } = readySw({ inspect_media: () => ({ title: "No formats here" }) });
  const response = await sw.send({ type: "downly:inspect", url: "https://www.youtube.com/watch?v=dQw4w9WgXcQ" });
  assert.equal(response.ok, false);
  assert.equal(response.error.code, "backend_error");
});

test("RPC surface rejects unsupported operations and invalid parameters before the host", async () => {
  const { sw, ops } = readySw({
    start_download: () => ({ job_id: "job12345" }),
    open_downloads_folder: () => ({ opened: true }),
  });

  const cases = [
    [{ op: "get_status", params: {} }, "invalid_params"],
    [{ op: "start_desktop", params: {} }, "invalid_params"],
    [{ op: "inspect_media", params: { url: "https://www.youtube.com/watch?v=dQw4w9WgXcQ" } }, "invalid_params"],
    [{ op: "start_download", params: {} }, "invalid_params"],
    [{ op: "start_download", params: { token: "short" } }, "invalid_params"],
    [{ op: "start_download", params: { token: "has spaces.abcdefghijklmnop" } }, "invalid_params"],
    [{ op: "get_download_status", params: {} }, "invalid_params"],
    [{ op: "get_download_status", params: { job_id: "bad id!" } }, "invalid_params"],
    [{ op: "pause_download", params: { job_id: "short" } }, "invalid_params"],
    [{ op: "retry_download", params: { job_id: "../escape" } }, "invalid_params"],
    [{ op: "open_file", params: { job_id: 123 } }, "invalid_params"],
    [{ op: "get_download_history", params: { limit: 0 } }, "invalid_params"],
    [{ op: "get_download_history", params: { limit: 51 } }, "invalid_params"],
    [{ op: "get_download_history", params: { limit: "5" } }, "invalid_params"],
    [{ op: "get_download_history", params: { limit: 2.5 } }, "invalid_params"],
    [{ op: "download_anything", params: {} }, "invalid_params"],
  ];
  for (const [payload, expectedCode] of cases) {
    const response = await sw.send({ type: "downly:rpc", ...payload });
    assert.equal(response.ok, false, JSON.stringify(payload));
    assert.equal(response.error.code, expectedCode, JSON.stringify(payload));
  }
  assert.equal(ops.length, 0);
});

test("start_download forwards only validated, cleaned fields", async () => {
  const { sw, ops } = readySw({
    start_download: (params) => ({
      job_id: "job12345",
      status: "running",
      title: params.title,
      platform: params.platform,
    }),
  });
  const longTitle = "My\u0000 video\n\n" + "x".repeat(300);
  const response = await sw.send({
    type: "downly:rpc",
    op: "start_download",
    params: {
      token: `  ${TOKEN}  `,
      format: " MP4 ",
      format_label: "  Up to\t720p  ",
      title: longTitle,
      platform: "youtube",
      path: "C:\\Users\\someone\\Downloads",
      job_id: "injected",
    },
  });
  assert.equal(response.ok, true);
  assert.equal(response.data.job_id, "job12345");
  assert.equal(ops.length, 1);
  const sent = ops[0];
  assert.equal(sent.op, "start_download");
  assert.deepEqual(Object.keys(sent.params).sort(), ["format", "format_label", "platform", "title", "token"]);
  assert.equal(sent.params.token, TOKEN);
  assert.equal(sent.params.format, "mp4");
  assert.equal(sent.params.format_label, "Up to 720p");
  assert.equal(sent.params.title.startsWith("My video "), true);
  assert.equal(sent.params.title.length, 240);
  assert.equal(sent.params.platform, "youtube");
  assert.ok(!JSON.stringify(sent.params).includes("Users"));

  // Invalid platform and invalid format are dropped instead of failing the download.
  await sw.send({
    type: "downly:rpc",
    op: "start_download",
    params: { token: TOKEN, platform: "evil", format: "bad format!" },
  });
  assert.equal(ops[1].params.platform, undefined);
  assert.equal(ops[1].params.format, undefined);
});

test("token failures clear the inspection cache so stale formats are never reused", async () => {
  let downloads = 0;
  let failNext = true;
  const { sw } = readySw({
    inspect_media: () => INSPECTION,
    start_download: () => {
      downloads += 1;
      if (failNext) {
        failNext = false;
        return { __error: { code: "invalid_download_token", message: "This download link has expired." } };
      }
      return { job_id: "job12345", status: "queued" };
    },
  });
  const url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ";

  const first = await sw.send({ type: "downly:inspect", url });
  assert.equal(first.ok, true);
  assert.equal(first.cached, false);
  const cached = await sw.send({ type: "downly:inspect", url });
  assert.equal(cached.cached, true);

  const failed = await sw.send({ type: "downly:rpc", op: "start_download", params: { token: TOKEN } });
  assert.equal(failed.ok, false);
  assert.equal(failed.error.code, "invalid_download_token");

  // The cached inspection carried a token from the previous engine instance.
  const fresh = await sw.send({ type: "downly:inspect", url });
  assert.equal(fresh.ok, true);
  assert.equal(fresh.cached, false);

  const download = await sw.send({ type: "downly:rpc", op: "start_download", params: { token: TOKEN } });
  assert.equal(download.ok, true);
  assert.equal(download.data.job_id, "job12345");
  assert.equal(downloads, 2);

  // A normal, non-token failure leaves the cache alone.
  const { sw: sw2 } = readySw({
    inspect_media: () => INSPECTION,
    start_download: () => ({ __error: { code: "rate_limit_exceeded", message: "Too many requests." } }),
  });
  await sw2.send({ type: "downly:inspect", url });
  const limited = await sw2.send({ type: "downly:rpc", op: "start_download", params: { token: TOKEN } });
  assert.equal(limited.ok, false);
  assert.equal(limited.error.code, "rate_limit_exceeded");
  const stillCached = await sw2.send({ type: "downly:inspect", url });
  assert.equal(stillCached.cached, true);
});

test("job-scoped RPCs validate job ids and forward clean params", async () => {
  const { sw, ops } = readySw({
    get_download_status: (params) => ({ job_id: params.job_id, status: "running" }),
    pause_download: () => ({ job_id: "job12345", status: "paused" }),
    resume_download: () => ({ job_id: "job12345", status: "running" }),
    cancel_download: () => ({ job_id: "job12345", status: "cancelled" }),
    retry_download: () => ({ job_id: "job12345", status: "queued" }),
    open_file: () => ({ opened: true }),
    reveal_file: () => ({ revealed: true }),
  });

  for (const op of [
    "get_download_status",
    "pause_download",
    "resume_download",
    "cancel_download",
    "retry_download",
    "open_file",
    "reveal_file",
  ]) {
    const response = await sw.send({
      type: "downly:rpc",
      op,
      params: { job_id: "job12345", extra: "ignored" },
    });
    assert.equal(response.ok, true, op);
  }
  assert.deepEqual(
    ops.map((entry) => entry.op),
    [
      "get_download_status",
      "pause_download",
      "resume_download",
      "cancel_download",
      "retry_download",
      "open_file",
      "reveal_file",
    ]
  );
  for (const entry of ops) {
    assert.deepEqual(entry.params, { job_id: "job12345" });
  }
});

test("history and folder RPCs constrain their parameters", async () => {
  const { sw, ops } = readySw({
    get_download_history: (params) => ({ items: [], limit: params.limit }),
    open_downloads_folder: () => ({ opened: true }),
  });

  const a = await sw.send({ type: "downly:rpc", op: "get_download_history", params: { limit: 5 } });
  assert.equal(a.ok, true);
  assert.deepEqual(a.data.items, []);

  const b = await sw.send({ type: "downly:rpc", op: "get_download_history", params: {} });
  assert.equal(b.ok, true);

  const c = await sw.send({
    type: "downly:rpc",
    op: "open_downloads_folder",
    params: { path: "C:\\Windows" },
  });
  assert.equal(c.ok, true);

  assert.deepEqual(ops, [
    { op: "get_download_history", params: { limit: 5 } },
    { op: "get_download_history", params: {} },
    { op: "open_downloads_folder", params: {} },
  ]);
});

test("transport failures invalidate the status cache and unknown messages error", async () => {
  let failCode = "";
  let statusCalls = 0;
  const { sw } = readySw({
    get_status: () => {
      statusCalls += 1;
      return READY_PAYLOAD;
    },
    open_downloads_folder: () => {
      if (failCode) {
        return { __error: { code: failCode, message: "DOWNLY Desktop is not reachable." } };
      }
      return { opened: true };
    },
  });

  await status(sw);
  await status(sw);
  assert.equal(statusCalls, 1);

  for (const code of ["desktop_unreachable", "desktop_timeout"]) {
    failCode = code;
    const failed = await sw.send({ type: "downly:rpc", op: "open_downloads_folder", params: {} });
    assert.equal(failed.ok, false);
    assert.equal(failed.error.code, code);

    await status(sw);
  }
  assert.equal(statusCalls, 3);

  const unknown = await sw.send({ type: "downly:something" });
  assert.equal(unknown.ok, false);
  assert.equal(unknown.error.code, "unknown_message");
});
