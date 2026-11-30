import test from 'node:test';
import assert from 'node:assert/strict';
import { validateReport, verdict, unitStatus, unitIds } from '../evidence.mjs';
import { nodes, edges } from '../catalog.mjs';

function makeReport() {
  return { schemaVersion: 1, runId: 'contract-test', generatedAt: '2026-11-30T20:00:00Z', sourceLabel: 'Oracle', targetLabel: 'Atlas', units: [{ id: 'customers', status: 'passed', sourceCount: 5, targetCount: 5, checks: [{ name: 'Canonical values', status: 'passed', detail: 'Compared independently' }] }] };
}

test('no evidence never looks like a pass', () => {
  assert.equal(verdict(null).label, 'Not run');
  assert.equal(unitStatus(null, 'customers'), 'pending');
});
test('a passing subset remains partial, including out-of-scope domains', () => {
  const report = validateReport(makeReport());
  assert.equal(verdict(report).label, 'Partial evidence');
  assert.equal(unitStatus(report, 'documents'), 'pending');
});
test('passing a unit requires actual nonempty all-passing checks', () => {
  for (const checks of [[], [{ name: 'Coverage', status: 'untested' }], [{ name: 'Count', status: 'failed' }]]) {
    const report = makeReport(); report.units[0].checks = checks;
    assert.throws(() => validateReport(report), /all-passing/);
  }
});
test('a failed check overrides a working status and all other passes', () => {
  const report = makeReport();
  report.units[0].status = 'working';
  report.units[0].checks[0].status = 'failed';
  assert.equal(verdict(validateReport(report)).tone, 'failed');
});
test('all domains with all-passing checks produce a bounded reported verdict', () => {
  const report = makeReport();
  report.units = unitIds.map(id => ({ ...structuredClone(report.units[0]), id }));
  assert.equal(verdict(validateReport(report)).label, 'Reported checks passed');
});
test('bad units, duplicate domains, timestamps and counts are rejected', () => {
  for (const mutate of [report => { report.units[0].id = 'unknown'; }, report => { report.units.push(report.units[0]); }, report => { report.units[0].targetCount = -1; }, report => { report.generatedAt = 'not-a-date'; }, report => { report.units[0].sourceSample = null; }, report => { report.units[0].checks = null; }]) {
    const report = makeReport(); mutate(report); assert.throws(() => validateReport(report));
  }
});
test('links cannot execute scripts or carry URL credentials', () => {
  for (const evidenceUrl of ['javascript:alert(1)', 'http://example.com', 'https://user:password@example.com']) {
    const report = makeReport(); report.units[0].evidenceUrl = evidenceUrl;
    assert.throws(() => validateReport(report), /HTTPS/);
  }
});
test('different source and target count grains do not invent an equality decision', () => {
  const report = makeReport(); report.units[0].sourceCount = 100; report.units[0].targetCount = 10;
  assert.doesNotThrow(() => validateReport(report));
});
test('an explicit producer scope can pass without claiming the remaining estate', () => {
  const report = makeReport();
  report.scope = { label: 'Billing migration', unitIds: ['customers'] };
  assert.equal(verdict(validateReport(report)).label, 'In-scope checks passed');
  assert.equal(unitStatus(report, 'documents'), 'pending');
});
test('a missing or unfinished in-scope domain prevents a run pass', () => {
  const report = makeReport();
  report.scope = { label: 'Billing migration', unitIds: ['customers', 'billing'] };
  assert.equal(verdict(validateReport(report)).tone, 'working');
  report.units.push({ id: 'billing', status: 'pending', checks: [] });
  assert.equal(verdict(validateReport(report)).tone, 'working');
});
test('failed checks cannot be hidden by narrowing the declared scope', () => {
  const report = makeReport();
  report.scope = { label: 'Billing migration', unitIds: ['customers'] };
  report.units.push({ id: 'billing', status: 'failed', checks: [{ name: 'Behavior', status: 'failed' }] });
  assert.equal(verdict(validateReport(report)).tone, 'failed');
});
test('invalid, empty, repeated and unknown declared scope entries are rejected', () => {
  for (const scope of [null, {}, { label: '', unitIds: ['customers'] }, { label: 'Run', unitIds: [] }, { label: 'Run', unitIds: ['customers', 'customers'] }, { label: 'Run', unitIds: ['unknown'] }]) {
    const report = makeReport(); report.scope = scope;
    assert.throws(() => validateReport(report), /scope/);
  }
});
test('producer count labels must be bounded nonempty text', () => {
  const report = makeReport();
  report.units[0].sourceCountLabel = 'Legacy rows across mapped source tables';
  report.units[0].targetCountLabel = 'MongoDB parent and quarantine documents';
  assert.doesNotThrow(() => validateReport(report));
  report.units[0].sourceCountLabel = {};
  assert.throws(() => validateReport(report), /sourceCountLabel/);
});
test('the curated graph has no dangling or duplicate node identities', () => {
  const nodeIds = new Set(nodes.map(node => node.id));
  assert.equal(nodeIds.size, nodes.length);
  for (const [fromId, toId] of edges) { assert.ok(nodeIds.has(fromId)); assert.ok(nodeIds.has(toId)); }
});
