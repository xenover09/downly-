"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const Protocol = require("../shared/protocol.js");

test("constants match the documented protocol", () => {
  assert.equal(Protocol.HOST_NAME, "com.downly.engine");
  assert.equal(Protocol.PROTOCOL_VERSION, 1);
  assert.deepEqual(Protocol.BUTTON_POSITIONS, ["top-right", "top-left", "bottom-right", "bottom-left"]);
  assert.deepEqual(Protocol.DEFAULT_SETTINGS, {
    floatingButtonEnabled: true,
    buttonPosition: "top-right",
    autoStartDesktop: true,
  });
  assert.deepEqual(Protocol.ACTIVE_STATUSES, ["queued", "running", "paused"]);
  assert.deepEqual(Protocol.TERMINAL_STATUSES, ["completed", "failed", "cancelled"]);
});

test("normalizeSettings keeps defaults and rejects invalid values", () => {
  assert.deepEqual(Protocol.normalizeSettings(undefined), Protocol.DEFAULT_SETTINGS);
  assert.deepEqual(Protocol.normalizeSettings(null), Protocol.DEFAULT_SETTINGS);
  assert.deepEqual(Protocol.normalizeSettings({}), Protocol.DEFAULT_SETTINGS);
  assert.deepEqual(
    Protocol.normalizeSettings({
      floatingButtonEnabled: false,
      buttonPosition: "bottom-left",
      autoStartDesktop: false,
      injected: "ignored",
    }),
    { floatingButtonEnabled: false, buttonPosition: "bottom-left", autoStartDesktop: false }
  );
  assert.deepEqual(
    Protocol.normalizeSettings({
      floatingButtonEnabled: "no",
      buttonPosition: "center",
      autoStartDesktop: 1,
    }),
    Protocol.DEFAULT_SETTINGS
  );
});

test("timeoutFor covers every native operation and falls back safely", () => {
  for (const op of [
    "get_status",
    "start_desktop",
    "inspect_media",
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
  ]) {
    assert.ok(Number.isFinite(Protocol.OP_TIMEOUTS_MS[op]) && Protocol.OP_TIMEOUTS_MS[op] > 0, op);
    assert.equal(Protocol.timeoutFor(op), Protocol.OP_TIMEOUTS_MS[op]);
  }
  assert.equal(Protocol.timeoutFor("nope"), 15000);
  assert.equal(Protocol.timeoutFor(undefined), 15000);
});

test("formatBytes returns empty for missing values and readable sizes otherwise", () => {
  assert.equal(Protocol.formatBytes(null), "");
  assert.equal(Protocol.formatBytes(undefined), "");
  assert.equal(Protocol.formatBytes(0), "");
  assert.equal(Protocol.formatBytes(-5), "");
  assert.equal(Protocol.formatBytes("abc"), "");
  assert.equal(Protocol.formatBytes(1), "1 B");
  assert.equal(Protocol.formatBytes(999), "999 B");
  assert.equal(Protocol.formatBytes(1024), "1.0 KB");
  assert.equal(Protocol.formatBytes(1536), "1.5 KB");
  assert.equal(Protocol.formatBytes(10 * 1024 * 1024), "10.0 MB");
  assert.equal(Protocol.formatBytes(250 * 1024 * 1024), "250 MB");
  assert.equal(Protocol.formatBytes(1024 ** 3), "1.0 GB");
});

test("formatSpeed and formatEta only show real numbers", () => {
  assert.equal(Protocol.formatSpeed(null), "");
  assert.equal(Protocol.formatSpeed(0), "");
  assert.equal(Protocol.formatSpeed(2048), "2.0 KB/s");
  assert.equal(Protocol.formatEta(null), "");
  assert.equal(Protocol.formatEta(-1), "");
  assert.equal(Protocol.formatEta(NaN), "");
  assert.equal(Protocol.formatEta(0), "1s left");
  assert.equal(Protocol.formatEta(42), "42s left");
  assert.equal(Protocol.formatEta(75), "1m 15s left");
  assert.equal(Protocol.formatEta(3725), "1h 2m left");
});

test("formatDuration formats media durations", () => {
  assert.equal(Protocol.formatDuration(null), "");
  assert.equal(Protocol.formatDuration(-1), "");
  assert.equal(Protocol.formatDuration(0), "0:00");
  assert.equal(Protocol.formatDuration(65), "1:05");
  assert.equal(Protocol.formatDuration(3725), "1:02:05");
});

test("clampProgress bounds values and tolerates junk", () => {
  assert.equal(Protocol.clampProgress(55), 55);
  assert.equal(Protocol.clampProgress(150), 100);
  assert.equal(Protocol.clampProgress(-20), 0);
  assert.equal(Protocol.clampProgress(null), 0);
  assert.equal(Protocol.clampProgress("nope"), 0);
});

test("statusLabel maps engine states to user labels", () => {
  assert.equal(Protocol.statusLabel({ status: "queued" }), "Queued");
  assert.equal(Protocol.statusLabel({ status: "running", stage: "starting" }), "Starting\u2026");
  assert.equal(Protocol.statusLabel({ status: "running", stage: "downloading" }), "Downloading");
  assert.equal(Protocol.statusLabel({ status: "running", status_text: "Starting download" }), "Starting\u2026");
  assert.equal(Protocol.statusLabel({ status: "paused" }), "Paused");
  assert.equal(Protocol.statusLabel({ status: "completed" }), "Completed");
  assert.equal(Protocol.statusLabel({ status: "failed" }), "Failed");
  assert.equal(Protocol.statusLabel({ status: "cancelled" }), "Cancelled");
  assert.equal(Protocol.statusLabel(null), "");
  assert.equal(Protocol.statusLabel({ status: "other" }), "other");
});

test("formatOptionLabel uses real engine fields only", () => {
  const label = Protocol.formatOptionLabel({
    id: "best",
    format: "mp4",
    label: "Best quality (up to 1080p)",
    file_size_bytes: 545677,
    downloadable: true,
  });
  assert.equal(label, "MP4 \u00b7 Best quality (up to 1080p) \u00b7 533 KB");

  const noSize = Protocol.formatOptionLabel({
    id: "audio_mp3",
    format: "mp3",
    label: "Audio (MP3)",
    file_size_bytes: null,
    downloadable: false,
  });
  assert.equal(noSize, "MP3 \u00b7 Audio (MP3) (unavailable)");

  const fallback = Protocol.formatOptionLabel({ id: "source", format: "", label: "" });
  assert.equal(fallback, "source");
  assert.equal(Protocol.formatOptionLabel(null), "");
});

test("describeError maps known codes and keeps unknown messages", () => {
  const missing = Protocol.describeError({ code: "native_host_missing", message: "ignored" });
  assert.equal(missing.message, "DOWNLY Desktop helper was not found.");
  assert.match(missing.hint, /Install or repair DOWNLY/);

  const expired = Protocol.describeError({ code: "download_token_expired", message: "Custom server message" });
  assert.equal(expired.message, "Custom server message");
  assert.match(expired.hint, /Refresh/);

  const unsupported = Protocol.describeError({
    code: "unsupported_platform",
    message: "Direct video or audio file links are not supported.",
  });
  assert.equal(unsupported.message, "Direct video or audio file links are not supported.");
  assert.match(unsupported.hint, /YouTube, Instagram/);

  const unknown = Protocol.describeError({ code: "mystery", message: "Boom", detail: "More" }, "Fallback");
  assert.equal(unknown.message, "Boom");
  assert.equal(unknown.hint, "More");

  const fallback = Protocol.describeError(null, "Fallback");
  assert.equal(fallback.message, "Fallback");

  const slow = Protocol.describeError({ code: "desktop_timeout", message: "ignored" });
  assert.equal(slow.message, "DOWNLY Desktop took too long to respond.");
  assert.match(slow.hint, /Retry/);

  // The bridge must always wait longer than the host's own HTTP timeout
  // (inspect_media: host 240s, bridge 260s) so the host's structured error
  // arrives before the client gives up.
  assert.equal(Protocol.timeoutFor("inspect_media"), 260000);
});

test("normalizeJob fills defaults and sanitizes fields", () => {
  assert.equal(Protocol.normalizeJob(null), null);
  assert.equal(Protocol.normalizeJob("x"), null);

  const job = Protocol.normalizeJob({
    job_id: "abc12345",
    title: "Clip",
    platform: "youtube",
    format: "mp4",
    format_label: "Up to 720p",
    status: "running",
    stage: "downloading",
    progress: 110,
    status_text: "Downloading",
    filename: "clip.mp4",
    downloaded_bytes: "2048",
    total_bytes: 4096,
    speed_bytes_per_sec: 512,
    eta_seconds: 4,
    error: { code: "x" },
    saved: { id: "f1", filename: "clip.mp4" },
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:01Z",
    path: "C:\\secret\\file.mp4",
  });
  assert.equal(job.progress, 100);
  assert.equal(job.downloaded_bytes, 2048);
  assert.equal(job.total_bytes, 4096);
  assert.equal(job.speed_bytes_per_sec, 512);
  assert.equal(job.eta_seconds, 4);
  assert.equal(job.path, undefined);
  assert.equal(job.saved.filename, "clip.mp4");
  assert.equal(job.error.code, "x");

  const weird = Protocol.normalizeJob({ status: "unknown", progress: "x", downloaded_bytes: -2 });
  assert.equal(weird.status, "failed");
  assert.equal(weird.progress, 0);
  assert.equal(weird.downloaded_bytes, null);
  assert.equal(weird.title, "Downloaded media");
  assert.equal(weird.platform, "unknown");
});

test("progressDetails only shows data the engine actually sent", () => {
  assert.equal(Protocol.progressDetails(null), "");
  assert.equal(Protocol.progressDetails({}), "");
  assert.equal(Protocol.progressDetails({ progress: 40, status: "running" }), "");
  assert.equal(
    Protocol.progressDetails({ downloaded_bytes: 1024, total_bytes: 4096 }),
    "1.0 KB / 4.0 KB"
  );
  assert.equal(
    Protocol.progressDetails({
      downloaded_bytes: 2048,
      total_bytes: 8192,
      speed_bytes_per_sec: 1024,
      eta_seconds: 6,
    }),
    "2.0 KB / 8.0 KB \u00b7 1.0 KB/s \u00b7 6s left"
  );
  assert.equal(Protocol.progressDetails({ total_bytes: 500 }), "500 B");
});

test("formatWhen ignores invalid values and formats valid dates", () => {
  assert.equal(Protocol.formatWhen(""), "");
  assert.equal(Protocol.formatWhen("not-a-date"), "");
  assert.equal(Protocol.formatWhen(null), "");
  assert.ok(Protocol.formatWhen("2026-01-02T03:04:05Z").length > 0);
});
