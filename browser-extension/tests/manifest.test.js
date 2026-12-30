"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const EXT_ROOT = path.resolve(__dirname, "..");
const manifest = JSON.parse(fs.readFileSync(path.join(EXT_ROOT, "manifest.json"), "utf8"));

test("manifest is MV3 with minimal permissions and the fixed extension key", () => {
  assert.equal(manifest.manifest_version, 3);
  assert.equal(manifest.name.startsWith("DOWNLY"), true);
  assert.equal(manifest.version, "1.0.0");
  assert.deepEqual(manifest.permissions.slice().sort(), ["activeTab", "nativeMessaging", "storage"]);
  assert.ok(manifest.key && manifest.key.length > 100);
  assert.equal(manifest.host_permissions, undefined, "no broad host permissions");
  assert.equal(manifest.externally_connectable, undefined);
});

test("every file referenced by the manifest exists", () => {
  const files = [
    manifest.background.service_worker,
    manifest.action.default_popup,
    manifest.options_ui.page,
    ...Object.values(manifest.action.default_icon),
    ...Object.values(manifest.icons),
    ...manifest.content_scripts.flatMap((entry) => entry.js),
    ...manifest.web_accessible_resources.flatMap((entry) => entry.resources),
  ];
  for (const file of files) {
    assert.equal(fs.existsSync(path.join(EXT_ROOT, file)), true, file);
  }
});

test("extension icons are real PNGs with the declared dimensions", () => {
  for (const [size, file] of Object.entries(manifest.icons)) {
    const buffer = fs.readFileSync(path.join(EXT_ROOT, file));
    assert.equal(buffer.subarray(0, 8).toString("hex"), "89504e470d0a1a0a", file);
    assert.equal(buffer.readUInt32BE(16), Number(size), `${file} width`);
    assert.equal(buffer.readUInt32BE(20), Number(size), `${file} height`);
  }
});

test("content scripts only run on exact allowlisted platform hosts", () => {
  const matches = manifest.content_scripts.flatMap((entry) => entry.matches);
  for (const pattern of matches) {
    assert.equal(pattern.includes("<all_urls>"), false);
    assert.match(pattern, /^https:\/\/([a-z0-9*.-]+)\/\*$/, pattern);
  }
  assert.ok(matches.includes("https://www.youtube.com/*"));
  assert.ok(matches.includes("https://www.youtube-nocookie.com/*"));
  assert.ok(matches.includes("https://www.instagram.com/*"));
  assert.ok(matches.includes("https://*.pinterest.com/*"));
  const youtube = manifest.content_scripts.find((entry) => entry.matches.includes("https://www.youtube.com/*"));
  assert.equal(youtube.all_frames, true);
  const others = manifest.content_scripts.filter((entry) => !entry.matches.includes("https://www.youtube.com/*"));
  for (const entry of others) assert.equal(entry.all_frames, false);
});

test("content scripts and service worker do not use inline eval or remote code", () => {
  const scripts = [
    "background/native-bridge.js",
    "background/service-worker.js",
    "shared/protocol.js",
    "shared/platforms.js",
    "content/overlay-styles.js",
    "content/content-script.js",
    "popup/popup.js",
    "settings/settings.js",
  ];
  for (const file of scripts) {
    const source = fs.readFileSync(path.join(EXT_ROOT, file), "utf8");
    assert.doesNotThrow(() => new vm.Script(source, { filename: file }), file);
    assert.equal(/\beval\s*\(/.test(source), false, `${file} uses eval`);
    assert.equal(/new Function\s*\(/.test(source), false, `${file} uses new Function`);
    for (const api of ["fetch(", "XMLHttpRequest", "WebSocket", "sendBeacon", "EventSource"]) {
      assert.equal(source.includes(api), false, `${file} uses ${api}`);
    }
  }
});

test("extension HTML pages have no inline scripts or event handlers", () => {
  for (const file of ["popup/popup.html", "settings/settings.html"]) {
    const html = fs.readFileSync(path.join(EXT_ROOT, file), "utf8");
    assert.equal(/<script(?![^>]*\bsrc=)[^>]*>/i.test(html), false, `${file} inline script`);
    assert.equal(/\son[a-z]+\s*=/i.test(html), false, `${file} inline event handler`);
    assert.equal(html.includes("<iframe"), false, `${file} iframe`);
  }
});
