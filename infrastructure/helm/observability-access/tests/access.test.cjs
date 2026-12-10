const assert = require('node:assert/strict');
const { once } = require('node:events');
const test = require('node:test');
const { createServer, lookup, replayOptions, tenantTraces, upstream } = require('../files/access.cjs');

const endpoint = 'https://clickhouse-sql.demo.otterworks.app';

test('legacy queries are fixed and constrained to the tenant', () => {
  const prom = lookup(new URL(endpoint + '/prometheus?view=requests&query=untrusted&minutes=5'));
  assert.match(prom.searchParams.get('query'), /namespace="otterworks-clickhouse"/);
  assert.doesNotMatch(prom.searchParams.get('query'), /untrusted/);
  const loki = lookup(new URL(endpoint + '/loki?service=document-service'), 1796940000000);
  assert.equal(loki.searchParams.get('query'),
    '{k8s_namespace_name="otterworks-clickhouse",k8s_container_name="document-service"}');
  assert.throws(() => lookup(new URL(endpoint + '/loki?service=other-tenant')), { status: 400 });
  assert.throws(() => lookup(new URL(endpoint + '/prometheus?minutes=31')), { status: 400 });
  const jaeger = lookup(new URL(endpoint + '/jaeger?service=file-service'));
  assert.deepEqual(JSON.parse(jaeger.searchParams.get('tags')), { 'k8s.namespace.name': 'otterworks-clickhouse' });
});

test('Jaeger omits mixed or unattributed traces and unreferenced process data', () => {
  const span = processID => ({ processID, tags: [] });
  const processes = {
    own: { tags: [{ key: 'k8s.namespace.name', value: 'otterworks-clickhouse' }] },
    other: { tags: [{ key: 'k8s.namespace.name', value: 'otterworks-other' }] },
  };
  const data = [
    { traceID: 'same-tenant', spans: [span('own')], processes },
    { traceID: 'mixed', spans: [span('own'), span('other')], processes },
    { traceID: 'untagged', spans: [span('unknown')], processes },
  ];
  const result = tenantTraces({ data });
  assert.deepEqual(result.map(trace => trace.traceID), ['same-tenant']);
  assert.deepEqual(Object.keys(result[0].processes), ['own']);
});

test('replay scenarios and duration are bounded', () => {
  for (const scenario of ['steady', 'latency', 'error-burst', 'high-cardinality']) {
    assert.equal(replayOptions(JSON.stringify({ scenario, seconds: 120 })).scenario, scenario);
  }
  for (const invalid of ['', 'null', '{"scenario":"steady","seconds":121}', '{"scenario":"arbitrary","seconds":5}']) {
    assert.throws(() => replayOptions(invalid), { status: 400 });
  }
});

test('an empty Loki push acknowledgement does not stop the replay', async t => {
  t.mock.method(globalThis, 'fetch', async () => new Response(null, { status: 204 }));
  assert.equal((await upstream('http://loki:3100/loki/api/v1/push')).length, 0);
});

test('SQL, legacy reads, and replay do not share credentials', async t => {
  const server = createServer({
    OBS_READONLY_USER: 'legacy', OBS_READONLY_PASSWORD: 'legacy-password',
    CLICKHOUSE_RO_USER: 'sql', CLICKHOUSE_RO_PASSWORD: 'sql-password',
    REPLAY_TRIGGER_TOKEN: 'replay-token', REPLAY_FIXTURE_EMAIL: 'fixture@example.test',
    REPLAY_FIXTURE_PASSWORD: 'fixture-password',
  }).listen(0, '127.0.0.1');
  t.after(() => server.close());
  await once(server, 'listening');
  const base = 'http://127.0.0.1:' + server.address().port;
  const legacy = 'Basic ' + Buffer.from('legacy:legacy-password').toString('base64');
  const request = (path, method, authorization) => fetch(base + path, {
    method, headers: { 'X-Forwarded-Proto': 'https', Authorization: authorization },
  });
  assert.equal((await fetch(base + '/prometheus')).status, 403);
  assert.equal((await request('/sql', 'POST', legacy)).status, 401);
  assert.equal((await request('/replay', 'POST', legacy)).status, 401);
  assert.equal((await request('/loki', 'GET', 'Bearer replay-token')).status, 401);
});
