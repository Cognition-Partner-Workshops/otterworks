# MongoDB booth demo: Oracle billing to Atlas with Devin (20 minutes)

The audience has never seen Devin, so every beat shows something a terminal assistant cannot do:
a shared, browser-based session; many sessions working in parallel; human approval gates; and
evidence a third party can re-run.

## What is running

| Thing | Where | Notes |
|---|---|---|
| Legacy Oracle `OW_BILLING` (NS=demo, 25,001 customers, 18,750 invoices) | EC2 `ow-tp-oracle-booth`, us-east-1 (Terraform `infrastructure/terraform/tp-oracle-billing`, workspace `booth-mongo`) | Reachable from Devin VMs only (140.232.64.0/24). Tagged `Expires`; destroy with `terraform destroy` |
| OtterWorks on Oracle | Devin App [OtterWorks on Oracle](https://otterworks-on-oracle--lnqpkio8.preview.devinapps.com/billing): the real client app (`:3101`) through api-gateway `:8101` to billing `:5101` | Started by `scripts/booth/otterworks-up.sh` after `make booth-up` |
| OtterWorks on Atlas | Devin App [OtterWorks on Atlas](https://otterworks-on-atlas--jvgq9kby.preview.devinapps.com/billing): the same build (`:3102`) through api-gateway `:8102` to billing `:5102` | Same script; sign in with any email and password (one demo tenant) |
| Billing service on Oracle (fallback) | Devin App [Booth billing on Oracle](https://booth-billing-oracle--ecct55zi.preview.devinapps.com) (`:5101`, `BILLING_BACKEND=oracle`, read-only) | Started by `make booth-up` |
| Billing service on Atlas (fallback) | Devin App [Booth billing on Atlas](https://booth-billing-atlas--d3tv4yfu.preview.devinapps.com) (`:5102`, `BILLING_BACKEND=mongo`, Atlas `otterworks-demo` / `ow_tp_mmp_live`) | Started by `make booth-up` |
| Estate explorer | Devin App [OtterWorks Estate Explorer](https://otterworks-estate--ambu8qy1.preview.devinapps.com) (`frontend/estate-explorer`, PR #3557) | Reads only `.migration/booth/evidence.json` |
| Finished run evidence | `.migration/` on this branch, `docs/tech-partnerships/recon/booth/` | Recon harness results, loader records, app parity |

## Before the booth (T-30 min)

The Devin Apps are served from the session that built the booth kit (OtterWorks and the billing services) and the session that built the estate explorer. They are org-only (sign in to Devin) and a visit wakes a sleeping session, which takes up to a minute, so open each one once before the audience arrives. Archiving either session takes its Apps offline.

1. Open OtterWorks on Oracle and OtterWorks on Atlas in two browser windows side by side, sign in to each, and open Billing in the sidebar (Overview, Plans, Invoices, Account). The overview names its source: Oracle on one, MongoDB Atlas on the other. Files and documents are empty because only auth and billing are wired. If one does not load after a minute, open a Devin session on this branch and run `make booth-up` with `BOOTH_ORACLE_HOST` set to the EC2 host from the `booth-mongo` Terraform workspace output, `BOOTH_ORACLE_PORT=1521` and the Oracle user and password file from the session secrets, then `scripts/booth/otterworks-up.sh`, and show ports 3101 and 3102 in that session's browser.
2. `make booth-parity` (in the session) prints `{"requests": 146, "identical": 146, "different": 0}`.
3. Open tabs: the estate explorer; the finished run's parent session ([TP mongodb run](https://partner-workshops.devinenterprise.com/sessions/e84296c2d30c43189867f15ebd35c0de)) with its unit child sessions and their PRs; the recon report `docs/tech-partnerships/recon/booth/U2/recon/recon.summary.md`; the governance settings below.
4. Have a second laptop or browser profile signed in to the same Devin session for the multiplayer beat.

The org Wiki (DeepWiki / Ask Devin) indexes the default branch, which has no Oracle estate: asked "which code reads CUSTOMER_MASTER", it answers that it cannot see the Oracle code. Ask the question in the live session instead (it reads the `tech-partnerships` checkout), and use the Wiki only to show the repo's structure.

### The live session

Start it at minute 8 from the Devin home page, repo `Cognition-Partner-Workshops/otterworks`, with:

> Plan the migration of the legacy Oracle billing estate (`OW_BILLING` on the `tech-partnerships` branch, the booth EC2 Oracle from the `booth-mongo` Terraform workspace, read-only user `ow_billing_ro`) to MongoDB Atlas using the mongo-migration skills. Cut a fresh run branch with `make tp-run-branch TRACK=mongodb`, inventory the tables, procedures and code that read them, say which paths have no callers, and propose migration units with one child session each. Stop and wait for my approval before you write anything to Atlas.

It only has to reach the plan and the approval stop; then cut to the finished run. Ask it the CUSTOMER_MASTER question while it works.

### Governance settings to show

- [Session sharing limit](https://partner-workshops.devinenterprise.com/settings/devin#org-max-session-sharing) and [Default session visibility](https://partner-workshops.devinenterprise.com/settings/devin#org-default-session-sharing): who can see and write to a session.
- [Message usage limit](https://partner-workshops.devinenterprise.com/settings/devin#default-session-limit): the most usage Devin spends per message.
- [Per-PR spend limit](https://partner-workshops.devinenterprise.com/settings/review#auto-review-spend-limit) for Devin Review.
## Run of show

| Min | Beat | What to show | Line to say |
|---|---|---|---|
| 0-2 | The pain | `make tp-pain-mongodb NS=demo`: 155-column `CUSTOMER_MASTER`, the blast radius of one new field, the 156th field already hiding in the EAV table | "This is what every team with a 20-year-old billing schema lives with." |
| 2-5 | Understand | Wiki for the repo's structure, then in a session on `tech-partnerships`: "Which code reads CUSTOMER_MASTER and what breaks if I add a column?" | "Devin read the whole estate, not just the file you have open." |
| 5-8 | Rationalize | Estate explorer: dependency graph, no-caller findings with source links, what is out of scope (documents, files stay pending) | "Every 'dead' claim links to the code that proves it. Batch jobs on a schedule are not called dead." |
| 8-13 | Plan and parallelize | Start the live session (prompt above); it writes the plan and stops for approval. Cut to the finished run: one child session per unit (reference, customers, invoices, billing core, app backend), each with its own PR, plus an independent verifier | "Five Devins worked at once, each in its own VM, each one checked by another." |
| 13-16 | Multiplayer and governance | Second browser joins the same session and types; the three human stops (plan, schema sign-off, cutover); the write guard refusing a database off `allowed_targets.json`; session ACU usage | "Devin cannot write anywhere you did not allow, and it cannot cut over production. Your principal does that." |
| 16-19:30 | Parity | The same Billing pages in OtterWorks on Oracle and OtterWorks on Atlas; `make booth-parity` live; recon summary; `make tp-break-oracle-mongodb NS=demo DRY_RUN=1` to show `$jsonSchema` refusing a legacy-shaped document | "Same app, same answers, different database. And the harness that proves it is one you can re-run." |
| 19:30-20 | Close | Estate explorer evidence screen (pending domains shown as pending); one-line boards tease: "for 500 apps this runs on a board" | |

## If something breaks

- EC2 Oracle unreachable: start local Oracle (`make oracle-billing-up && make oracle-billing-seed NS=demo`, about 15 minutes) and run `make booth-up` with no `BOOTH_ORACLE_*` overrides.
- Atlas unreachable: check the Atlas access list for the session VM's egress IP (`curl https://api.ipify.org`); the apps read only.
- Live parent session slow: skip to the finished run; the live start only has to reach the plan approval stop.

## Evidence rules

- Parity and recon numbers come from `scripts/booth/parity.py` and the recon harness only; the estate explorer never computes them.
- `make booth-evidence EVIDENCE_ROOT=docs/tech-partnerships/recon/booth RUN_ID=<run>` rebuilds `.migration/booth/evidence.json`; a unit is `passed` only when every harness result it names is PASS.
- The source is read-only and secrets are referenced by name only (`OW_TP_MMP_TARGET_URI`, `OW_TP_ORACLE_RO_DSN`).
