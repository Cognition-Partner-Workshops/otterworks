# Runbook: Search Autocomplete 500 Errors

**Severity:** Critical

## Alert

`SearchSuggestHighErrorRate` (`observability/grafana/provisioning/alerting/alert-rules.yml`, UID `search-suggest-errors`) -- fires when the `search-service` `/api/v1/search/suggest` 5xx error rate exceeds 5% over a 1-minute window (`for: 1m`).

```promql
sum(rate(search_service_requests_total{job="search-service",endpoint="/api/v1/search/suggest",status=~"5.."}[1m]))
/
sum(rate(search_service_requests_total{job="search-service",endpoint="/api/v1/search/suggest"}[1m]))
```

Errors on unrelated `search-service` endpoints (`/api/v1/search/`, `/api/v1/search/advanced`, `/api/v1/search/analytics`, `/api/v1/search/index/*`, `/health/ready`) do not fire this alert.

## Symptoms

- Autocomplete suggestions stop appearing in the web app search bar (`GET /api/v1/search/suggest?q=<prefix>` returns HTTP 500).
- Full-text search (`GET /api/v1/search/`) continues to function normally.
- The Chaos Scenarios dashboard shows elevated 5xx error rates on the Search Service autocomplete panels.
- Application logs contain `KeyError: '_rankingScore'` in `suggest()` (`services/search-service/app/api/search.py`).

## Investigation Steps

1. Confirm the error in `search-service` logs:
   ```bash
   kubectl logs -l app=search-service --tail=100 -n otterworks | grep -i "KeyError\|rankingScore\|500"
   ```
2. Check whether the chaos flag `chaos:search-service:suggest_500` is set in Redis (and inspect its remaining TTL):
   ```bash
   kubectl -n otterworks exec deploy/redis -- redis-cli EXISTS chaos:search-service:suggest_500
   kubectl -n otterworks exec deploy/redis -- redis-cli TTL chaos:search-service:suggest_500
   ```
3. Confirm the failure is isolated to `/api/v1/search/suggest` and check MeiliSearch readiness:
   ```bash
   curl -i "http://search-service:8087/health/ready"
   curl -i "http://search-service:8087/api/v1/search/suggest?q=te"
   curl -i "http://search-service:8087/api/v1/search/?q=test"
   ```
4. Verify in Prometheus that 5xx responses are attributed to `endpoint="/api/v1/search/suggest"`:
   ```promql
   sum by (endpoint, status) (rate(search_service_requests_total{job="search-service",status=~"5.."}[1m]))
   ```
5. If `chaos:search-service:suggest_500` is not set, inspect recent `search-service` rollouts and review `suggest()` in `services/search-service/app/api/search.py` and `services/search-service/app/services/meilisearch_client.py` for regressions (for example, sorting on `_rankingScore` without requesting it from MeiliSearch or handling missing keys):
   ```bash
   kubectl rollout history deployment/search-service -n otterworks
   ```

## Resolution Steps

1. **If the chaos flag is active:** Delete `chaos:search-service:suggest_500` from Redis:
   ```bash
   kubectl -n otterworks exec deploy/redis -- redis-cli DEL chaos:search-service:suggest_500
   ```
   For an ephemeral tenant namespace, clear all chaos flags with:
   ```bash
   ./scripts/inject-bug.sh <ATTENDEE_ID> reset
   ```
   Alternatively, reset chaos via the admin API (`DELETE /api/v1/admin/chaos`, passing `X-Chaos-Secret` if configured).
2. **If caused by a recent code deployment (chaos flag not set):**
   - Roll back `search-service` to the previous healthy revision:
     ```bash
     kubectl rollout undo deployment/search-service -n otterworks
     kubectl rollout status deployment/search-service -n otterworks
     ```
   - Patch `suggest()` in `services/search-service/app/api/search.py` to handle missing `_rankingScore` values safely (or explicitly request ranking scores from MeiliSearch) and add a regression test before redeploying.
3. **If MeiliSearch is unavailable (`/health/ready` returns 503):**
   - Inspect MeiliSearch pod health and logs (`kubectl logs -l app=meilisearch -n otterworks --tail=100`) and restore connectivity.
   - Note: `suggest()` normally catches MeiliSearch exceptions and degrades to an empty `200` response, so a `500` indicates an unhandled exception outside that `try/except` block.
4. **Verify recovery:**
   - Confirm `GET /api/v1/search/suggest?q=te` returns HTTP `200`.
   - Confirm the `/api/v1/search/suggest` 5xx rate returns to `0%` on the Chaos Scenarios dashboard and `SearchSuggestHighErrorRate` clears within 1-2 minutes.

## Post-Incident

1. Document the root cause (chaos flag vs. code regression), detection time, and time-to-recovery in the incident record.
2. If the incident was caused by a code regression, add a unit test in `services/search-service/tests/test_search_api.py` covering the failing input/response shape and re-run `observability/tests/test_search_suggest_alert.py` to confirm alert scoping.
3. Verify no unintended `chaos:*` keys remain in Redis (`kubectl -n otterworks exec deploy/redis -- redis-cli KEYS 'chaos:*'`) and resolve the incident in the admin dashboard.
4. Review whether the 5% threshold and `for: 1m` window remain appropriate for current autocomplete request volume.
