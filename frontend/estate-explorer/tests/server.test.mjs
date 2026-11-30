import test from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import http from 'node:http';
import { once } from 'node:events';

test('malformed request targets return 400 without stopping the server', async testContext => {
  const port = 4181;
  const server = spawn(process.execPath, ['server.mjs'], { cwd: new URL('..', import.meta.url), env: { ...process.env, PORT: String(port) }, stdio: ['ignore', 'pipe', 'pipe'] });
  testContext.after(() => server.kill());
  await once(server.stdout, 'data');
  const requestStatus = requestPath => new Promise(resolve => {
    const request = http.get({ hostname: '127.0.0.1', port, path: requestPath }, response => { response.resume(); resolve(response.statusCode); });
    request.on('error', error => resolve(error.code));
  });
  assert.equal(await requestStatus('http://['), 400);
  assert.equal(await requestStatus('/not-a-public-file'), 404);
});
