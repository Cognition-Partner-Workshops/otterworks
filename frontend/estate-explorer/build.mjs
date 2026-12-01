import { mkdir, readFile, writeFile, cp, readdir } from 'node:fs/promises';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
import { nodes, edges, units, models } from './catalog.mjs';

const appRoot = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(appRoot, '../..');
const sourceCommit = execFileSync('git', ['rev-parse', 'HEAD'], { cwd: repoRoot, encoding: 'utf8' }).trim();
const outputRoot = path.join(appRoot, 'dist');
await mkdir(outputRoot, { recursive: true });
const sourcePaths = [...new Set([...nodes.map(node => node.path), ...edges.map(edge => edge[3]), 'etl/legacy-extra/crontab'])];
const sources = {};
for (const sourcePath of sourcePaths) sources[sourcePath] = await readFile(path.join(repoRoot, sourcePath), 'utf8');
const scanPaths = [];
async function collectFiles(directory) {
  for (const entry of await readdir(path.join(repoRoot, directory), { withFileTypes: true })) {
    const entryPath = `${directory}/${entry.name}`;
    if (entry.isDirectory() && !['__pycache__', '.venv', 'node_modules', 'reports'].includes(entry.name)) await collectFiles(entryPath);
    else if (entry.isFile() && /\.(sql|py|sh|ksh|pl|txt)$/.test(entry.name)) scanPaths.push(entryPath);
  }
}
await collectFiles('services/legacy-billing');
await collectFiles('etl/legacy-extra');
const utilPath = 'services/legacy-billing/db/oracle/packages/01_pkg_util.sql';
const candidateNames = ['f_code_desc', 'f_dt2str', 'f_str2dt'];
const candidates = [];
for (const candidateName of candidateNames) {
  const callers = [];
  for (const sourcePath of scanPaths.filter(sourcePath => sourcePath !== utilPath)) {
    const contents = await readFile(path.join(repoRoot, sourcePath), 'utf8');
    contents.split('\n').forEach((line, index) => {
      if (new RegExp(`\\b${candidateName}\\s*\\(`, 'i').test(line.replace(/--.*$/, '').replace(/^\s*#.*/, ''))) callers.push({ path: sourcePath, line: index + 1 });
    });
  }
  candidates.push({ name: candidateName, callers, scope: 'services/legacy-billing + etl/legacy-extra', filesScanned: scanPaths.length });
}
await writeFile(path.join(outputRoot, 'estate.json'), JSON.stringify({ sourceCommit, nodes, edges, units, models, sources, candidates }, null, 2));
for (const filename of ['index.html', 'styles.css', 'app.mjs', 'evidence.mjs', 'icon.svg', 'icon-192.png', 'icon-512.png', 'manifest.webmanifest']) await cp(path.join(appRoot, filename), path.join(outputRoot, filename));
await writeFile(path.join(outputRoot, 'styles.css'), `${await readFile(path.join(appRoot, 'styles.css'), 'utf8')}\n${await readFile(path.join(appRoot, 'product.css'), 'utf8')}`);
console.log(`Built estate explorer from ${sourceCommit.slice(0, 8)}; ${nodes.length} nodes, ${scanPaths.length} files scanned.`);
