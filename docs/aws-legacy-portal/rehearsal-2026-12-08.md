# Wave rehearsal on 2026-12-08

Run token `lp-20261208-dv`, dev account, `us-east-1`, `Expires` 2026-12-10. Source revision `9d9790dcb` (Wave 0 strip on top of `main` `072ef7835`). Transcripts, replay output and client probes are in `rehearsal/lp-20261208-dv/` with the account number replaced by `<account>`. Production was not touched and no cutover was made.

Torn down 2026-12-08 after the rehearsal: `make lp-down` destroyed 71 resources in 634 s (`rehearsal/lp-20261208-dv/down.log`), and `make lp-verify-clean` found nothing tagged or named `lp-20261208-dv` in any of 17 regions (`rehearsal/lp-20261208-dv/verify-clean.log`).

## Frozen before rehearsal

| Item | Value |
|---|---|
| Corpus | 95 ordered cases (common 10, announcements 36, preferences 20, feedback 29) |
| `requests.json` sha256 | `27959068de1dd9571cc81561ea16fd25dc116a615228c379dd35a747a1251b8a` |
| `java-reference.json` sha256 | `3865fdca0c8512e0d227ec49762b68d3525db4069c1b97c9321a8d77aec24493` |
| Local fixture sha256 (both stores after reset) | `03f3b60e7c705db23a2fe2b3c1199f711f57024a6401318900c73bb807faa4a1` |
| Reference target | Java 11 / Spring Boot 2.7 monolith (`services/legacy-portal`), recorded capture and local Docker |
| New target | `lp-20261208-dv-{announcements,preferences,feedback}` Java 21 Lambdas behind API `68708auqya` |
| Deployment config | `CodeDeployDefault.LambdaCanary10Percent5Minutes`, rollback on failure and on alarm |
| Health thresholds | api-5xx-rate > 20% in 2 of 3 one-minute periods; lambda-errors >= 1 in 2 of 3; page = either |
| Client probe | `probe.py`, 40 GETs per path, error rate and p95 |
| Last known good | The Java 21 version live before each drill: v2 in every context |

## Wave 0: strip unused code

Removed from the announcements Lambda port only: `PortalBrandingSettings.supportContact()` and `interpolate()`, five unused imports in `Dispatcher`, one in `DataApiAnnouncementRepository`, the unused `portal.classification` key and the unused `jackson-datatype-jsr310` dependency. The Java monolith is left as is: it is the parity reference. Module tests pass for all three ports, and the local two-path replay (Java and Lambda, separate stores) gives 95/95 with 46/46 writes state-equal (`local-wave0-live-parity.json`).

## Waves 1-3: deploy and replay

| Wave | Context | Deploy | Replay after deploy |
|---|---|---|---|
| 1 | announcements + common | `d-COCZEP69N`, live 1 -> 2 | common 10/10, announcements 36/36 |
| 2 | preferences | `d-0JW7H869N`, live 1 -> 2 | 20/20 |
| 3 | feedback | `d-P72P5179N`, live 1 -> 2 | 29/29 |

Full replay after all three waves: 95/95 identical (`replay-full-before-drills/`). Full replay after the three rollback drills: 95/95 identical (`replay-full-after-drills/`).

## Rollback drills

Each drill ships the same code with `FAIL_READS=1` through the canary (`lp-break`), then restores `FAIL_READS=0` (`lp-heal`).

| Context | Break deployment | Page ALARM after break start | Auto rollback | Heal deployment | Heal wall clock | Live after | Code sha256 equals v2 |
|---|---|---|---|---|---|---|---|
| announcements | `d-7QUGTI79N` | 7.3 min | No, canary promoted first | `d-LMYRGT69N` | 9.2 min | v4, `FAIL_READS=0`, no weighted routing | Yes |
| preferences | `d-TU24M279N` | 6.8 min | No, canary promoted first | `d-4FP26I79N` | 9.1 min | v4, `FAIL_READS=0`, no weighted routing | Yes |
| feedback | `d-U9AWQ279N` | 8.1 min | No, canary promoted first | `d-W4KJLF79N` | 9.5 min | v4, `FAIL_READS=0`, no weighted routing | Yes |

Client probe on the affected path (40 GETs, error rate / p95):

| Context path | Before | During 10% canary | After promotion of bad build | After heal |
|---|---|---|---|---|
| `/api/announcements` (+ `/health`) | 0% / 262 ms | 5% (12.5% on `/health`) / 277 ms | 100% / 217 ms | 0% / 251 ms |
| `/api/preferences/synthetic-probe` | 0% / 244 ms | 12.5% / 264 ms | 100% / 203 ms | 0% / 281 ms |
| `/api/feedback/average-rating` | 0% / 237 ms | 10% / 221 ms | 100% / 204 ms | 0% / 276 ms |

Contexts not under drill stayed at 0% errors throughout. The page and 5xx alarms went OK -> ALARM -> OK once per drill (`page-status.log`); lambda-errors never fired because `FAIL_READS` answers 500 without raising.

### Finding: the canary does not stop a bad build

In all three drills the 10% canary kept the per-minute 5xx rate above 20% for at most one minute, so the 2-of-3 alarm stayed OK, CodeDeploy promoted the bad build to 100%, and the page fired about two minutes later. Alarm rollback never triggered. Recovery depended on a manual `lp-heal`, which runs another 5-minute canary while 90% of traffic still hits the bad version. This matches the behaviour the runbook describes, but it means the rollback gate fails for cutover. Options, not applied here: alarm on a per-alias 5xx or error metric so 10% failure is visible against the canary alone, use `DatapointsToAlarm` 1 during deployments, or count handled 500s as Lambda errors.

## Gate result

| Check | Result |
|---|---|
| Labeled intake with workload owner | Unrun: Jira not connected for the session |
| Corpus checksum and target identities recorded | Passed |
| Local two-path parity, separate stores, 95 cases | Passed, 95/95 |
| Local persisted-write parity | Passed, 46/46 |
| AWS replay per wave | Passed |
| AWS full replay, before and after drills | Passed, 95/95 both times |
| AWS persisted-store diff against the Java store | Unrun: the AWS replay compares responses against the recording; there is no Java store in AWS |
| Alarm fires on a bad build | Passed, all three contexts |
| Canary alarm rollback stops the bad build before promotion | Failed, all three contexts |
| Last-known-good code and config live again after heal | Passed, all three contexts |
| Errors and p95 before and after | Passed, recorded above |
| Production untouched | Passed |
| Cutover | Held |
