# Runbook: Search Autocomplete 500 Errors

**Severity:** Critical

## Alert

`SearchSuggestHighErrorRate` -- fires when search-service 5xx rate exceeds 5% over a 1-minute window.

## Symptoms

- Autocomplete suggestions stop appearing in the web app search bar.
- The Chaos Scenarios dashboard shows elevated error rates on the search-service panel.
- Application logs contain `KeyError: '_rankingScore'` in the suggest endpoint handler.

## Investigation Steps

1. Confirm the error in search-service logs:
   ```
   kubectl logs -l app=search-service --tail=100 -n otterworks | grep -i "KeyError\|rankingScore\|500"
   ```
2. Check whether the chaos flag `chaos:search-service:suggest_500` is set in Redis:
   ```
   redis-cli EXISTS chaos:search-service:suggest_500
   ```

3. If the flag is set, the handler takes the ranking-score path in
   `services/search-service/app/api/search.py` `suggest()`. Before the fix this
   path sorted plain strings (or an empty placeholder) by `_rankingScore`
   outside the handler's `try`, so every `/suggest` call returned 500.

## Resolution Steps

1. Mitigate: clear the flag (`redis-cli DEL chaos:search-service:suggest_500`,
   or `scripts/inject-bug.sh <ID> reset` on a tenant).
2. Fix: deploy a build where `MeiliSearchService.suggest(ranked=True)` requests
   `showRankingScore` and sorts with a default for missing scores, and the
   handler keeps the ranked path inside its error handling.
3. Confirm the 5xx ratio of `search_service_requests_total` drops below 5% and
   `SearchSuggestHighErrorRate` resolves.

## Post-Incident

- Keep the regression tests in `services/search-service/tests/test_search_api.py`
  (`test_suggest_ranked_*`) green.
