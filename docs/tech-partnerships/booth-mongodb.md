# MongoDB booth demo: Oracle billing to Atlas with Devin (20 minutes)

The audience has never seen Devin, so every beat shows something a terminal assistant cannot do:
a shared, browser-based session; many sessions working in parallel; human approval gates; and
evidence a third party can re-run.

## What is running

| Thing | Where | Notes |
|---|---|---|
| Legacy Oracle `OW_BILLING` (NS=demo, 25,001 customers, 18,750 invoices) | EC2 `ow-tp-oracle-booth`, us-east-1 (Terraform `infrastructure/terraform/tp-oracle-billing`, workspace `booth-mongo`) | Reachable from Devin VMs only (140.232.64.0/24). Tagged `Expires`; destroy with `terraform destroy` |
| Billing app on Oracle | `:5101` (`BILLING_BACKEND=oracle`, read-only) | Started by `make booth-up` |
| Same billing app on Atlas | `:5102` (`BILLING_BACKEND=mongo`, Atlas `otterworks-demo` / `ow_tp_mmp_live`) | Started by `make booth-up` |
| Estate explorer | `frontend/estate-explorer` (PR #3557) | Reads only `.migration/booth/evidence.json` |
| Finished run evidence | `.migration/` on this branch, `docs/tech-partnerships/recon/booth/` | Recon harness results, loader records, app parity |

## Before the booth (T-30 min)

1. Open the booth session and run `make booth-up` with `BOOTH_ORACLE_HOST=<EC2 host> BOOTH_ORACLE_PORT=1521 BOOTH_ORACLE_USER=ow_billing`; both ports print `200`.
2. `make booth-parity` prints `{"requests": N, "identical": N, "different": 0}`.
3. Open tabs: DeepWiki for `Cognition-Partner-Workshops/otterworks`; the finished parent session and its child sessions/PRs; the two billing apps side by side; the estate explorer; the recon report `docs/tech-partnerships/recon/booth/U2/recon/recon.summary.md`.
4. Have a second laptop or browser profile signed in to the same Devin session for the multiplayer beat.

## Run of show

| Min | Beat | What to show | Line to say |
|---|---|---|---|
| 0-2 | The pain | `make tp-pain-mongodb NS=demo`: 155-column `CUSTOMER_MASTER`, the blast radius of one new field, the 156th field already hiding in the EAV table | "This is what every team with a 20-year-old billing schema lives with." |
| 2-5 | Understand | DeepWiki on the repo, then Ask Devin: "Which code reads CUSTOMER_MASTER and what breaks if I add a column?" | "Devin read the whole estate, not just the file you have open." |
| 5-8 | Rationalize | Estate explorer: dependency graph, no-caller findings with source links, what is out of scope (documents, files stay pending) | "Every 'dead' claim links to the code that proves it. Batch jobs on a schedule are not called dead." |
| 8-13 | Plan and parallelize | Start a parent session live from `make tp-run-branch TRACK=mongodb`; it writes the plan and stops for approval. Cut to the finished run: one child session per unit (reference, customers, invoices, billing core, app backend), each with its own PR, plus an independent verifier | "Five Devins worked at once, each in its own VM, each one checked by another." |
| 13-16 | Multiplayer and governance | Second browser joins the same session and types; the three human stops (plan, schema sign-off, cutover); the write guard refusing a database off `allowed_targets.json`; session ACU usage | "Devin cannot write anywhere you did not allow, and it cannot cut over production. Your principal does that." |
| 16-19:30 | Parity | Same tenant page on `:5101` (Oracle) and `:5102` (Atlas); `make booth-parity` live; recon summary; `make tp-break-oracle-mongodb NS=demo DRY_RUN=1` to show `$jsonSchema` refusing a legacy-shaped document | "Same app, same answers, different database. And the harness that proves it is one you can re-run." |
| 19:30-20 | Close | Estate explorer evidence screen (pending domains shown as pending); one-line boards tease: "for 500 apps this runs on a board" | |

## If something breaks

- EC2 Oracle unreachable: start local Oracle (`make oracle-billing-up && make oracle-billing-seed NS=demo`, about 15 minutes) and run `make booth-up` with no `BOOTH_ORACLE_*` overrides.
- Atlas unreachable: check the Atlas access list for the session VM's egress IP (`curl https://api.ipify.org`); the apps read only.
- Live parent session slow: skip to the finished run; the live start only has to reach the plan approval stop.

## Evidence rules

- Parity and recon numbers come from `scripts/booth/parity.py` and the recon harness only; the estate explorer never computes them.
- `make booth-evidence EVIDENCE_ROOT=docs/tech-partnerships/recon/booth RUN_ID=<run>` rebuilds `.migration/booth/evidence.json`; a unit is `passed` only when every harness result it names is PASS.
- The source is read-only and secrets are referenced by name only (`OW_TP_MMP_TARGET_URI`, `OW_TP_ORACLE_RO_DSN`).
