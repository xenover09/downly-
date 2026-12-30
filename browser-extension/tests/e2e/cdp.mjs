// Minimal Chrome DevTools Protocol client for the live browser smoke tests.
// Uses only Node 22+ built-ins (global WebSocket / fetch); no npm packages.
export async function listTargets(port) {
  const res = await fetch(`http://127.0.0.1:${port}/json/list`);
  if (!res.ok) throw new Error(`CDP /json/list failed: HTTP ${res.status}`);
  return res.json();
}

export async function newPage(port, url = "about:blank") {
  const res = await fetch(`http://127.0.0.1:${port}/json/new?${encodeURIComponent(url)}`, { method: "PUT" });
  if (!res.ok) throw new Error(`CDP /json/new failed: HTTP ${res.status}`);
  return res.json();
}

export async function closePage(port, targetId) {
  try {
    await fetch(`http://127.0.0.1:${port}/json/close/${targetId}`);
  } catch {
    /* best effort */
  }
}

export class CDP {
  constructor(wsUrl) {
    this.wsUrl = wsUrl;
    this.nextId = 1;
    this.pending = new Map();
    this.handlers = new Map();
    this.closed = false;
  }

  static async connect(wsUrl) {
    const client = new CDP(wsUrl);
    await new Promise((resolve, reject) => {
      const ws = new WebSocket(wsUrl);
      client.ws = ws;
      ws.addEventListener("open", () => resolve());
      ws.addEventListener("error", () => reject(new Error("CDP WebSocket connection failed")));
      ws.addEventListener("message", (event) => client._onMessage(event.data));
      ws.addEventListener("close", () => {
        client.closed = true;
        for (const entry of client.pending.values()) entry.reject(new Error("CDP socket closed"));
        client.pending.clear();
      });
    });
    return client;
  }

  _onMessage(raw) {
    let msg;
    try {
      msg = JSON.parse(String(raw));
    } catch {
      return;
    }
    if (msg.id) {
      const entry = this.pending.get(msg.id);
      if (!entry) return;
      this.pending.delete(msg.id);
      if (msg.error) entry.reject(new Error(`${entry.method}: ${msg.error.message || JSON.stringify(msg.error)}`));
      else entry.resolve(msg.result);
      return;
    }
    if (msg.method) {
      for (const handler of this.handlers.get(msg.method) || []) {
        try {
          handler(msg.params || {});
        } catch (err) {
          console.error("CDP handler error:", err);
        }
      }
    }
  }

  on(method, handler) {
    const list = this.handlers.get(method) || [];
    list.push(handler);
    this.handlers.set(method, list);
  }

  send(method, params = {}) {
    if (this.closed) return Promise.reject(new Error("CDP socket closed"));
    const id = this.nextId++;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject, method });
      this.ws.send(JSON.stringify({ id, method, params }));
    });
  }

  close() {
    try {
      this.ws.close();
    } catch {
      /* ignore */
    }
  }
}

export async function evaluate(cdp, expression, { awaitPromise = true, returnByValue = true, userGesture = true } = {}) {
  const result = await cdp.send("Runtime.evaluate", { expression, awaitPromise, returnByValue, userGesture });
  if (result.exceptionDetails) {
    const desc = result.exceptionDetails.exception?.description || result.exceptionDetails.text || "evaluation failed";
    throw new Error(`Page evaluation failed: ${desc}`);
  }
  return result.result ? result.result.value : undefined;
}

export const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

export async function waitFor(fn, { timeout = 30000, interval = 300, label = "condition" } = {}) {
  const start = Date.now();
  let last;
  while (Date.now() - start < timeout) {
    try {
      last = await fn();
      if (last) return last;
    } catch (err) {
      last = err;
    }
    await sleep(interval);
  }
  throw new Error(`Timed out waiting for ${label} (last=${last instanceof Error ? last.message : JSON.stringify(last)})`);
}
