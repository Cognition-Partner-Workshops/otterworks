# Wave 1 feedback

The Java reference and Lambda both return `202 {"submissionId":"<UUID>"}` after
durable acceptance. The old POST returned the completed row with HTTP 201.
Reads are eventually consistent and, like POST receipts, offer only
`application/json`. An incompatible Accept header, including an explicit
JSON exclusion with `q=0`, returns an empty `406` with that Content-Type.
Both stores retain the ID for reconciliation; GET responses still expose the
original numeric row ID. Submission IDs deduplicate consumer retries, not
new client requests.

The Lambda API accepts only after EventBridge confirms the entry. EventBridge
delivers to SQS; the consumer uses a PostgreSQL unique index and
`ON CONFLICT DO NOTHING`. The consumer reports failed SQS record IDs so Lambda
leaves those records for retry. The DLQ catches both exhausted SQS receives and
EventBridge target failures. Consumer logs identify the message, submission
and whether it inserted a row, without logging the submission payload.

## Verification

From this directory, using Python 3.12 to match the deployed Lambda runtime:

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

For the feedback-only local replay, use fresh, run-owned PostgreSQL databases.
Initialize the Java database with `legacy-portal/scripts/initdb.sql`, then run
the built Java JAR with `SPRING_PROFILES_ACTIVE=postgres` and a JDBC URL to that
database. Initialize the Lambda database with the serverless root's
`schema.sql` and `feedback.sql`, plus the Java app's
`src/main/resources/schema.sql` to support the unmodified full seed file.
Supply the two local connection strings as `JAVA_DSN` and `LAMBDA_DSN`, then
run with Python 3.12 and `psycopg[binary]==3.2.13`:

```sh
PYTHONPATH=src python3 local/replay.py \
  --java-port 18085 --requests /path/to/requests.json --seed /path/to/seed.sql \
  --out /path/to/evidence
```

The runner applies the same seed to both databases and aborts on different
initial checksums. It uses a local HTTP gateway, the production handler and
consumer, and in-process stand-ins for EventBridge, SQS and the Data API.
It waits for prior writes when comparing reads, redelivers an event to test the
real PostgreSQL constraint, and runs a separate `pg_sleep` test without a
barrier between POSTs. It keeps case results, queue/DLQ samples and consumer
processing logs. Drop both local databases or remove their throwaway container
after the replay; the runner installs the slow-write trigger in the local
Lambda database. These results are not evidence of live AWS parity.

## AWS private stage

The serverless root owns the two Python Lambda aliases and the feedback event
path directly; do not run the legacy Java-jar `lp-deploy` path for them.
Enable with `TF_VAR_feedback_private_api=true`,
`TF_VAR_enable_legacy_extras=false`, `LP_PRIVATE=1`, empty legacy
`contexts`, an explicit `LP_EXPIRES` and `LP_ATTACH_BUILDER_POLICY=false`.
Keep the same settings for teardown. Read the REST URL and VPCE from
`feedback_private_stage`, and the queue, DLQ, aliases and consumer mapping
from `feedback_event_path`. Use signed requests from inside the VPC. The
private REST stage uses the region's existing API Gateway CloudWatch role
configuration; the run does not change API Gateway account settings.

Before applying the EC2 stack for feedback, create `feedback_java` in the
run-owned Aurora cluster and apply the base serverless `schema.sql` there.
The feedback private serverless output directs EC2 to that database; Lambda
uses `legacyportal`. Outside feedback private mode the EC2 output is
unchanged. The stock replay commands are for the earlier portal demo, not
the Wave 1 private REST stage or the 555-case input. The stock public HTTP
API's default-stage URL selects the recorded legacy contract; the stock
EC2 replay selects the new async contract. To override either, set
`LP_FEEDBACK_CONTRACT=sync` or `LP_FEEDBACK_CONTRACT=async`.

For the live proof, capture both roots' JSON outputs and run
`tests/verify_private.py` as observer before sending any replay traffic.
Open three Session Manager remote-host port forwards through the Java
instance: to its internal ALB on port 80, the private REST API hostname
on 443, and the Aurora cluster hostname on 5432. The HTTP requests reach
both endpoints from inside the VPC. The replay client signs REST requests
for the real hostname and uses that hostname for TLS verification; it does
not address the Lambda directly. Set up the AWS regional RDS CA bundle and
the engineer environment for signing and accessing the run database secret.
Supply the observer session only in memory via `OBS_KEY`, `OBS_SECRET` and
`OBS_TOKEN` for AWS evidence APIs. From this directory, with `boto3` and
`psycopg` installed, use `PYTHONPATH=src:. python3 tests/live_replay.py --help`
for required arguments. Use fresh, isolated stores; the runner refuses to
overwrite any earlier feedback submissions.
