export const unitIds = ['customers', 'invoices', 'documents', 'files', 'billing'];
const statuses = ['pending', 'working', 'blocked', 'passed', 'failed'];
const checkStatuses = ['passed', 'failed', 'untested'];

export function validateReport(report) {
  const fail = message => { throw new Error(message); };
  if (!report || report.schemaVersion !== 1) fail('Expected schemaVersion: 1.');
  for (const field of ['runId', 'sourceLabel', 'targetLabel', 'generatedAt']) {
    if (typeof report[field] !== 'string' || !report[field].trim() || report[field].length > 300) fail(`Missing or invalid ${field}.`);
  }
  if (!Number.isFinite(Date.parse(report.generatedAt))) fail('generatedAt must be a timestamp.');
  if (!Array.isArray(report.units) || !report.units.length || report.units.length > unitIds.length) fail('Expected 1–5 units.');
  if (report.scope !== undefined) {
    const scope = report.scope;
    if (!scope || typeof scope.label !== 'string' || !scope.label.trim() || scope.label.length > 300 || !Array.isArray(scope.unitIds) || !scope.unitIds.length || scope.unitIds.length > unitIds.length || new Set(scope.unitIds).size !== scope.unitIds.length || scope.unitIds.some(id => !unitIds.includes(id))) fail('Invalid declared run scope.');
  }
  const seenIds = new Set();
  for (const unit of report.units) {
    if (!unit || !unitIds.includes(unit.id) || seenIds.has(unit.id)) fail('Unknown or repeated unit id.');
    seenIds.add(unit.id);
    if (!statuses.includes(unit.status)) fail(`Invalid status for ${unit.id}.`);
    for (const key of ['sourceCount', 'targetCount']) {
      if (unit[key] !== undefined && (!Number.isSafeInteger(unit[key]) || unit[key] < 0)) fail(`Invalid ${key}.`);
    }
    for (const key of ['sourceCountLabel', 'targetCountLabel']) {
      if (unit[key] !== undefined && (typeof unit[key] !== 'string' || !unit[key].trim() || unit[key].length > 300)) fail(`Invalid ${key}.`);
    }
    if (!Array.isArray(unit.checks) || unit.checks.length > 100) fail('Each unit needs a checks array.');
    for (const check of unit.checks) {
      if (!check || typeof check.name !== 'string' || !check.name.trim() || check.name.length > 300 || !checkStatuses.includes(check.status)) fail('Invalid check.');
      if (check.detail !== undefined && (typeof check.detail !== 'string' || check.detail.length > 5000)) fail('Invalid check detail.');
    }
    if (unit.status === 'passed' && (!unit.checks.length || unit.checks.some(check => check.status !== 'passed'))) fail('Passed units need nonempty, all-passing checks.');
    for (const field of ['sourceSample', 'targetSample']) {
      if (unit[field] !== undefined && (unit[field] === null || typeof unit[field] !== 'object' || Array.isArray(unit[field]))) fail(`Invalid ${field}.`);
    }
    if (unit.evidenceUrl !== undefined) {
      let evidenceUrl;
      try { evidenceUrl = new URL(unit.evidenceUrl); } catch { fail('Invalid evidence URL.'); }
      if (evidenceUrl.protocol !== 'https:' || evidenceUrl.username || evidenceUrl.password) fail('Evidence links must be HTTPS without credentials.');
    }
  }
  return report;
}

export function unitStatus(report, unitId) {
  return report?.units.find(unit => unit.id === unitId)?.status ?? 'pending';
}

// A report is evidence supplied by its producer, not a claim that this UI queried a DB.
export function verdict(report) {
  if (!report) return { label: 'Not run', tone: 'pending' };
  if (report.units.some(unit => unit.status === 'failed' || unit.checks.some(check => check.status === 'failed'))) return { label: 'Checks failed', tone: 'failed' };
  const requiredUnits = report.scope?.unitIds ?? unitIds;
  if (requiredUnits.every(unitId => unitStatus(report, unitId) === 'passed')) return { label: report.scope ? 'In-scope checks passed' : 'Reported checks passed', tone: 'passed' };
  return { label: report.scope ? 'Run evidence incomplete' : 'Partial evidence', tone: 'working' };
}
