# Fleet board

## Capacity envelope under bounded load (criterion 6)

**RED.** Local kind 1.34 only; two repeats of the same workload profile on the observed fixture. [Commands, raw outputs, rollback records and constraints](load-comparison.md). All workloads had zero failed requests; the latency ceiling was 200 ms.

| Workload | Owner | p95 ms (before / after) | Peak CPU m (before / after; request envelope) | Capacity (before / after) |
| --- | --- | --- | --- | --- |
| api-gateway | platform-edge | 18.296 / 18.190 | 68.331 / 43.021; 100 | **RED / RED** — 1 of 2 local pods Ready in both phases; 1 restart during the after capture. This is the local rev 2 overlay, not the restored live rev 3. |
| auth-service | identity | 17.296 / 17.849 | 35.404 / 31.917; 100 | PASS / PASS |
| collab-service | collaboration (desired; observed label absent) | 18.020 / 18.666 | 14.264 / 0.940; 320 observed (100 desired) | PASS / PASS on the observed envelope; **HELD** for the pending owner decision. |
| document-service | content | 18.084 / 22.308 | 43.423 / 43.085; 200 | PASS / PASS; 2 of 2 Ready, no restart. Maintenance-window constraint unchanged. |
| file-service | storage | 17.350 / 17.481 | 17.830 / 25.476; 100 | PASS / PASS |
| search-service | search | 2100.027 / 2000.589 | 25.022 / 24.387; 20 | **RED / RED** — CPU and p95 exceeded the envelope; HPA capped at 1. Keep RED this cycle. |
