# OtterWorks Estate Explorer

A dependency-free, source-linked visual workspace for understanding and presenting the legacy billing estate. It does **not** migrate data, query databases, or independently certify parity.

## Run

Node.js 22 or later; no install, cloud credentials or database required.

```sh
cd frontend/estate-explorer
npm run build
npm start
```

The production server listens on port 4173 (`PORT` overrides it). Use a signed-in Devin browser preview or Devin App to share it, not a public tunnel. The app remains available while its managing session is retained; archiving or ending that session takes it offline.

Press **1–5** for chapters; presenter mode widens the canvas. Graph nodes and domain selectors are keyboard accessible. Search dims nonmatching nodes without hiding context.

## What is evidence

- The graph is a curated repository map, **not** a runtime dependency trace. Build output records the exact commit and linked source files.
- Static utility references are recomputed at build time within `services/legacy-billing` and `etl/legacy-extra`. No-caller results are candidates only; dynamic calls and external systems are not covered. The scheduled Sunday wrapper is explicitly not dead code.
- Document models use labeled illustrative records, not purported database records.
- Migration status and parity start **Not run**. No timers or controls manufacture progress. The browser shows only producer-supplied checks and samples and identifies their origin and timestamp.
- Documents/files can remain pending when a run covers billing only. A partial run never receives an estate-wide passing verdict. Source/target counts can have different grains; checks, not count equality, carry the producer's decision.

## Supply actual run evidence

Put a sanitized report at repository-root `.migration/booth/evidence.json`, then click **Refresh evidence**. The server validates the report on each request, so updating it does not require a rebuild. Alternatively, **Import JSON** validates and saves a report in this browser only, with a 2 MB limit. Imported content is escaped before rendering; evidence links require HTTPS and cannot contain credentials. Browser copy clearing does not delete the source run file.

```json
{
  "schemaVersion": 1,
  "runId": "your-run-id",
  "generatedAt": "2026-11-30T20:00:00Z",
  "sourceLabel": "Oracle billing",
  "targetLabel": "MongoDB Atlas",
  "units": [{
    "id": "customers",
    "status": "pending",
    "checks": [{"name": "Canonical value reconciliation", "status": "untested", "detail": "No run yet"}]
  }]
}
```

Unit IDs: `customers`, `invoices`, `documents`, `files`, `billing`. Statuses: `pending`, `working`, `blocked`, `passed`, `failed`. Check statuses: `passed`, `failed`, `untested`. A `passed` unit requires nonempty all-passing checks. Optional fields: `sourceCount`, `targetCount` (nonnegative safe integers), `sourceSample`, `targetSample` (objects), `evidenceUrl` (HTTPS). Omitted units remain pending. Counts must be computed by the run producer; never substitute expected counts for measured results.

An optional producer-declared `scope` makes the acceptance boundary explicit:

```json
{"scope":{"label":"Oracle billing migration","unitIds":["customers","invoices","billing"]}}
```

Every declared domain must pass before the UI says **In-scope checks passed**. Missing or unfinished declared domains prevent a pass; any reported failed check still takes precedence. Domains outside the declared scope are listed separately, with no migration/parity claim. Without `scope`, all five catalog domains remain required and the original partial-evidence behavior is unchanged. Scope is never inferred from pending status or from the mere presence of a subset of units.

Migration cards emphasize measured check results, not unequal counts with different grains. The parity screen keeps source/target totals in expandable **Mapped record totals — not a parity equality test** details. Producers can supply bounded `sourceCountLabel` and `targetCountLabel` strings per unit to explain the exact accounting grain. Counts never independently determine acceptance. The application-comparison callout displays the producer's check detail verbatim; it does not infer untested route or write coverage.

Do not put database URIs, credentials or unsanitized customer records in a report. The web UI is read-only with respect to the repository and databases; importing changes browser storage only.

## Verify

```sh
npm test
node --check app.mjs
npm run build
# Repository smoke gate:
make -C ../.. tp-smoke
```

The app is isolated from the golden application's runtime, Compose setup and datastore selection. No new third-party packages, infrastructure or scheduled tasks are added.
