# Core contract gate

`Contract CI` runs on pull requests to and pushes on `main`. It checks every
shared OpenAPI specification and event schema, then uses the existing Compose
services to check live contracts and run the auth, file, document, search and
collaboration WebSocket journeys through the gateway. Admin and other
non-core services are not started.

Run locally with Python 3.12 in a virtual environment:

```sh
python -m pip install -r tests/contract/requirements.txt
export COMPOSE_FILE=docker-compose.infra.yml:docker-compose.yml
docker compose up -d --build --wait api-gateway auth-service document-service \
  file-service collab-service search-service notification-service redis localstack meilisearch
# Wait for LocalStack ready.d init.sh to report SUCCESSFUL before the live tests:
curl -fsS http://localhost:4566/_localstack/init/ready
make test-contracts
docker compose down -v  # only if these are disposable local test volumes
```

Use `make test-contract-schemas` for static checks without Docker. The live
OpenAPI checks validate selected requests and successful/error responses from all
three providers, not every response on every route. The existing search provider
contract suite also runs. The event checks capture live SNS traffic on a private
test queue, observe the resulting search and notification side effects, send a
schema-valid file-share fixture through the real notification consumer, and
check a live collaboration event through the gateway. The other definitions are
checked for schema validity only; the audit service is out of scope and there is
no equivalent notification delivery event stream in the Compose stack.

## Existing wire differences (test-only)

| Contract | Current wire behavior the tests pin |
| --- | --- |
| Search document/file index endpoints | An empty request marked as JSON returns Flask's HTML 400 instead of the documented JSON error. The two existing tests are strict expected failures limited to a JSON decode error after confirming the 400 status. |
| `DocumentCreatedEvent` | document-service sends an `event_type`/`timestamp`/`payload` envelope with snake-case payload fields; search-service consumes that envelope. The test asserts the raw shape and checks the corresponding shared fields after projection. |
| `FileSharedEvent` | file-service omits `permission`; the live producer check allows only that required field to be absent. A separate producer-independent fixture must satisfy the full schema and reach notification-service. |
| `UserJoinedEvent` | The Socket.IO event name and document room supply context. The body uses a Socket.IO `socketId` rather than a UUID `sessionId` and omits `timestamp`. The test checks the actual socket ID and validates the other fields against the shared schema. |
