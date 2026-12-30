"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const { createPortFactory } = require("./helpers.js");
const { NativeBridge, NativeBridgeError, mapDisconnectMessage } = require("../background/native-bridge.js");

function makeBridge(handler) {
  const factory = createPortFactory(handler);
  const bridge = new NativeBridge(
    () => factory.connectNative("com.downly.engine"),
    () => factory.getLastError()
  );
  return { bridge, factory };
}

test("NativeBridge lazily opens one port and serializes requests", async () => {
  const seen = [];
  const { bridge, factory } = makeBridge((message) => {
    // The test responds manually so it can observe serialization.
    seen.push(message.op);
  });

  assert.equal(bridge.connected, false);
  assert.equal(factory.ports.length, 0);

  const first = bridge.request("inspect_media", { url: "a" }, 5000);
  const second = bridge.request("start_download", { token: "b" }, 5000);
  const third = bridge.request("get_download_history", {}, 5000);

  const port = factory.ports[0];
  assert.equal(factory.ports.length, 1);
  assert.equal(bridge.connected, true);
  assert.equal(port.posted.length, 1);
  assert.equal(port.posted[0].op, "inspect_media");
  assert.deepEqual(port.posted[0].params, { url: "a" });
  assert.deepEqual(seen, ["inspect_media"]);
  assert.equal(bridge.queuedCount, 3);

  port.respond({ id: port.posted[0].id, ok: true, data: { n: 1 } });
  assert.deepEqual(await first, { n: 1 });
  assert.deepEqual(seen, ["inspect_media", "start_download"]);
  assert.equal(port.posted.length, 2);
  assert.equal(factory.ports.length, 1);

  port.respond({ id: port.posted[1].id, ok: true, data: { n: 2 } });
  assert.deepEqual(await second, { n: 2 });
  assert.equal(port.posted.length, 3);
  assert.equal(port.posted[2].op, "get_download_history");
  assert.deepEqual(port.posted[2].params, {});

  port.respond({ id: port.posted[2].id, ok: true, data: { n: 3 } });
  assert.deepEqual(await third, { n: 3 });
  assert.equal(bridge.connected, true);
  assert.equal(factory.ports.length, 1);
  assert.equal(bridge.queuedCount, 0);
});

test("NativeBridge maps host errors and keeps the port open", async () => {
  const { bridge, factory } = makeBridge((message, port) => {
    if (message.op === "inspect_media") {
      port.respond({
        id: message.id,
        ok: false,
        error: { code: "media_unavailable", message: "Nope", detail: "private" },
      });
    } else {
      port.respond({ id: message.id, ok: true, data: { ok: true } });
    }
  });

  await assert.rejects(bridge.request("inspect_media", {}, 5000), (error) => {
    assert.ok(error instanceof NativeBridgeError);
    assert.equal(error.code, "media_unavailable");
    assert.equal(error.message, "Nope");
    assert.equal(error.detail, "private");
    return true;
  });
  assert.equal(bridge.connected, true);
  assert.equal(factory.ports.length, 1);

  assert.deepEqual(await bridge.request("get_status", {}, 5000), { ok: true });
  assert.equal(factory.ports.length, 1);
});

test("NativeBridge ignores mismatched or malformed responses", async () => {
  const { bridge, factory } = makeBridge((message, port) => {
    port.respond({ id: "wrong", ok: true, data: { bad: true } });
    port.respond(null);
    port.respond({ id: message.id, ok: true, data: { good: true } });
  });
  assert.deepEqual(await bridge.request("get_status", {}, 5000), { good: true });
  assert.equal(factory.ports.length, 1);
});

test("mapDisconnectMessage recognizes Chrome native messaging errors", () => {
  assert.equal(mapDisconnectMessage("Specified native messaging host not found.").code, "native_host_missing");
  assert.equal(mapDisconnectMessage("Access to the specified native messaging host is forbidden.").code, "native_host_forbidden");
  assert.equal(mapDisconnectMessage("Native host has exited.").code, "native_host_disconnected");
  assert.equal(mapDisconnectMessage("").code, "native_host_disconnected");
  assert.equal(mapDisconnectMessage("something else").code, "native_host_disconnected");
});

test("NativeBridge fails the in-flight and queued requests when the host disconnects", async () => {
  const { bridge, factory } = makeBridge(() => {
    // keep requests pending until we simulate a disconnect
  });

  const first = bridge.request("inspect_media", {}, 5000);
  const second = bridge.request("start_download", {}, 5000);
  const third = bridge.request("get_download_status", {}, 5000);
  assert.equal(factory.ports.length, 1);

  factory.setLastError("Specified native messaging host not found.");
  factory.ports[0].hostDisconnect();

  for (const pending of [first, second, third]) {
    await assert.rejects(pending, (error) => {
      assert.equal(error.code, "native_host_missing");
      assert.equal(error.message, "The DOWNLY native messaging host is not installed.");
      return true;
    });
  }
  assert.equal(bridge.connected, false);
  assert.equal(bridge.queuedCount, 0);

  // The next request opens a fresh port and succeeds.
  factory.setLastError("");
  const next = bridge.request("get_status", {}, 5000);
  assert.equal(factory.ports.length, 2);
  const freshPort = factory.ports[1];
  await new Promise((resolve) => setImmediate(resolve));
  freshPort.respond({ id: freshPort.posted[0].id, ok: true, data: { up: true } });
  assert.deepEqual(await next, { up: true });
});

test("NativeBridge times out, closes the port and recovers", async () => {
  const { bridge, factory } = makeBridge((message, port) => {
    if (message.op === "inspect_media") return; // never responds
    port.respond({ id: message.id, ok: true, data: { ok: true } });
  });

  await assert.rejects(bridge.request("inspect_media", {}, 25), (error) => {
    assert.equal(error.code, "native_timeout");
    assert.match(error.message, /inspect_media/);
    return true;
  });
  assert.equal(bridge.connected, false);
  assert.equal(factory.ports[0].bridgeDisconnected, true);
  assert.equal(bridge.queuedCount, 0);

  assert.deepEqual(await bridge.request("get_status", {}, 2000), { ok: true });
  assert.equal(factory.ports.length, 2);
});

test("NativeBridge reports connection failures cleanly", async () => {
  const failing = new NativeBridge(
    () => {
      throw new Error("connectNative unavailable");
    },
    () => ""
  );
  assert.equal(failing.connected, false);
  await assert.rejects(failing.request("get_status", {}, 1000), (error) => {
    assert.equal(error.code, "native_error");
    assert.match(error.message, /Could not start/);
    return true;
  });
  assert.equal(failing.connected, false);
  assert.equal(failing.queuedCount, 0);
});

test("NativeBridge recovers when postMessage throws and continues the queue", async () => {
  let throwOnce = true;
  const ports = [];
  const bridge = new NativeBridge(
    () => {
      const port = {
        posted: [],
        _onMessage: null,
        onMessage: { addListener: (fn) => { port._onMessage = fn; } },
        onDisconnect: { addListener: (fn) => { port._onDisconnect = fn; } },
        postMessage(msg) {
          port.posted.push(msg);
          if (throwOnce) {
            throwOnce = false;
            throw new Error("port closed");
          }
          port._onMessage({ id: msg.id, ok: true, data: { ok: true } });
        },
        disconnect() {},
      };
      ports.push(port);
      return port;
    },
    () => ""
  );

  const first = bridge.request("get_status", {}, 2000);
  const second = bridge.request("get_status", {}, 2000);
  await assert.rejects(first, (error) => {
    assert.equal(error.code, "native_error");
    assert.match(error.message, /Could not send/);
    return true;
  });
  assert.deepEqual(await second, { ok: true });
  assert.equal(ports.length, 2);
  assert.equal(bridge.connected, true);
});
