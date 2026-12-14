# API gateway route isolation

Each `ServiceRoutes` prefix has its own upstream deadline, circuit breaker and
in-flight limit. Prefixes sharing a backend (for example, `/api/v1/files` and
`/api/v1/folders`) do not share slots or breaker state. Limits and breaker state
are local to each gateway replica.

| Prefixes | Upstream deadline | In flight |
| --- | --- | --- |
| Most `/api/v1/*` routes | 25 s | 256 |
| `/api/v1/files`, `/api/v1/reports` | 28 s | 256 |
| `/socket.io` | 28 s, response headers only | 1024 |

The deadlines leave room under the gateway's existing 30 s server write
timeout. Files and reports get more time for transfers and exports. Socket.IO
gets more time for its 25 s long polling and a larger pool for persistent
connections. Upgraded connections retain a slot until disconnect, but the
route deadline does not interrupt the established tunnel.

Configure a route with environment variables named `ROUTE_<NAME>_<SETTING>`:
use the uppercase name after `/api/v1/` (e.g., `FILES`, `FOLDERS`) or
`SOCKET_IO` for `/socket.io`.

| Setting | Meaning |
| --- | --- |
| `TIMEOUT_SECONDS` | Positive whole seconds; default above |
| `MAX_IN_FLIGHT` | Positive concurrency cap; default above |
| `CB_MAX_REQUESTS` | Positive number of half-open probes; falls back to `CB_MAX_REQUESTS` (5) |
| `CB_INTERVAL_SECONDS` | Closed-state count window (0 disables the reset); falls back to `CB_INTERVAL_SECONDS` (60 s) |
| `CB_TIMEOUT_SECONDS` | Positive cooldown for an open circuit; falls back to `CB_TIMEOUT_SECONDS` (30 s) |
| `CB_FAILURE_RATIO` | Failure fraction greater than 0 and at most 1; falls back to `CB_FAILURE_RATIO` (0.6) |

Unset or invalid route overrides use the defaults. For example, to cap files at
64 concurrent requests and give their breaker a 15-second cooldown, set
`ROUTE_FILES_MAX_IN_FLIGHT=64` and `ROUTE_FILES_CB_TIMEOUT_SECONDS=15`.

Full routes reject immediately with 503 rather than queueing. An open breaker
also returns 503, with a distinct reason. Upstream 5xx responses and deadlines
count as failures, with at least five completed observations needed to open a
closed circuit. A deadline before response headers returns 504; if a response
has already started, the gateway cancels the upstream transfer rather than
attempting to replace the streamed response. Backend responses are otherwise
passed through.
