import { validateReport, unitStatus, verdict } from './evidence.mjs';

const app = document.querySelector('#app');
const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char]);
const formatCount = value => value === undefined ? '—' : value.toLocaleString();
const tabs = ['Estate map', 'Rationalize', 'Document model', 'Migration', 'Parity'];
const navIcons = ['<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/><path d="M7 10v7h7M14 7h7M17.5 3.5v7"/>', '<path d="m8 5-5 7 5 7m8-14 5 7-5 7m-3-16-2 18"/>', '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v7c0 4 16 4 16 0V5M4 12v7c0 4 16 4 16 0v-7"/>', '<path d="M4 19V9m8 10V4m8 15v-6M2 21h20"/>', '<path d="m9 12 2 2 4-4M12 3l8 3v6c0 5-8 9-8 9s-8-4-8-9V6Z"/>'];
const navIcon = index => `<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">${navIcons[index]}</svg>`;
const state = { tab: 0, selected: 'customers', model: 'customers', parity: 'customers', overlay: false, search: '', report: null, reportOrigin: 'None', notice: '', source: null, presenter: false };
let estate;
let sourceOpenerIndex = 0;
try {
  const response = await fetch('./estate.json');
  if (!response.ok) throw new Error('The estate build is not available.');
  estate = await response.json();
  try { const storedReport = localStorage.getItem('ow-estate-report'); if (storedReport) { state.report = validateReport(JSON.parse(storedReport)); state.reportOrigin = 'Saved in this browser'; } } catch { try { localStorage.removeItem('ow-estate-report'); } catch {} }
  render();
  // A saved browser import remains selected until the viewer explicitly refreshes.
  if (!state.report) await refreshEvidence(false);
} catch (error) { app.innerHTML = `<main class="error-page"><h1>Estate unavailable</h1><p>${escapeHtml(error.message)}</p><p>Run npm run build, then reload.</p></main>`; }

function badge(status = 'pending', text) { return `<span class="badge ${escapeHtml(status)}"><i></i>${escapeHtml(text ?? ({ pending: 'Not run', working: 'In progress', blocked: 'Blocked', passed: 'Passed', failed: 'Failed', untested: 'Not tested' }[status] ?? status))}</span>`; }
function sourceLink(sourcePath, label = 'View source') { return `<button class="text-link" data-source="${escapeHtml(sourcePath)}">${escapeHtml(label)} ↗</button>`; }
function reportMeta() { return state.report ? `${state.report.scope ? `${escapeHtml(state.report.scope.label)} · ` : ''}${escapeHtml(state.report.runId)} · ${escapeHtml(new Date(state.report.generatedAt).toLocaleString())}` : 'No run evidence loaded'; }
function heading(eyebrow, title, description) { return `<div class="section-heading"><div><h1>${title}</h1><p class="description">${description}</p></div></div>`; }

function render() {
  const graphScrollLeft = document.querySelector('.graph-scroll')?.scrollLeft ?? 0;
  const graphScrollTop = document.querySelector('.graph-scroll')?.scrollTop ?? 0;
  const result = verdict(state.report);
  document.body.classList.toggle('presenter', state.presenter);
  app.innerHTML = `<header class="topbar"><div class="toolbar-title"><a class="mobile-brand" href="#"><img src="./icon-192.png" alt="OtterWorks" width="30" height="30"></a><span>OtterWorks</span><span class="breadcrumb-divider">/</span><span>Billing modernization</span><span class="breadcrumb-divider">/</span><strong>${tabs[state.tab]}</strong></div><div class="top-actions"><span class="private-label">Read-only workspace</span><button id="presenter" class="dark-button" aria-pressed="${state.presenter}">${state.presenter ? 'Exit presentation' : 'Present'}</button></div></header>
    <div class="workspace"><aside class="sidebar"><a class="brand sidebar-brand" href="#"><img src="./icon-192.png" alt="" width="32" height="32"><span>OtterWorks</span></a><div class="workspace-identity"><span class="workspace-symbol">${navIcon(0)}</span><div><strong>Estate Explorer</strong><span>Billing modernization</span></div></div><p class="sidebar-label">WORKSPACE</p><nav aria-label="Demo chapters">${tabs.map((tab, index) => `<button data-tab="${index}" class="nav-item ${state.tab === index ? 'active' : ''}" ${state.tab === index ? 'aria-current="page"' : ''}>${navIcon(index)}<span>${tab}</span><span class="nav-number">0${index + 1}</span></button>`).join('')}</nav><div class="sidebar-bottom"><p class="sidebar-label">BILLING APPLICATIONS</p><a class="application-link" href="https://otterworks-on-oracle--lnqpkio8.preview.devinapps.com/billing" target="_blank" rel="noopener noreferrer">OtterWorks on Oracle <span>↗</span></a><a class="application-link" href="https://otterworks-on-atlas--jvgq9kby.preview.devinapps.com/billing" target="_blank" rel="noopener noreferrer">OtterWorks on Atlas <span>↗</span></a><a class="session-link" href="https://partner-workshops.devinenterprise.com/sessions/3146cf12516c4c5a82895b96b6116a0a" target="_blank" rel="noopener noreferrer">Open migration session ↗</a></div></aside>
    <main><div class="context-bar"><span>Source-linked estate inventory</span><div>${badge(result.tone, result.label)}<span class="report-label">${reportMeta()}</span></div></div>
    ${state.notice ? `<div class="notice" role="status">${escapeHtml(state.notice)}<button id="dismiss" aria-label="Dismiss notice">×</button></div>` : ''}
    ${[estateView, rationalizeView, modelView, migrationView, parityView][state.tab]()}
    <footer><span>Source snapshot <code>${estate.sourceCommit.slice(0, 8)}</code> · Static repository analysis, not live telemetry</span><a href="https://partner-workshops.devinenterprise.com/sessions/c0190ca9537c438d89dfc11853d0e0a6" target="_blank" rel="noopener noreferrer">Request changes ↗</a></footer></main></div>
    ${state.source ? sourceDialog() : ''}`;
  bindEvents();
  const graphScroll = document.querySelector('.graph-scroll');
  if (graphScroll) {
    graphScroll.scrollLeft = graphScrollLeft;
    graphScroll.scrollTop = graphScrollTop;
  }
}

function estateView() {
  const selected = estate.nodes.find(node => node.id === state.selected);
  const selectedLinks = estate.edges.filter(edge => edge[0] === selected.id || edge[1] === selected.id);
  const search = state.search.trim().toLowerCase();
  const visible = node => !search || `${node.title} ${node.subtitle} ${node.kind}`.toLowerCase().includes(search);
  return `${heading('01 / UNDERSTAND', 'Estate map', 'Explore the billing application, its data stores, and the dependencies behind every migration decision.')}
    <div class="metrics"><div><b>${estate.nodes.length}</b><span>mapped components</span></div><div><b>3</b><span>data platforms</span></div><div><b>155</b><span>customer columns</span></div><div><b>4</b><span>migration domains</span></div></div>
    <section class="map-layout"><div class="graph-panel"><div class="panel-toolbar"><div class="map-title"><span class="live-dot"></span>Dependency map <small>SOURCE-DERIVED</small></div><div class="map-tools"><input id="search" aria-label="Find a component" placeholder="Find a component…" value="${escapeHtml(state.search)}"><label class="toggle"><input id="overlay" type="checkbox" ${state.overlay ? 'checked' : ''}> Dead-code review</label></div></div>
    <div class="graph-scroll"><svg class="estate-graph" viewBox="0 0 1080 640" role="group" aria-label="Interactive legacy dependency map"><defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0 0L10 5L0 10Z" fill="currentColor"/></marker><pattern id="dots" width="20" height="20" patternUnits="userSpaceOnUse"><circle cx="1" cy="1" r="0.8" fill="#d4dce5"/></pattern></defs><rect width="1080" height="640" fill="url(#dots)"/>
    ${estate.edges.map(([fromId, toId, label]) => { const from = estate.nodes.find(node => node.id === fromId); const to = estate.nodes.find(node => node.id === toId); const horizontal = from.y === to.y; const forward = to.x > from.x; const x1 = from.x + (horizontal ? (forward ? 220 : 0) : 110); const y1 = from.y + (horizontal ? 45 : (to.y > from.y ? 90 : 0)); const x2 = to.x + (horizontal ? (forward ? 0 : 220) : 110); const y2 = to.y + (horizontal ? 45 : (to.y > from.y ? 0 : 90)); return `<g class="edge ${selectedLinks.some(edge => edge[0] === fromId && edge[1] === toId) ? 'highlight' : ''}"><path d="M${x1},${y1} L${x2},${y2}" marker-end="url(#arrow)"/><title>${escapeHtml(`${from.title} → ${to.title}: ${label}`)}</title></g>`; }).join('')}
    ${estate.nodes.map(node => `<g role="button" tabindex="0" aria-label="Inspect ${escapeHtml(node.title)}" aria-pressed="${selected.id === node.id}" data-node="${node.id}" class="graph-node ${node.id === selected.id ? 'selected' : ''} ${state.overlay && node.candidate ? 'candidate' : ''} ${!visible(node) ? 'dimmed' : ''}" transform="translate(${node.x},${node.y})"><rect width="220" height="90" rx="3"/><rect class="node-accent" width="4" height="90"/><text class="node-kind" x="16" y="22">${escapeHtml(node.kind.toUpperCase())}</text><circle class="status-dot ${unitStatus(state.report, node.unit)}" cx="202" cy="18" r="4"/><text class="node-title" x="16" y="45">${escapeHtml(node.title)}</text><text class="node-subtitle" x="16" y="67">${escapeHtml(node.subtitle)}</text>${state.overlay && node.candidate ? '<text class="candidate-mark" x="15" y="84">REVIEW BEFORE RETIRING</text>' : ''}</g>`).join('')}</svg></div>
    <div class="map-legend"><span><i class="legend-dot blue"></i>Application / logic / data</span><span><i class="legend-dot amber"></i>Retirement review</span><span>Click a node to inspect its evidence</span></div></div>
    <aside class="detail-panel"><div class="inspector-overview"><p class="eyebrow">SELECTED COMPONENT</p><span class="kind-label">${escapeHtml(selected.kind)}</span><h2 id="component-title" tabindex="-1">${escapeHtml(selected.title)}</h2><p>${escapeHtml(selected.summary)}</p>${sourceLink(selected.path, 'Inspect repository evidence')}<p class="source-path">${escapeHtml(selected.path)}</p></div><div class="inspector-status"><div class="detail-section"><span class="eyebrow">MIGRATION STATE</span>${badge(unitStatus(state.report, selected.unit))}<small>${selected.unit === 'batch' ? 'Batch is mapped for context; no migration evidence is attached.' : 'Driven by imported run evidence, never by animation.'}</small></div><div class="risk-box"><strong>What must not break</strong><p>${escapeHtml(selected.risk)}</p></div></div><div class="detail-section inspector-connections"><span class="eyebrow">CONNECTED COMPONENTS</span>${selectedLinks.length ? selectedLinks.map(edge => { const other = estate.nodes.find(node => node.id === (edge[0] === selected.id ? edge[1] : edge[0])); return `<button data-node="${other.id}" class="connection">${escapeHtml(other.title)} <span>↗</span></button>`; }).join('') : '<p>No edges mapped in this view.</p>'}</div></aside></section>`;
}

function rationalizeView() {
  return `${heading('02 / RATIONALIZE', 'Retirement review', 'Review low-reachability code without losing active behavior. Static findings are not permission to delete.')}
    <div class="callout"><strong>No code has been certified dead.</strong><span>Confirm dynamic callers, schedules and production usage before retirement.</span></div>
    <div class="rational-grid"><section class="card"><div class="card-heading"><span class="tile-number">01</span><div><p class="eyebrow">STATIC REACHABILITY</p><h2>Shared utility candidates</h2></div></div><p>Only the function definition file is excluded. Calls in the scanned SQL, Python, shell, Perl and text files are counted.</p><table><thead><tr><th>Function</th><th>External static references</th><th>Decision</th></tr></thead><tbody>${estate.candidates.map(candidate => `<tr><td><code>${candidate.name}</code></td><td>${candidate.callers.length}</td><td>${candidate.callers.length ? 'Keep · callers found' : 'Review candidate'}</td></tr>`).join('')}</tbody></table><p class="muted">Scope: services/legacy-billing + etl/legacy-extra · ${estate.candidates[0].filesScanned} files. Dynamic and external callers are unverified.</p>${sourceLink('services/legacy-billing/db/oracle/packages/01_pkg_util.sql')}<div class="risk-box"><strong>Keep the shared package</strong><p>f_md5_uuid has known billing callers. Do not remove the entire package to retire an unused helper.</p></div></section>
    <section class="card"><div class="card-heading"><span class="tile-number">02</span><div><p class="eyebrow">DUPLICATE ORCHESTRATION</p><h2>One chain, two entry paths</h2></div></div><div class="mini-flow"><span>Cron jobs</span><b>↘</b><span>Ingest → parse → finance</span><b>↗</b><span>Sunday wrapper</span></div><p>The wrapper sleeps between jobs and suppresses failures. It is <strong>still scheduled</strong>, so it is not dead.</p><ul class="check-list"><li>Replace the Sunday schedule explicitly</li><li>Prove report and retry parity</li><li>Retire only after owner approval</li></ul>${sourceLink('etl/legacy-extra/run_all.sh', 'Inspect batch wrapper')}<br>${sourceLink('etl/legacy-extra/crontab', 'Inspect schedule')}</section></div>
    <section class="wide-note"><strong>Rationalization changes migration scope.</strong><p>Keep the active application and finance path. Review low-reachability helpers. Leave uncovered dependencies visible.</p><button class="primary-button" data-tab="2">See the document model →</button></section>`;
}

function unitSelector(attribute, selectedId) { return `<div class="segmented" role="group" aria-label="Select domain">${Object.entries(estate.models).map(([id, model]) => `<button data-${attribute}="${id}" class="${selectedId === id ? 'active' : ''}" aria-pressed="${selectedId === id}">${escapeHtml(model.title)}</button>`).join('')}</div>`; }
function codePanel(title, subtitle, value, variant = '') { return `<section class="code-panel ${variant}"><header><span>${title}</span><small>${subtitle}</small></header><pre><code>${escapeHtml(JSON.stringify(value, null, 2))}</code></pre></section>`; }
function modelView() {
  const model = estate.models[state.model];
  return `${heading('03 / REMODEL', 'Document models', 'Review how relational data becomes application-shaped documents. These examples illustrate the proposed design.')}${unitSelector('model', state.model)}
    <div class="model-meta"><div><p class="eyebrow">SOURCE TABLES</p><div class="chips">${model.from.map(name => `<code>${escapeHtml(name)}</code>`).join('')}</div></div><span class="badge working">Proposed model · illustrative record</span></div>
    <div class="compare-grid">${codePanel('RELATIONAL / KEY-VALUE', 'Legacy shape · example only', model.legacy)}<div class="transform-arrow">→</div>${codePanel('MONGODB DOCUMENT', 'Proposed shape · not a migrated record', model.target, 'target')}</div>
    <div class="transforms">${model.moves.map((move, index) => `<div><span>0${index + 1}</span><p>${escapeHtml(move)}</p></div>`).join('')}</div><p class="muted">These records explain a modeling decision. Only the Parity screen displays samples supplied by a run report.</p>`;
}

function evidenceToolbar() { return `<div class="evidence-toolbar"><div><strong>Run evidence</strong><span>${reportMeta()} · ${escapeHtml(state.reportOrigin)}</span></div><div><button id="refresh" class="secondary-button">Refresh evidence</button><label class="primary-button import-button" tabindex="0" role="button">Import JSON<input id="report-file" type="file" accept=".json,application/json"></label>${state.report ? '<button id="clear" class="text-link">Clear browser copy</button>' : ''}</div></div><p class="evidence-disclosure">Producer-supplied snapshots, not independent database queries. Acceptance comes from the named reconciliation checks. Import sanitized data only; imported files stay in this browser.</p>`; }
function runUnits() { return estate.units.filter(unit => !state.report?.scope || state.report.scope.unitIds.includes(unit.id)); }
function scopeBanner() {
  if (!state.report?.scope) return '';
  const outside = estate.units.filter(unit => !state.report.scope.unitIds.includes(unit.id));
  return `<section class="scope-banner"><div><p class="eyebrow">PRODUCER-DECLARED RUN SCOPE</p><h2>${escapeHtml(state.report.scope.label)}</h2><p>Acceptance applies to this run, not the entire estate.</p></div>${outside.length ? `<div class="outside-scope"><strong>Outside this run</strong><p>${outside.map(unit => { const evidence = state.report.units.find(item => item.id === unit.id); const failed = evidence?.status === 'failed' || evidence?.checks.some(check => check.status === 'failed'); return `<button class="text-link" data-parity="${unit.id}">${escapeHtml(unit.title)} ↗ ${failed ? badge('failed', 'Reported failure') : ''}</button>`; }).join(' · ')}</p><span>No migration or parity claim for these domains. Any reported findings remain inspectable.</span></div>` : ''}</section>`;
}
function migrationView() {
  const visibleUnits = runUnits();
  const passedCount = visibleUnits.filter(unit => unitStatus(state.report, unit.id) === 'passed').length;
  return `${heading('04 / EXECUTE IN PARALLEL', 'Migration status', 'Track the declared billing run by domain, with acceptance checks linked to the producer’s evidence.')}${evidenceToolbar()}
    ${scopeBanner()}<section class="progress-summary"><div><strong>${passedCount}<span> / ${visibleUnits.length}</span></strong><p>${state.report?.scope ? 'in-scope domains' : 'estate domains'} reported passed</p></div><div class="progress-track"><div style="width:${passedCount / visibleUnits.length * 100}%"></div></div><p>Measured acceptance checks.<br>Open each domain’s evidence.</p></section>
    <div class="unit-grid">${visibleUnits.map((unit, index) => { const evidence = state.report?.units.find(item => item.id === unit.id); const checks = evidence?.checks ?? []; return `<section class="card unit-card"><div class="unit-top"><span class="tile-number">0${index + 1}</span>${badge(unitStatus(state.report, unit.id))}</div><h2>${unit.title}</h2><p>${unit.source}</p><div class="migration-arrow">↓</div><strong class="target-name">${unit.target}</strong><p class="scope">${unit.scope}</p><div class="check-metric"><b>${checks.length ? `${checks.filter(check => check.status === 'passed').length} / ${checks.length}` : '—'}</b><span>${checks.length ? 'reported checks passed' : 'No checks supplied'}</span></div><button class="text-link" data-parity="${unit.id}">Inspect parity →</button></section>`; }).join('')}</div>`;
}

function parityView() {
  const visibleUnits = estate.units;
  const unit = estate.units.find(unit => unit.id === state.parity);
  const evidence = state.report?.units.find(item => item.id === state.parity);
  const behaviorCheck = unit.id === 'billing' ? evidence?.checks.find(check => check.name.toLowerCase().includes('app parity')) : null;
  return `${heading('05 / VERIFY', 'Oracle & Atlas parity', 'Compare application responses and reconciliation checks within the declared run’s coverage.')}${evidenceToolbar()}${scopeBanner()}
    <div class="segmented" role="group" aria-label="Select parity unit">${visibleUnits.map(item => `<button data-parity="${item.id}" class="${state.parity === item.id ? 'active' : ''}" aria-pressed="${state.parity === item.id}">${item.title}${state.report?.scope && !state.report.scope.unitIds.includes(item.id) ? ' · outside run' : ''}</button>`).join('')}</div>
    <div class="parity-heading"><div><h2>${unit.title}</h2><p>${escapeHtml(state.report?.sourceLabel ?? 'Legacy estate')} → ${escapeHtml(state.report?.targetLabel ?? 'MongoDB Atlas')}</p></div>${badge(evidence?.status)}</div>
    ${behaviorCheck ? `<section class="behavior-proof ${escapeHtml(behaviorCheck.status)}"><span>REPORTED APPLICATION COMPARISON</span><strong>${escapeHtml(behaviorCheck.detail ?? behaviorCheck.name)}</strong><p>${escapeHtml(behaviorCheck.name)}</p></section>` : ''}
    ${!evidence ? '<div class="empty-state"><div class="empty-icon">⇄</div><h2>Waiting for run evidence</h2><p>Nothing has been marked as passing. Load a reconciliation report to compare the old and new system.</p></div>' : `<div class="compare-grid parity-compare">${codePanel(escapeHtml(state.report.sourceLabel), 'Producer-supplied source sample', evidence.sourceSample ?? { evidence: 'No source sample supplied' })}<div class="transform-arrow">⇄</div>${codePanel(escapeHtml(state.report.targetLabel), 'Producer-supplied target sample', evidence.targetSample ?? { evidence: 'No target sample supplied' }, 'target')}</div><section class="card checks"><h2>Reconciliation checks</h2>${evidence.checks.length ? `<table><thead><tr><th>Check</th><th>Result</th><th>Evidence / coverage</th></tr></thead><tbody>${evidence.checks.map(check => `<tr><td>${escapeHtml(check.name)}</td><td>${badge(check.status)}</td><td>${escapeHtml(check.detail ?? 'No detail supplied')}</td></tr>`).join('')}</tbody></table>` : '<p>No checks supplied. This unit is not verified.</p>'}${evidence.evidenceUrl ? `<a class="text-link" href="${escapeHtml(evidence.evidenceUrl)}" target="_blank" rel="noopener noreferrer">Open producer evidence ↗</a>` : '<p class="muted">No external evidence link supplied.</p>'}</section><details class="record-accounting"><summary>Mapped record totals — not a parity equality test</summary><p>Mapping can change record grain. The named reconciliation checks, not a comparison of these totals, determine acceptance.</p><div><section><b>${formatCount(evidence.sourceCount)}</b><span>${escapeHtml(evidence.sourceCountLabel ?? 'Producer source total · grain not specified')}</span></section><section><b>${formatCount(evidence.targetCount)}</b><span>${escapeHtml(evidence.targetCountLabel ?? 'Producer target total · grain not specified')}</span></section></div></details>`}
    <div class="callout neutral"><strong>This screen does not execute the application.</strong><span>For the live old/new application flow, <a href="https://partner-workshops.devinenterprise.com/sessions/3146cf12516c4c5a82895b96b6116a0a" target="_blank" rel="noopener noreferrer">open the migration session ↗</a>. Imported checks describe only the coverage their producer supplied.</span></div>`;
}

function sourceDialog() {
  const sourcePath = state.source;
  const sourceUrl = `https://github.com/Cognition-Partner-Workshops/otterworks/blob/${estate.sourceCommit}/${sourcePath}`;
  return `<div class="modal-backdrop"><section class="source-dialog" role="dialog" aria-modal="true" aria-labelledby="source-title"><header><div><p class="eyebrow">REPOSITORY EVIDENCE · ${estate.sourceCommit.slice(0, 8)}</p><h2 id="source-title">${escapeHtml(sourcePath)}</h2></div><button id="close-source" aria-label="Close source">×</button></header><p>Source is pinned to this app’s build commit; it is not a runtime trace.</p><a class="primary-button" href="${sourceUrl}" target="_blank" rel="noopener noreferrer">Open exact source on GitHub ↗</a>${estate.sources[sourcePath] ? `<pre><code>${escapeHtml(estate.sources[sourcePath])}</code></pre>` : '<p>Open the repository link to inspect this file.</p>'}</section></div>`;
}

async function refreshEvidence(showNotice = true) {
  try {
    const response = await fetch('./evidence.json', { cache: 'no-store' });
    if (response.status === 404) { if (showNotice) state.notice = 'No server report yet. Import a sanitized JSON report or wait for the migration run.'; }
    else { if (!response.ok) throw new Error('Could not load server evidence.'); const report = validateReport(await response.json()); if (showNotice) { try { localStorage.removeItem('ow-estate-report'); } catch {} } state.report = report; state.reportOrigin = 'Migration run file'; if (showNotice) state.notice = 'Loaded the latest server evidence.'; }
  } catch (error) { state.notice = `Evidence not updated: ${error.message}`; }
  render();
}

function bindEvents() {
  document.querySelectorAll('[data-tab]').forEach(button => button.onclick = () => { state.tab = Number(button.dataset.tab); render(); });
  document.querySelectorAll('[data-node]').forEach(button => {
    const selectNode = () => {
      const restoreFocus = document.activeElement === button;
      const fromGraph = button.classList.contains('graph-node');
      state.selected = button.dataset.node;
      render();
      if (restoreFocus) {
        const selector = fromGraph ? `.graph-node[data-node="${state.selected}"]` : '#component-title';
        document.querySelector(selector)?.focus({ preventScroll: fromGraph });
      }
    };
    button.onclick = selectNode;
    button.onkeydown = event => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        // SVG nodes are focusable but do not implement HTMLElement.click().
        selectNode();
      }
    };
  });
  document.querySelectorAll('[data-model]').forEach(button => button.onclick = () => { state.model = button.dataset.model; render(); });
  document.querySelectorAll('[data-parity]').forEach(button => button.onclick = () => { state.parity = button.dataset.parity; state.tab = 4; render(); });
  document.querySelectorAll('[data-source]').forEach((button, index) => button.onclick = () => { sourceOpenerIndex = index; state.source = button.dataset.source; render(); document.querySelector('#close-source')?.focus(); });
  document.querySelector('#close-source')?.addEventListener('click', closeSource);
  document.querySelector('#presenter').onclick = () => { state.presenter = !state.presenter; render(); };
  document.querySelector('#dismiss')?.addEventListener('click', () => { state.notice = ''; render(); });
  document.querySelector('#overlay')?.addEventListener('change', event => { state.overlay = event.target.checked; render(); });
  document.querySelector('#search')?.addEventListener('input', event => { const selection = event.target.selectionStart; state.search = event.target.value; render(); const input = document.querySelector('#search'); input.focus(); input.setSelectionRange(selection, selection); });
  document.querySelector('#refresh')?.addEventListener('click', () => refreshEvidence());
  document.querySelector('#clear')?.addEventListener('click', () => { state.report = null; state.reportOrigin = 'None'; try { localStorage.removeItem('ow-estate-report'); } catch {} state.notice = 'Browser evidence cleared. Refresh can reload the server report.'; render(); });
  const importLabel = document.querySelector('.import-button');
  importLabel?.addEventListener('keydown', event => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); document.querySelector('#report-file').click(); } });
  document.querySelector('#report-file')?.addEventListener('change', async event => {
    try { const file = event.target.files[0]; if (!file) return; if (file.size > 2_000_000) throw new Error('Report is larger than 2 MB.'); const report = validateReport(JSON.parse(await file.text())); state.report = report; state.reportOrigin = 'Imported in this browser'; try { localStorage.setItem('ow-estate-report', JSON.stringify(report)); state.notice = 'Evidence imported and saved in this browser only.'; } catch { state.notice = 'Evidence imported for this page; browser storage is unavailable.'; } }
    catch (error) { state.notice = `Import rejected: ${error.message}`; }
    render();
  });
}
function closeSource() { state.source = null; render(); document.querySelectorAll('[data-source]')[sourceOpenerIndex]?.focus(); }
document.addEventListener('keydown', event => {
  if (state.source) {
    if (event.key === 'Escape') closeSource();
    if (event.key === 'Tab') { const focusables = [...document.querySelector('.source-dialog').querySelectorAll('button,a')]; const first = focusables[0]; const last = focusables.at(-1); if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); } else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); } }
    return;
  }
  if (event.target.closest('input,textarea,select') || event.ctrlKey || event.metaKey || event.altKey) return;
  if (/^[1-5]$/.test(event.key)) { state.tab = Number(event.key) - 1; render(); }
});
