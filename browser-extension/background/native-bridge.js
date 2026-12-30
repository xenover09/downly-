/* Single-connection native messaging client for the DOWNLY background worker.
 *
 * - Lazily opens exactly one chrome.runtime.connectNative() port.
 * - Serializes requests (the native host itself is a sequential stdin/stdout
 *   loop), so a slow inspect never causes another request to time out behind
 *   it at the pipe level.
 * - Applies per-operation timeouts, maps Chrome's native messaging errors to
 *   friendly codes and disconnects cleanly so no extra host process is left.
 */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  } else {
    root.DownlyNativeBridge = api;
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  class NativeBridgeError extends Error {
    constructor(code, message, detail) {
      super(message || "Native bridge error");
      this.name = "NativeBridgeError";
      this.code = code || "native_error";
      this.detail = detail || "";
    }
  }

  function mapDisconnectMessage(message) {
    const text = String(message || "").toLowerCase();
    if (
      text.includes("forbidden") ||
      text.includes("access to the specified native messaging host")
    ) {
      return new NativeBridgeError(
        "native_host_forbidden",
        "The DOWNLY native messaging host did not allow this extension."
      );
    }
    if (
      text.includes("not found") ||
      text.includes("no such native application") ||
      text.includes("specified native messaging host")
    ) {
      return new NativeBridgeError(
        "native_host_missing",
        "The DOWNLY native messaging host is not installed."
      );
    }
    if (text.includes("native host has exited")) {
      return new NativeBridgeError(
        "native_host_disconnected",
        "The DOWNLY native host exited before responding.",
        message
      );
    }
    return new NativeBridgeError(
      "native_host_disconnected",
      "The connection to the DOWNLY native host was closed.",
      message || ""
    );
  }

  class NativeBridge {
    /**
     * @param {(hostName: string) => chrome.runtime.Port} connectNativeFn
     * @param {() => string | undefined} getLastError
     */
    constructor(connectNativeFn, getLastError) {
      this._connectNative = connectNativeFn;
      this._getLastError = getLastError || (() => "");
      this._port = null;
      this._queue = [];
      this._inFlight = null;
      this._seq = 0;
    }

    get connected() {
      return Boolean(this._port);
    }

    get queuedCount() {
      return this._queue.length + (this._inFlight ? 1 : 0);
    }

    _nextId() {
      this._seq += 1;
      return `r${Date.now().toString(36)}_${this._seq}`;
    }

    _ensurePort() {
      if (this._port) return this._port;
      let port;
      try {
        port = this._connectNative();
      } catch (error) {
        throw new NativeBridgeError(
          "native_error",
          "Could not start the DOWNLY native host.",
          error && error.message ? String(error.message) : ""
        );
      }
      if (!port || !port.onMessage || !port.onDisconnect) {
        throw new NativeBridgeError("native_error", "Could not start the DOWNLY native host.");
      }
      this._port = port;
      port.onMessage.addListener((message) => this._handleMessage(port, message));
      port.onDisconnect.addListener(() => this._handleDisconnect(port));
      return port;
    }

    request(op, params, timeoutMs) {
      return new Promise((resolve, reject) => {
        this._queue.push({
          op,
          params: params && typeof params === "object" ? params : {},
          timeoutMs: Number.isFinite(timeoutMs) && timeoutMs > 0 ? timeoutMs : 15000,
          resolve,
          reject,
        });
        this._pump();
      });
    }

    _pump() {
      if (this._inFlight || this._queue.length === 0) return;
      const item = this._queue.shift();
      let port;
      try {
        port = this._ensurePort();
      } catch (error) {
        item.reject(
          error instanceof NativeBridgeError
            ? error
            : new NativeBridgeError("native_error", "Could not start the DOWNLY native host.")
        );
        this._pump();
        return;
      }
      const id = this._nextId();
      const entry = { id, op: item.op, port, resolve: item.resolve, reject: item.reject, timer: null };
      this._inFlight = entry;
      entry.timer = setTimeout(() => {
        if (this._inFlight !== entry) return;
        this._inFlight = null;
        this._closePort(port);
        entry.reject(
          new NativeBridgeError("native_timeout", `DOWNLY did not respond to ${item.op} in time.`)
        );
        this._pump();
      }, item.timeoutMs);
      try {
        port.postMessage({ id, op: item.op, params: item.params });
      } catch (error) {
        clearTimeout(entry.timer);
        if (this._inFlight === entry) this._inFlight = null;
        this._closePort(port);
        entry.reject(
          new NativeBridgeError(
            "native_error",
            "Could not send the request to the DOWNLY native host.",
            error && error.message ? String(error.message) : ""
          )
        );
        this._pump();
      }
    }

    _closePort(port) {
      if (!port) return;
      if (this._port === port) this._port = null;
      try {
        port.disconnect();
      } catch (_error) {
        /* already disconnected */
      }
    }

    _handleMessage(port, message) {
      const entry = this._inFlight;
      if (!entry || entry.port !== port) return;
      if (!message || typeof message !== "object" || message.id !== entry.id) return;
      clearTimeout(entry.timer);
      this._inFlight = null;
      if (message.ok) {
        entry.resolve(message.data);
      } else {
        const err = message.error && typeof message.error === "object" ? message.error : {};
        entry.reject(
          new NativeBridgeError(
            typeof err.code === "string" ? err.code : "host_error",
            typeof err.message === "string" ? err.message : "The DOWNLY helper returned an error.",
            typeof err.detail === "string" ? err.detail : ""
          )
        );
      }
      this._pump();
    }

    _handleDisconnect(port) {
      const lastError = this._getLastError();
      if (this._port === port) this._port = null;
      const entry = this._inFlight;
      if (!entry || entry.port !== port) return;
      clearTimeout(entry.timer);
      this._inFlight = null;
      const error = mapDisconnectMessage(lastError);
      entry.reject(error);
      // A dropped connection means the host died or was never available.
      // Fail queued requests with the same actionable error instead of
      // spawning the missing host once per queued request.
      const pending = this._queue.splice(0, this._queue.length);
      for (const queued of pending) {
        queued.reject(
          new NativeBridgeError(error.code, error.message, error.detail)
        );
      }
    }
  }

  return { NativeBridge, NativeBridgeError, mapDisconnectMessage };
});
