const assert = require('node:assert/strict');
const test = require('node:test');
const {alert, pageDue, windowQuery} = require('../files/alert.cjs');

const end = Date.parse('2026-12-10T22:20:00Z');

test('queries only the two-minute document-list server span window', () => {
  assert.match(windowQuery(end), /toDateTime\(1796941080, 'UTC'\).*toDateTime\(1796941200, 'UTC'\)/);
  assert.match(windowQuery(end), /SpanKind = 'Server'/);
  assert.match(windowQuery(end), /SpanName = 'GET \/api\/v1\/documents\//);
  assert.throws(() => windowQuery(NaN));
});

test('only breaches with enough samples page, using a separate test identity', () => {
  assert.equal(alert({requests: 9, p95_seconds: 2}, end, false), null);
  assert.equal(alert({requests: 10, p95_seconds: 1}, end, false), null);
  assert.equal(alert({requests: 10, p95_seconds: 'nan'}, end, false), null);
  const live = alert({requests: '56', p95_seconds: 3.37}, end, false);
  const historical = alert({requests: 56, p95_seconds: 3.37}, end, true);
  assert.match(live.message, /DocumentListLatencyHighClickHouse.*otterworks-clickhouse/);
  assert.match(live.message, /CLICKHOUSE_RO_PASSWORD/);
  assert.match(historical.message, /^\[TEST: historical replay/);
  assert.equal(live.alerts[0].labels.namespace, 'otterworks-clickhouse');
  assert.notEqual(live.groupKey, historical.groupKey);
});

test('live pages are at least 30 minutes apart', () => {
  assert.equal(pageDue(-Infinity, end), true);
  assert.equal(pageDue(end, end + 29 * 60_000), false);
  assert.equal(pageDue(end, end + 30 * 60_000), true);
});
