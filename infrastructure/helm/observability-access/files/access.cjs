const http = require('node:http');
const net = require('node:net');
const { randomBytes, randomUUID, timingSafeEqual } = require('node:crypto');
const { setTimeout: wait } = require('node:timers/promises');

const namespace = 'otterworks-clickhouse';
const services = new Set(['api-gateway', 'auth-service', 'document-service', 'file-service', 'web-app']);
const scenarios = new Set(['steady', 'latency', 'error-burst', 'high-cardinality']);
const origins = {
  sql: 'http://observability-access-clickhouse:8123',
  prometheus: 'http://prometheus-prometheus.monitoring.svc.cluster.local:9090',
  loki: 'http://loki:3100',
  jaeger: 'http://jaeger.monitoring.svc.cluster.local:16686',
  app: 'https://api-t-clickhouse.demo.otterworks.app',
  collector: 'http://baseline-log-collector:4318',
};

function equal(actual, expected) {
  const left = Buffer.from(actual || '');
  const right = Buffer.from(expected);
  return left.length === right.length && timingSafeEqual(left, right);
}

function httpError(status, message) {
  return Object.assign(new Error(message), { status });
}

async function boundedBody(stream, max) {
  const chunks = [];
  let size = 0;
  for await (const chunk of stream) {
    const bytes = Buffer.from(chunk);
    size += bytes.length;
    if (size > max) throw httpError(413, 'Body exceeds limit');
    chunks.push(bytes);
  }
  return Buffer.concat(chunks);
}

async function upstream(url, init = {}, timeout = 8000) {
  const response = await fetch(url, { ...init, redirect: 'error', signal: AbortSignal.timeout(timeout) });
  if (!response.ok) {
    await response.body?.cancel();
    if (url.startsWith(origins.sql) && response.status < 502) {
      throw httpError(response.status === 403 ? 403 : 400, 'ClickHouse rejected the query');
    }
    throw httpError(502, 'Upstream request failed');
  }
  return response.body ? boundedBody(response.body, 2 * 1024 * 1024) : Buffer.alloc(0);
}

function lookup(url, now = Date.now()) {
  const kind = url.pathname.slice(1);
  const service = url.searchParams.get('service');
  const minutes = Number(url.searchParams.get('minutes') ?? 5);
  if (!Number.isInteger(minutes) || minutes < 1 || minutes > 30 || (service && !services.has(service))) {
    throw httpError(400, 'Invalid service or window (1–30 minutes)');
  }
  if (kind === 'prometheus') {
    const selector = `namespace="${namespace}"${service ? `,job="${service}"` : ''}`;
    const views = {
      up: `up{${selector}}`,
      requests: `sum by (status,path) (increase(api_gateway_http_requests_total{${selector}}[${minutes}m]))`,
      latency: `histogram_quantile(0.95, sum by (le) (rate(api_gateway_http_request_duration_seconds_bucket{${selector},path="/api/v1/documents"}[${minutes}m])))`,
    };
    const view = url.searchParams.get('view') || 'up';
    if (!Object.hasOwn(views, view)) throw httpError(400, 'Unknown Prometheus view');
    return new URL('/api/v1/query?' + new URLSearchParams({ query: views[view] }), origins.prometheus);
  }
  if (kind === 'loki') {
    const view = url.searchParams.get('view') || 'logs';
    if (!['logs', 'fixture'].includes(view)) throw httpError(400, 'Unknown Loki view');
    const filter = view === 'fixture' ? `k8s_namespace_name="${namespace}",job="observability-access",dataset="synthetic"` :
      `k8s_namespace_name="${namespace}"${service ? `,k8s_container_name="${service}"` : ''}`;
    return new URL('/loki/api/v1/query_range?' + new URLSearchParams({
      query: `{${filter}}`, start: `${now - minutes * 60000}000000`, end: `${now}000000`, limit: '100',
    }), origins.loki);
  }
  if (kind === 'jaeger' && service) {
    return new URL('/api/traces?' + new URLSearchParams({
      service, start: (now - minutes * 60000) * 1000, end: now * 1000, limit: '10',
      tags: JSON.stringify({ 'k8s.namespace.name': namespace }),
    }), origins.jaeger);
  }
  throw httpError(400, 'Select a core service for Jaeger');
}

function tenantTraces(result) {
  const traces = (result.data || []).filter(trace => trace.spans?.length && trace.spans.every(span => {
    const tags = [...(span.tags || []), ...(trace.processes?.[span.processID]?.tags || [])];
    const namespaces = tags.filter(tag => tag.key === 'k8s.namespace.name');
    return namespaces.length && namespaces.every(tag => tag.value === namespace);
  }));
  return traces.map(trace => ({
    traceID: trace.traceID,
    spans: trace.spans,
    processes: Object.fromEntries(trace.spans.map(span => [span.processID, trace.processes?.[span.processID]])),
  }));
}

function redis(...args) {
  return new Promise((resolve, reject) => {
    const socket = net.createConnection(6379, 'redis');
    socket.setTimeout(1500, () => socket.destroy(new Error('Redis timeout')));
    socket.once('error', reject);
    socket.once('end', () => reject(new Error('Redis closed without a response')));
    socket.once('connect', () => socket.write(
      `*${args.length}\r\n` + args.map(arg => `$${Buffer.byteLength(arg)}\r\n${arg}\r\n`).join('')));
    let reply = '';
    socket.on('data', data => {
      reply += data.toString();
      if (!reply.includes('\r\n')) return;
      socket.end();
      if (reply.startsWith('-')) reject(new Error('Redis rejected command'));
      else resolve(reply.split('\r\n')[0] === '+OK');
    });
  });
}

function replayOptions(body) {
  let options;
  try { options = JSON.parse(body); } catch { throw httpError(400, 'Expected a JSON object'); }
  if (!options || !scenarios.has(options.scenario) ||
      !Number.isInteger(options.seconds) || options.seconds < 5 || options.seconds > 120) {
    throw httpError(400, 'Choose steady, latency, error-burst or high-cardinality and 5–120 seconds');
  }
  return options;
}

const jsonPost = value => ({ method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(value) });
const attr = (key, value) => ({ key, value: { stringValue: value } });

async function fixture(run, scenario, timeout) {
  const ts = (BigInt(Date.now()) * 1000000n).toString();
  const event = { run, scenario, dataset: 'synthetic', tenant_id: 'clickhouse',
    document_id: randomUUID(), trace_id: randomBytes(16).toString('hex'), status: scenario === 'error-burst' ? 503 : 200 };
  const attributes = Object.entries(event).map(([key, value]) => attr(key, String(value)));
  const resource = { attributes: [attr('service.name', 'observability-replay'), attr('k8s.namespace.name', namespace),
    attr('dataset', 'synthetic')] };
  const body = JSON.stringify(event);
  const log = { timeUnixNano: ts, severityText: event.status === 503 ? 'ERROR' : 'INFO', attributes, body: { stringValue: body } };
  await Promise.all([
    upstream(origins.collector + '/v1/logs', jsonPost({ resourceLogs: [{ resource, scopeLogs: [{ logRecords: [log] }] }] }), timeout),
    upstream(origins.loki + '/loki/api/v1/push', jsonPost({ streams: [{
      stream: { job: 'observability-access', dataset: 'synthetic', k8s_namespace_name: namespace },
      values: [[ts, body]],
    }] }), timeout),
  ]);
}

async function runReplay(run, scenario, deadline, env) {
  let token;
  if (scenario === 'steady' || scenario === 'latency') {
    const auth = await upstream(origins.app + '/api/v1/auth/login', jsonPost({
      email: env.REPLAY_FIXTURE_EMAIL, password: env.REPLAY_FIXTURE_PASSWORD,
    }), Math.min(8000, Math.max(1, deadline - Date.now())));
    token = JSON.parse(auth).accessToken;
    if (!token) throw new Error('Fixture login did not return a token');
  }
  while (Date.now() < deadline) {
    const start = Date.now();
    const timeout = Math.min(8000, deadline - start);
    if (timeout <= 0) break;
    if (token) {
      await upstream(origins.app + '/api/v1/documents/?size=20', { headers: { Authorization: 'Bearer ' + token } }, timeout);
    } else {
      await fixture(run, scenario, timeout);
    }
    await wait(Math.max(0, start + (scenario === 'high-cardinality' ? 250 : 500) - Date.now()));
  }
}

function createServer(env = process.env) {
  for (const key of ['OBS_READONLY_USER', 'OBS_READONLY_PASSWORD', 'CLICKHOUSE_RO_USER', 'CLICKHOUSE_RO_PASSWORD',
    'REPLAY_TRIGGER_TOKEN', 'REPLAY_FIXTURE_EMAIL', 'REPLAY_FIXTURE_PASSWORD']) {
    if (!env[key]) throw new Error(`Missing ${key}`);
  }
  const basic = prefix => 'Basic ' + Buffer.from(env[prefix + '_USER'] + ':' + env[prefix + '_PASSWORD']).toString('base64');
  const sqlAuth = basic('CLICKHOUSE_RO');
  const obsAuth = basic('OBS_READONLY');
  let active = 0;
  return http.createServer({ requestTimeout: 10000, headersTimeout: 5000, maxHeaderSize: 4096 }, async (req, res) => {
    const send = (status, body, type = 'application/json') => {
      res.writeHead(status, { 'Content-Type': type, 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff' });
      res.end(Buffer.isBuffer(body) ? body : JSON.stringify(body));
    };
    if (req.url === '/health' && req.method === 'GET') return send(200, { status: 'ok' });
    if (req.headers['x-forwarded-proto'] !== 'https') return send(403, { error: 'HTTPS required' });
    if (++active > 8) {
      active--;
      return send(429, { error: 'Too many concurrent requests' });
    }
    try {
      const url = new URL(req.url, 'http://localhost');
      const route = url.pathname;
      if (route === '/sql') {
        if (!equal(req.headers.authorization, sqlAuth)) throw httpError(401, 'SQL credentials required');
        if (req.method !== 'POST' || url.search) throw httpError(405, 'POST SQL in the request body');
        const sql = await boundedBody(req, 32 * 1024);
        return send(200, await upstream(origins.sql, { method: 'POST', body: sql, headers: { Authorization: sqlAuth } }), 'text/plain');
      }
      if (route === '/replay') {
        if (!equal(req.headers.authorization, 'Bearer ' + env.REPLAY_TRIGGER_TOKEN)) throw httpError(401, 'Replay token required');
        if (req.method !== 'POST' || url.search) throw httpError(405, 'POST a replay specification');
        const { scenario, seconds } = replayOptions(await boundedBody(req, 1024));
        const run = randomUUID();
        if (!await redis('SET', 'observability-access:replay', run, 'NX', 'EX', String(seconds + 10))) {
          throw httpError(409, 'A replay is running or cooling down');
        }
        const deadline = Date.now() + seconds * 1000;
        if (scenario === 'latency' && !await redis('SET', 'chaos:document-service:slow_queries', '1', 'NX', 'EX', String(seconds))) {
          throw httpError(409, 'Document latency is already active');
        }
        runReplay(run, scenario, deadline, env).catch(() => {
          if (Date.now() < deadline) console.error('Replay failed', run);
        });
        return send(202, { run, scenario, expiresAt: new Date(deadline).toISOString(),
          synthetic: scenario === 'error-burst' || scenario === 'high-cardinality' });
      }
      if (['/prometheus', '/loki', '/jaeger'].includes(route)) {
        if (!equal(req.headers.authorization, obsAuth)) throw httpError(401, 'Observability credentials required');
        if (req.method !== 'GET') throw httpError(405, 'GET only');
        const target = lookup(url);
        const result = await upstream(target.toString());
        return send(200, route === '/jaeger' ? { data: tenantTraces(JSON.parse(result)) } : result);
      }
      return send(404, { error: 'Not found' });
    } catch (error) {
      return send(error.status || 502, { error: error.status ? error.message : 'Upstream request failed' });
    } finally {
      active--;
    }
  });
}

if (require.main === module) createServer().listen(8091, '0.0.0.0');
module.exports = { createServer, lookup, replayOptions, tenantTraces, upstream };
