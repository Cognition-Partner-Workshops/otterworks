const sqlUrl = 'https://clickhouse-sql.demo.otterworks.app/sql';
const namespace = 'otterworks-clickhouse';
const interval = 60_000;
const minRequests = 10;
const thresholdSeconds = 1;
const minPageInterval = 30 * 60_000;

function windowQuery(end) {
  const ts = Math.floor(end / 1000);
  if (!Number.isSafeInteger(ts) || ts <= 0) throw new Error('Invalid evaluation window');
  return `SELECT count() AS requests, quantileExact(0.95)(Duration) / 1e9 AS p95_seconds
FROM default.otel_traces
WHERE Timestamp >= toDateTime(${ts - 120}, 'UTC') AND Timestamp < toDateTime(${ts}, 'UTC')
  AND ServiceName = 'document-service' AND SpanKind = 'Server'
  AND SpanName = 'GET /api/v1/documents/'
  AND ResourceAttributes['k8s.namespace.name'] IN ('', '${namespace}')
FORMAT JSONEachRow`;
}

function alert(result, end, test) {
  const requests = Number(result.requests);
  const p95 = Number(result.p95_seconds);
  if (!(requests >= minRequests && Number.isFinite(p95) && p95 > thresholdSeconds)) return null;
  const alertname = 'DocumentListLatencyHigh' + (test ? 'ClickHouseTest' : 'ClickHouse');
  const labels = {alertname, namespace, service: 'document-service', page: 'devin', source: 'clickhouse'};
  const time = new Date(end).toISOString();
  const summary = `${alertname}: document-list p95 ${p95.toFixed(3)}s (threshold ${thresholdSeconds}s, ${requests} requests, window ending ${time})`;
  const message = `${test ? '[TEST: historical replay, not a live incident] ' : ''}${summary} in ${namespace}. Confirm independently using read-only SQL: bind EXT org secrets CLICKHOUSE_RO_USER and CLICKHOUSE_RO_PASSWORD from the session Secrets tool (never print their values), POST the SQL below as the raw body to ${sqlUrl} using Basic auth, and report requests and p95. Do not modify the tenant.\n\n${windowQuery(end)}`;
  const annotations = {summary};
  return {status: 'firing', groupKey: `${namespace}/${alertname}`, commonLabels: labels,
    commonAnnotations: annotations, alerts: [{status: 'firing', labels, annotations, startsAt: time}], message};
}

function pageDue(lastPageAt, now) {
  return now - lastPageAt >= minPageInterval;
}

async function post(url, headers, body) {
  const response = await fetch(url, {method: 'POST', headers, body, redirect: 'error', signal: AbortSignal.timeout(10000)});
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response;
}

async function main(env) {
  const target = new URL(env.DEVIN_WEBHOOK_URL);
  if (target.origin !== 'https://partner-workshops.devinenterprise.com' ||
      target.pathname !== '/api/webhooks/automations/org-81cfbfadc2fe4630a4fd30ab46054c50/auto-fd9c3f85bd4b431fbe57522b58862d56' ||
      target.username || target.password || target.search || target.hash ||
      !env.DEVIN_WEBHOOK_SECRET || !env.CLICKHOUSE_RO_USER || !env.CLICKHOUSE_RO_PASSWORD) {
    throw new Error('Invalid On-Call configuration');
  }
  const basic = Buffer.from(`${env.CLICKHOUSE_RO_USER}:${env.CLICKHOUSE_RO_PASSWORD}`).toString('base64');
  let fired = false;
  let lastPageAt = -Infinity;
  async function evaluate(end, test) {
    const read = await post(sqlUrl, {Authorization: `Basic ${basic}`}, windowQuery(end));
    const payload = alert(await read.json(), end, test);
    if (!payload) {
      if (test) throw new Error('Selected test window did not breach the threshold');
      fired = false;
    } else if (!fired && (test || pageDue(lastPageAt, end))) {
      const send = await post(target, {'Content-Type': 'application/json', 'X-Webhook-Secret': env.DEVIN_WEBHOOK_SECRET}, JSON.stringify(payload));
      fired = true;
      lastPageAt = end;
      console.log(`On-Call HTTP ${send.status}: ${payload.commonAnnotations.summary}`);
    }
  }
  if (env.TEST_WINDOW_END) return evaluate(Date.parse(env.TEST_WINDOW_END), true);
  for (;;) {
    try {
      await evaluate(Date.now(), false);
    } catch (error) {
      console.error('On-Call evaluation failed:', /^HTTP \d{3}$/.test(error.message) ? error.message : error.name);
    }
    await new Promise(resolve => setTimeout(resolve, interval));
  }
}

module.exports = {alert, pageDue, windowQuery};
if (require.main === module) {
  main(process.env).catch(error => {
    console.error('On-Call startup or test failed:', /^HTTP \d{3}$|^Selected test window/.test(error.message) ? error.message : error.name);
    process.exitCode = 1;
  });
}
