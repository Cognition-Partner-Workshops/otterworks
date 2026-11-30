import http from 'node:http';
import { readFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
import { validateReport } from './evidence.mjs';

const appRoot = path.dirname(fileURLToPath(import.meta.url));
const publicRoot = path.join(appRoot, 'dist');
const allowedFiles = new Set(['index.html', 'styles.css', 'app.mjs', 'evidence.mjs', 'estate.json', 'icon.svg', 'icon-192.png', 'icon-512.png', 'manifest.webmanifest']);
const contentTypes = { '.html': 'text/html; charset=utf-8', '.css': 'text/css', '.mjs': 'text/javascript', '.json': 'application/json', '.svg': 'image/svg+xml', '.png': 'image/png', '.webmanifest': 'application/manifest+json' };
const port = Number(process.env.PORT ?? 4173);
http.createServer(async (request, response) => {
  response.setHeader('X-Content-Type-Options', 'nosniff');
  response.setHeader('Referrer-Policy', 'no-referrer');
  response.setHeader('Cache-Control', 'no-store');
  response.setHeader('Content-Security-Policy', "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'");
  if (request.method !== 'GET' && request.method !== 'HEAD') { response.writeHead(405).end(); return; }
  let requestPath;
  try { requestPath = new URL(request.url, 'http://localhost').pathname; }
  catch { response.writeHead(400).end('Invalid request target'); return; }
  const filename = requestPath === '/' ? 'index.html' : requestPath.slice(1);
  if (filename === 'evidence.json') {
    try {
      const reportPath = path.resolve(appRoot, '../../.migration/booth/evidence.json');
      const report = validateReport(JSON.parse(await readFile(reportPath, 'utf8')));
      response.writeHead(200, { 'Content-Type': 'application/json' });
      response.end(request.method === 'HEAD' ? undefined : JSON.stringify(report));
    } catch (error) {
      response.writeHead(error.code === 'ENOENT' ? 404 : 422).end('No valid migration report available');
    }
    return;
  }
  if (!allowedFiles.has(filename)) { response.writeHead(404).end('Not found'); return; }
  try {
    const body = await readFile(path.join(publicRoot, filename));
    response.writeHead(200, { 'Content-Type': contentTypes[path.extname(filename)] });
    response.end(request.method === 'HEAD' ? undefined : body);
  } catch { response.writeHead(503).end('Build the app first: npm run build'); }
}).listen(port, '0.0.0.0', () => console.log(`Estate Explorer ready on port ${port}`));
