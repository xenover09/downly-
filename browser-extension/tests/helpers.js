"use strict";

const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const EXT_ROOT = path.resolve(__dirname, "..");

function readExt(relativePath) {
  return fs.readFileSync(path.join(EXT_ROOT, relativePath), "utf8");
}

/** Create a fake chrome.runtime.Port driven by a host handler function. */
function createPortFactory(handler) {
  const ports = [];
  let lastError = "";

  function connectNative(name) {
    const port = {
      name,
      posted: [],
      disconnected: false,
      bridgeDisconnected: false,
      _onMessage: null,
      _onDisconnect: null,
      onMessage: { addListener: (fn) => { port._onMessage = fn; } },
      onDisconnect: { addListener: (fn) => { port._onDisconnect = fn; } },
      postMessage(message) {
        port.posted.push(message);
        handler(message, port);
      },
      disconnect() {
        // Called by the bridge itself (timeout / send failure).
        port.disconnected = true;
        port.bridgeDisconnected = true;
      },
      respond(message) {
        if (port._onMessage) port._onMessage(message);
      },
      hostDisconnect(errorMessage) {
        if (errorMessage) lastError = errorMessage;
        port.disconnected = true;
        if (port._onDisconnect) port._onDisconnect();
      },
    };
    ports.push(port);
    return port;
  }

  return {
    ports,
    connectNative,
    getLastError: () => lastError,
    setLastError: (value) => { lastError = value || ""; },
  };
}

/**
 * Load the MV3 service worker in a VM sandbox with a mocked chrome API.
 * Returns helpers for sending messages, inspecting host traffic and storage.
 */
function loadServiceWorker(options = {}) {
  const handlerRef = { current: options.hostHandler || (() => {}) };
  const factory = createPortFactory((message, port) => handlerRef.current(message, port, runtime));
  const storage = { ...(options.storage || {}) };
  const state = {
    messageListener: null,
    installedListener: null,
    storageListeners: [],
    tabMessages: [],
    connectCount: 0,
  };
  let lastRuntimeError = "";

  const chrome = {
    runtime: {
      id: "ncfaaamibcedbhleblhggabcehlgjock",
      lastError: undefined,
      onMessage: { addListener: (fn) => { state.messageListener = fn; } },
      onInstalled: { addListener: (fn) => { state.installedListener = fn; } },
      connectNative(name) {
        state.connectCount += 1;
        return factory.connectNative(name);
      },
    },
    storage: {
      local: {
        get(key, callback) {
          if (typeof key === "string") {
            const result = {};
            if (Object.prototype.hasOwnProperty.call(storage, key)) result[key] = storage[key];
            callback(result);
          } else {
            callback({ ...storage });
          }
        },
        set(items, callback) {
          const changes = {};
          for (const [key, value] of Object.entries(items)) {
            changes[key] = { oldValue: storage[key], newValue: value };
            storage[key] = value;
          }
          for (const listener of state.storageListeners) listener(changes, "local");
          if (callback) callback();
        },
      },
      onChanged: {
        addListener: (fn) => {
          state.storageListeners.push(fn);
        },
      },
    },
    tabs: {
      sendMessage(tabId, message, callback) {
        state.tabMessages.push({ tabId, message });
        if (callback) callback();
      },
    },
  };

  Object.defineProperty(chrome.runtime, "lastError", {
    get() {
      return lastRuntimeError ? { message: lastRuntimeError } : undefined;
    },
  });

  const sandbox = {
    chrome,
    console,
    setTimeout,
    clearTimeout,
    setInterval,
    clearInterval,
    Date,
    Promise,
    URL,
    URLSearchParams,
    TextEncoder,
    TextDecoder,
    importScripts() {
      // Shared scripts are evaluated into the same context before the worker.
    },
  };
  sandbox.globalThis = sandbox;
  sandbox.self = sandbox;
  const context = vm.createContext(sandbox);

  for (const file of [
    "shared/protocol.js",
    "shared/platforms.js",
    "background/native-bridge.js",
  ]) {
    vm.runInContext(readExt(file), context, { filename: file });
  }
  // The service worker sets lastError reads via chrome.runtime.lastError; in
  // the real browser it is only populated during disconnect events.
  vm.runInContext(readExt("background/service-worker.js"), context, { filename: "background/service-worker.js" });

  function send(message, sender) {
    return new Promise((resolve, reject) => {
      if (!state.messageListener) {
        reject(new Error("service worker did not register onMessage"));
        return;
      }
      const keep = state.messageListener(message, sender || {}, (response) => {
        // Clone across the VM realm so strict deep comparisons work in tests.
        resolve(response && typeof response === "object" ? JSON.parse(JSON.stringify(response)) : response);
      });
    });
  }

  async function flush() {
    await new Promise((resolve) => setImmediate(resolve));
    await new Promise((resolve) => setImmediate(resolve));
  }

  const runtime = {
    chrome,
    sandbox,
    storage,
    state,
    factory,
    send,
    flush,
    setLastRuntimeError(message) {
      lastRuntimeError = message || "";
    },
    setHostHandler(next) {
      handlerRef.current = next;
    },
    connectCount: () => state.connectCount,
  };
  return runtime;
}

/** Convenience: a host handler that routes ops to a table of responders. */
function hostFromTable(table) {
  return (message, port, runtime) => {
    const responder = table[message.op];
    if (!responder) {
      port.respond({
        id: message.id,
        ok: false,
        error: { code: "unsupported_operation", message: "Unsupported operation." },
      });
      return;
    }
    try {
      Promise.resolve(responder(message.params, message, port, runtime)).then((result) => {
        if (result === undefined) return;
        if (result && result.__disconnect) {
          port.hostDisconnect(result.message || "");
          return;
        }
        if (result && result.__raw) {
          port.respond(result.__raw);
          return;
        }
        if (result && result.__error) {
          port.respond({ id: message.id, ok: false, error: result.__error });
          return;
        }
        port.respond({ id: message.id, ok: true, data: result });
      });
    } catch (error) {
      port.respond({
        id: message.id,
        ok: false,
        error: { code: "host_error", message: String((error && error.message) || error) },
      });
    }
  };
}

module.exports = {
  EXT_ROOT,
  readExt,
  createPortFactory,
  loadServiceWorker,
  hostFromTable,
};
