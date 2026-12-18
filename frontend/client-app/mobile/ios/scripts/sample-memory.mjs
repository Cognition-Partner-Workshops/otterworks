import { execFileSync, spawn, spawnSync } from 'node:child_process';
import { once } from 'node:events';
import { createServer } from 'node:http';

const [udid, command, ...args] = process.argv.slice(2);
const mib = 1024 ** 2;
const peakBudget = { app: 100, total: 256 };
const growthBudget = { app: 24, total: 48 };
const stages = ['launch', 'login'];
for (let cycle = 1; cycle <= 12; cycle++) {
  stages.push(`files/${cycle}`, `editor/${cycle}`, `return/${cycle}`);
}

const results = new Map();
let pid;
let phase;
let sampleError;
let complete = false;

const simulator = (...args) => execFileSync('xcrun', ['simctl', 'spawn', udid, ...args], {
  encoding: 'utf8', timeout: 5_000,
});
const appPid = () => simulator('launchctl', 'list')
  .match(/^(\d+)\s+\d+\s+UIKitApplication:com\.otterworks\.app\[/m)?.[1];
const format = bytes => (bytes / mib).toFixed(2);

function sample() {
  pid ??= appPid();
  if (!pid) return;
  const domain = simulator('launchctl', 'print', `pid/${pid}`);
  // The app's launchd domain lists its WebKit XPC processes, not those of other apps.
  const helpers = [...domain.matchAll(/^\s*(\d+)\s+-\s+com\.apple\.WebKit\.(WebContent|Networking|GPU)\./gm)];
  const pids = [pid, ...new Set(helpers.map(match => match[1]))];
  const output = execFileSync('/usr/bin/footprint', ['--noCategories', '-f', 'bytes', ...pids], {
    encoding: 'utf8', timeout: 5_000,
  });
  const readings = new Map();
  let sampledPid;
  for (const line of output.split('\n')) {
    const header = line.match(/ \[(\d+)\]:/);
    if (header) sampledPid = header[1];
    const bytes = line.match(/^\s+phys_footprint:\s+(\d+) B$/);
    if (bytes) readings.set(sampledPid, Number(bytes[1]));
  }
  if (!pids.every(id => readings.get(id) > 0)) throw new Error('Missing physical footprint sample');

  const app = readings.get(pid);
  const total = pids.reduce((sum, id) => sum + readings.get(id), 0);
  const hasRenderer = helpers.some(match => match[2] === 'WebContent');
  const prior = results.get(phase);
  results.set(phase, {
    app, total, hasRenderer, count: (prior?.count ?? 0) + 1,
    peakApp: Math.max(app, prior?.peakApp ?? 0),
    peakTotal: Math.max(total, prior?.peakTotal ?? 0),
  });
}

function finishPhase() {
  sample();
  const result = results.get(phase);
  if (!result?.hasRenderer) throw new Error(`No app + WebContent sample at the end of ${phase}`);
  const { count, app, total, peakApp, peakTotal } = result;
  console.log(`MEMORY ${phase} samples=${count} peak_app=${format(peakApp)} peak_total=${format(peakTotal)} end_app=${format(app)} end_total=${format(total)} MiB`);
}

function checkBudgets() {
  const failures = [];
  const first = results.get('return/1');
  const last = results.get('return/12');
  const returns = stages.filter(stage => stage.startsWith('return/')).map(stage => results.get(stage));
  for (const [key, peakKey] of [['app', 'peakApp'], ['total', 'peakTotal']]) {
    const peak = Math.max(...Array.from(results.values(), result => result[peakKey]));
    const growth = Math.max(...returns.map(result => result[key])) - first[key];
    console.log(`MEMORY ${key} peak=${format(peak)} / ${peakBudget[key]} MiB; return growth first-to-last=${format(last[key] - first[key])} MiB, worst=${format(growth)} / ${growthBudget[key]} MiB`);
    if (peak > peakBudget[key] * mib || growth > growthBudget[key] * mib) failures.push(key);
  }
  return failures;
}

function reportLeaks() {
  const result = spawnSync('xcrun', ['simctl', 'spawn', udid, 'leaks', '--noContent', pid], {
    encoding: 'utf8', timeout: 25_000,
  });
  const match = result.stdout?.match(/(\d+) leaks? for (\d+) total leaked bytes/);
  if (!match) {
    console.log(`MEMORY native leak scan unavailable: ${result.error?.message || result.stderr?.trim() || `exit ${result.status}`}`);
    return [];
  }
  console.log(`MEMORY native ${match[0]}`);
  return Number(match[1]) > 0 ? ['native leaks'] : [];
}

const server = createServer((request, response) => {
  const next = request.url.slice(1);
  try {
    if (request.method !== 'POST' || next !== (stages[stages.indexOf(phase) + 1] ?? 'done') || complete) {
      throw new Error(`Unexpected checkpoint ${next} after ${phase}`);
    }
    if (sampleError) throw sampleError;
    if (phase) finishPhase();
    if (next === 'done') {
      if (appPid() !== pid) throw new Error('The app did not keep the same PID for the entire run');
      const failures = [...checkBudgets(), ...reportLeaks()];
      if (failures.length) throw new Error(`Memory checks failed: ${failures.join(', ')}`);
      complete = true;
      console.log('MEMORY budgets passed');
    }
    phase = next;
    response.end('OK');
  } catch (error) {
    console.error(`MEMORY ${error.message}`);
    response.writeHead(500).end(error.message);
  }
});

server.listen(0, '127.0.0.1');
await once(server, 'listening');
const timer = setInterval(() => {
  if (!phase || complete || sampleError) return;
  try {
    sample();
  } catch (error) {
    sampleError = error;
  }
}, 1000);

const test = spawn(command, args, {
  stdio: 'inherit',
  env: { ...process.env, TEST_RUNNER_IOS_MEMORY_PORT: String(server.address().port) },
});
try {
  const [code] = await once(test, 'exit');
  if (!complete) console.error('MEMORY did not complete all required checkpoints');
  process.exitCode = code !== 0 || !complete ? code || 1 : 0;
} finally {
  clearInterval(timer);
  server.close();
}
