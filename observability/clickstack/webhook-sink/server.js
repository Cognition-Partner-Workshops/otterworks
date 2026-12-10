"use strict";

const http = require("http");

const PORT = Number.parseInt(process.env.WEBHOOK_SINK_PORT || "8090", 10);
const MAX_EVENTS = Number.parseInt(process.env.WEBHOOK_SINK_MAX_EVENTS || "200", 10);
const MAX_BODY_BYTES = 1024 * 1024;
const REDACTED_HEADERS = new Set(["authorization", "cookie", "x-api-key"]);

const events = [];
let totalReceived = 0;

function sanitizeHeaders(headers) {
  const out = {};
  for (const [k, v] of Object.entries(headers || {})) {
    out[k] = REDACTED_HEADERS.has(k.toLowerCase()) ? "<redacted>" : v;
  }
  return out;
}

function sendJson(res, status, payload) {
  const body = JSON.stringify(payload);
  res.writeHead(status, {
    "Content-Type": "application/json",
    "Content-Length": Buffer.byteLength(body),
  });
  res.end(body);
}

const server = http.createServer((req, res) => {
  const url = new URL(req.url || "/", `http://${req.headers.host || "localhost"}`);

  if (req.method === "GET" && url.pathname === "/healthz") {
    return sendJson(res, 200, { status: "ok", received: totalReceived });
  }

  if (req.method === "GET" && url.pathname === "/events") {
    return sendJson(res, 200, { count: events.length, totalReceived, events });
  }

  if (req.method === "DELETE" && url.pathname === "/events") {
    events.length = 0;
    return sendJson(res, 200, { status: "cleared", totalReceived });
  }

  if (req.method === "POST") {
    const chunks = [];
    let size = 0;
    req.on("data", (chunk) => {
      size += chunk.length;
      if (size <= MAX_BODY_BYTES) {
        chunks.push(chunk);
      }
    });
    req.on("end", () => {
      const raw = Buffer.concat(chunks).toString("utf8");
      let parsed = raw;
      try {
        parsed = raw ? JSON.parse(raw) : {};
      } catch {
        // Keep non-JSON payloads as raw text.
      }
      totalReceived += 1;
      const entry = {
        id: totalReceived,
        receivedAt: new Date().toISOString(),
        method: req.method,
        path: url.pathname,
        headers: sanitizeHeaders(req.headers),
        body: parsed,
      };
      events.push(entry);
      if (events.length > MAX_EVENTS) {
        events.shift();
      }
      console.log(JSON.stringify({ event: "non_paging_webhook_received", id: entry.id, path: entry.path, receivedAt: entry.receivedAt }));
      return sendJson(res, 200, { status: "accepted", id: entry.id, paging: false });
    });
    return;
  }

  return sendJson(res, 404, { error: "not_found" });
});

server.listen(PORT, "0.0.0.0", () => {
  console.log(JSON.stringify({ event: "non_paging_webhook_sink_started", port: PORT }));
});
