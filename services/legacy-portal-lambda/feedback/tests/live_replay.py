"""Live feedback proof over SSM forwarding from a run-owned private EC2 instance."""

import argparse
import hashlib
import http.client
import json
import os
import socket
import ssl
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qsl, quote, urlencode, urlsplit
from uuid import UUID

import boto3
import psycopg
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest
from botocore.config import Config

from feedback import AVERAGE, DETAIL_TYPE, ROOT, SOURCE, iso
from local.replay import check, checksums, compare_read, materialized, reconcile, request_headers

ATTRS = ["ApproximateNumberOfMessagesVisible", "ApproximateNumberOfMessagesNotVisible"]
QUEUE_ATTRIBUTES = {"ApproximateNumberOfMessages": ATTRS[0], ATTRS[1]: ATTRS[1]}
HEADERS = ("Content-Type", "Content-Language", "Location", "Cache-Control", "Retry-After")
STAGE = "feedback"
ROUTES = {ROOT, AVERAGE}
AWS_CONFIG = Config(connect_timeout=4, read_timeout=5, retries={"total_max_attempts": 2})


def now():
    return datetime.now(timezone.utc)


def json_file(path, obj):
    path.write_text(json.dumps(obj, indent=2, default=str) + "\n")


class GatewayClient:
    def __init__(self, host, port, region=None, credentials=None):
        self.host = host
        self.port = port
        self.region = region
        self.credentials = credentials
        self.tls = ssl.create_default_context() if credentials else None

    def request(self, case):
        relative = case["path"]
        parts = urlsplit(relative)
        check(parts.path in ROUTES and not parts.scheme and not parts.netloc and not parts.fragment,
              "unexpected feedback path")
        path = f"/{STAGE}{relative}" if self.tls else relative
        method = case["method"]
        data = case["body"].encode("utf-8") if "body" in case else None
        headers = request_headers(case)
        if not any(key.lower() == "host" for key in headers):
            headers["Host"] = self.host
        if self.tls:
            signing_url = f"https://{self.host}/{STAGE}{parts.path}"
            query = urlencode(parse_qsl(parts.query, keep_blank_values=True), quote_via=quote)
            if query:
                signing_url += f"?{query}"
            aws_request = AWSRequest(method=method, url=signing_url, headers=headers, data=data)
            SigV4Auth(self.credentials, "execute-api", self.region).add_auth(aws_request)
            headers = dict(aws_request.headers)
        start = time.monotonic()
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            if self.tls:
                with socket.create_connection(("127.0.0.1", self.port), timeout=10) as connection:
                    conn.sock = self.tls.wrap_socket(connection, server_hostname=self.host)
            conn.request(method, path, body=data, headers=headers)
            response = conn.getresponse()
            data = response.read()
            content = json.loads(data) if data else None
            if self.tls and response.status == 403 and isinstance(content, dict):
                message = content.get("message")
                if isinstance(message, str) and "\n" in message:
                    content = {**content, "message": message.splitlines()[0]}
            return {
                "status": response.status,
                "headers": {key: response.getheader(key) for key in HEADERS if response.getheader(key)},
                "request_id": response.getheader("x-amzn-requestid"),
                "latency_ms": round((time.monotonic() - start) * 1000, 2),
                "body": content,
            }
        finally:
            conn.close()


class DepthMonitor:
    def __init__(self, sqs, path, out):
        self.sqs = sqs
        self.path = path
        self.out = out
        self.samples = []
        self.failure = None
        self.done = threading.Event()
        self.thread = threading.Thread(target=self.poll)

    def snapshot(self):
        return {
            "timestamp": now().isoformat(),
            **{
                key: {QUEUE_ATTRIBUTES[k]: int(v) for k, v in self.sqs.get_queue_attributes(
                    QueueUrl=self.path[f"{key}_url"], AttributeNames=list(QUEUE_ATTRIBUTES))["Attributes"].items()}
                for key in ("queue", "dlq")
            },
        }

    def poll(self):
        with self.out.open("w") as evidence:
            try:
                while not self.done.is_set():
                    sample = self.snapshot()
                    check(all(set(sample[key]) == set(ATTRS) for key in ("queue", "dlq")),
                          "SQS queue-depth attributes missing")
                    self.samples.append(sample)
                    evidence.write(json.dumps(sample) + "\n")
                    evidence.flush()
                    check(not any(sample["dlq"].values()), "DLQ nonzero")
                    self.done.wait(0.5)
            except Exception as exc:
                self.failure = exc

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.done.set()
        self.thread.join(timeout=25)
        check(not self.thread.is_alive(), "queue sampler did not stop")
        self.verify()

    def verify(self):
        if self.failure:
            raise self.failure
        check(self.samples, "no queue samples")


def wait_rows(stores, accepted, deadline):
    stop = time.monotonic() + deadline
    while time.monotonic() < stop:
        if all(
            {row[0] for row in materialized(conn)} == set(expected)
            for conn, expected in zip(stores, accepted)
        ):
            return
        time.sleep(0.15)
    raise AssertionError(f"accepted submissions did not all persist within {deadline}s")


def wait_queue(monitor, deadline):
    stop = time.monotonic() + deadline
    while time.monotonic() < stop:
        monitor.verify()
        sample = monitor.samples[-1]
        if not any(sample["queue"].values()):
            return
        time.sleep(0.25)
    raise AssertionError(f"queue did not drain within {deadline}s")


def replay(name, cases, clients, stores, accepted, monitor, out, *, slow=False):
    results = []
    start = now()
    phase_end = time.monotonic() + 840
    pending = False
    with (out / f"{name}-cases.jsonl").open("w") as transcript:
        for case in cases:
            item = {"case": case["id"], "method": case["method"], "path": case["path"]}
            try:
                check(time.monotonic() < phase_end, "phase deadline exceeded")
                if monitor.failure:
                    raise monitor.failure
                expected = case.get("status", 202 if case["method"] == "POST" else 200)
                if case["method"] == "GET" and pending:
                    wait_rows(stores, accepted, 30)
                    pending = False
                responses = [client.request(case) for client in clients]
                item["responses"] = responses
                for i, response in enumerate(responses):
                    if response["status"] == 202:
                        sid = response["body"]["submissionId"]
                        check(set(response["body"]) == {"submissionId"} and str(UUID(sid)) == sid
                              and sid not in accepted[i], "bad or repeated submission ID")
                        accepted[i][sid] = (case["id"], json.loads(case["body"]))
                check(responses[1]["request_id"], "missing REST gateway request ID")
                check(all(reply["status"] == expected for reply in responses), f"expected status {expected}")
                check(responses[0]["headers"] == responses[1]["headers"]
                      and responses[0]["headers"].get("Content-Type") == "application/json",
                      "semantic headers differ")
                bodies = [reply["body"] for reply in responses]
                if expected == 202:
                    pending = True
                    if slow:
                        check(max(reply["latency_ms"] for reply in responses) < 1000,
                              "acceptance exceeded 1,000ms latency budget")
                elif expected == 406:
                    check(bodies == [None, None], "406 must not return a receipt")
                elif expected >= 400:
                    check(all(isinstance(body.get("timestamp"), str) for body in bodies), "missing timestamp")
                    check({k: v for k, v in bodies[0].items() if k != "timestamp"}
                          == {k: v for k, v in bodies[1].items() if k != "timestamp"},
                          "validation bodies differ")
                elif case["path"] == AVERAGE:
                    check(bodies[0] == bodies[1], "average differs")
                else:
                    normalized = [
                        compare_read(conn, reply["body"], case, {sid: value[0] for sid, value in ids.items()})
                        for conn, reply, ids in zip(stores, responses, accepted)
                    ]
                    check(normalized[0] == normalized[1], "GET response bodies differ")
                item["passed"] = True
            except Exception as exc:
                item.update(passed=False, failure=str(exc))
            transcript.write(json.dumps(item) + "\n")
            transcript.flush()
            results.append(item)
            if time.monotonic() >= phase_end or monitor.failure:
                break
        wait_rows(stores, accepted, 60)
        monitor.verify()
        wait_queue(monitor, 60)
    passed = sum(item["passed"] for item in results)
    return results, {
        "selected": len(cases), "passed": passed, "failed": len(results) - passed,
        "unrun": len(cases) - len(results),
        "start": start.isoformat(), "end": now().isoformat(),
        "max_latency_ms": [
            max((item["responses"][i]["latency_ms"] for item in results if "responses" in item), default=None)
            for i in range(2)
        ],
    }


def snapshot_logs(observer, serverless, request_ids, submission_ids, start, out):
    logs = observer.client("logs", config=AWS_CONFIG)
    private = serverless["feedback_private_stage"]["value"]
    events = serverless["feedback_event_path"]["value"]
    start_time = int(start.timestamp() * 1000)
    deadline = time.monotonic() + 150
    aws_api, consumed = {}, []
    while time.monotonic() < deadline:
        for group, kind in ((private["access_logs"], "gateway"), (events["consumer_logs"], "consumer")):
            rows = [
                event["message"].strip()
                for page in logs.get_paginator("filter_log_events").paginate(
                    logGroupName=group, startTime=start_time)
                for event in page["events"]
            ]
            if kind == "gateway":
                with (out / "gateway-access.jsonl").open("w") as evidence:
                    for line in rows:
                        item = json.loads(line)
                        aws_api[item["requestId"]] = item
                        evidence.write(line + "\n")
            else:
                consumed = rows
                (out / "consumer.log").write_text("".join(line + "\n" for line in rows))
        seen = {
            line.partition("submissionId=")[2].split()[0]
            for line in consumed if "feedback consumed " in line and "inserted=True" in line
        }
        if request_ids.keys() <= aws_api.keys() and submission_ids <= seen:
            for req_id, (method, resource, status) in request_ids.items():
                logged = aws_api[req_id]
                check(logged["stage"] == STAGE and logged["resourcePath"] == resource
                      and logged["routeKey"] == f"{method} {resource}" and int(logged["status"]) == status,
                      f"invalid access log for {req_id}")
            return {"requests_correlated": len(request_ids), "submissions_logged": len(submission_ids)}
        time.sleep(4)
    raise AssertionError(f"CloudWatch deadline: {len(request_ids.keys() - aws_api.keys())} "
                         f"gateway IDs and {len(submission_ids - seen)} consumer IDs unverified")


def metrics(observer, event, start, out):
    client = observer.client("cloudwatch", config=AWS_CONFIG)
    sources = [
        ("AWS/SQS", event["queue_url"].split("/")[-1], "QueueName",
         ["NumberOfMessagesReceived", "NumberOfMessagesDeleted", *ATTRS]),
        ("AWS/SQS", event["dlq_url"].split("/")[-1], "QueueName", ATTRS),
        ("AWS/Lambda", event["aliases"]["consumer"].split(":")[-2], "FunctionName",
         ["Invocations", "Errors", "Duration"]),
    ]
    stop = time.monotonic() + 150
    while time.monotonic() < stop:
        observations = {}
        for namespace, source, dimension, names in sources:
            observations[source] = {
                name: client.get_metric_statistics(
                    Namespace=namespace, MetricName=name,
                    Dimensions=[{"Name": dimension, "Value": source}],
                    StartTime=start.replace(second=0, microsecond=0) - timedelta(minutes=1),
                    EndTime=now() + timedelta(minutes=1), Period=60, Statistics=["Sum", "Maximum"],
                )["Datapoints"]
                for name in names
            }
        json_file(out / "metrics.json", observations)
        if observations[sources[0][1]]["NumberOfMessagesReceived"] and observations[sources[2][1]]["Invocations"]:
            return
        time.sleep(5)
    raise AssertionError("SQS Receive and Lambda Invocation metrics did not arrive before deadline")


def connect(private, database, port, secret, ca):
    return psycopg.connect(
        host=private["db_host"], hostaddr="127.0.0.1", port=port, dbname=database,
        user=secret["username"], password=secret["password"], sslmode="verify-full", sslrootcert=str(ca),
        autocommit=True, connect_timeout=8, options="-c statement_timeout=8000 -c timezone=UTC",
    )


def validation_cases():
    return [
        {"id": "validation-missing-user", "method": "GET", "path": ROOT, "status": 400},
        {"id": "validation-rating", "method": "POST", "path": ROOT, "status": 400,
         "contentType": "application/json", "body": '{"userId":"validation","rating":7,"message":"x"}'},
        {"id": "fb-28", "method": "POST", "path": ROOT, "status": 406,
         "accept": "application/xml", "contentType": "application/json",
         "body": '{"userId":"xml-client","rating":5,"message":"saved before 406"}'},
        {"id": "validation-empty-unsupported-media", "method": "POST", "path": ROOT, "status": 415,
         "accept": "application/json", "contentType": "text/plain"},
        {"id": "validation-excluded-user-json", "method": "GET", "path": ROOT + "?userId=xml-client",
         "status": 406, "accept": "application/json;q=0, */*;q=1"},
        {"id": "validation-incompatible-average", "method": "GET", "path": AVERAGE,
         "status": 406, "accept": "application/xml"},
        {"id": "validation-compatible-average", "method": "GET", "path": AVERAGE,
         "accept": "text/html, application/*;q=0.5"},
        {"id": "validation-excluded-profile-fallback", "method": "GET", "path": AVERAGE,
         "accept": 'application/json;profile="https://example.org/feedback-v2";q=0, */*;q=1'},
        {"id": "validation-only-profile", "method": "GET", "path": AVERAGE,
         "status": 406, "accept": 'application/json;profile="https://example.org/feedback-v2"'},
        {"id": "validation-query", "method": "GET",
         "path": ROOT + "?" + urlencode({"userId": "a + name/&"})},
        {"id": "validation-average", "method": "GET", "path": AVERAGE},
    ]


def redeliver(aws, observer, event, db, accepted, monitor):
    sid = next(iter(accepted))
    before, = materialized(db, "submission_id = %s", (sid,))
    _, payload = accepted[sid]
    start = now()
    response = aws.client("events", config=AWS_CONFIG).put_events(Entries=[{
        "EventBusName": event["bus_arn"], "Source": SOURCE, "DetailType": DETAIL_TYPE,
        "Detail": json.dumps({**payload, "submissionId": sid,
                              "acceptedAt": iso(before[-1].replace(tzinfo=timezone.utc))}),
    }])
    check(response["FailedEntryCount"] == 0 and response["Entries"][0].get("EventId"),
          "duplicate delivery publish failed")
    logs = observer.client("logs", config=AWS_CONFIG)
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        monitor.verify()
        for page in logs.get_paginator("filter_log_events").paginate(
            logGroupName=event["consumer_logs"], startTime=int(start.timestamp() * 1000),
            filterPattern=f'"{sid}" "inserted=False"',
        ):
            for row in page["events"]:
                if f"submissionId={sid} inserted=False" in row["message"]:
                    check(materialized(db, "submission_id = %s", (sid,)) == [before],
                          "duplicate delivery changed a row")
                    wait_queue(monitor, 60)
                    return {"submission_id": sid, "event_id": response["Entries"][0]["EventId"],
                            "processed_log": row["message"].strip()}
        time.sleep(3)
    raise AssertionError("duplicate delivery was not observed before deadline")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--serverless-outputs", required=True, type=Path)
    ap.add_argument("--ec2-outputs", required=True, type=Path)
    ap.add_argument("--seed", required=True, type=Path)
    ap.add_argument("--operations-schema", required=True, type=Path)
    ap.add_argument("--requests", required=True, type=Path)
    ap.add_argument("--aws-ca", required=True, type=Path)
    ap.add_argument("--java-port", required=True, type=int)
    ap.add_argument("--gateway-port", required=True, type=int)
    ap.add_argument("--db-port", required=True, type=int)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    serverless = json.loads(args.serverless_outputs.read_text())
    ec2 = json.loads(args.ec2_outputs.read_text())
    aws = boto3.Session(region_name=os.environ["AWS_REGION"])
    observer = boto3.Session(
        region_name=os.environ["AWS_REGION"], aws_access_key_id=os.environ["OBS_KEY"],
        aws_secret_access_key=os.environ["OBS_SECRET"], aws_session_token=os.environ["OBS_TOKEN"],
    )
    values = {key: value["value"] for key, value in serverless.items()}
    private = values["private_ec2"]
    check(values["db_name"] != private["db_name"], "parity requires independent databases")
    secret = json.loads(aws.client("secretsmanager", config=AWS_CONFIG).get_secret_value(
        SecretId=private["db_secret"])["SecretString"])
    clients = (
        GatewayClient(urlsplit(ec2["base_url"]["value"]).hostname, args.java_port),
        GatewayClient(urlsplit(values["feedback_private_stage"]["url"]).hostname, args.gateway_port,
                      aws.region_name, aws.get_credentials().get_frozen_credentials()),
    )
    cases = [case for case in json.loads(args.requests.read_text())["cases"] if case["context"] == "feedback"]
    check(len(cases) == 555, "wrong corpus")
    with connect(private, private["db_name"], args.db_port, secret, args.aws_ca) as java, connect(
        private, values["db_name"], args.db_port, secret, args.aws_ca
    ) as db:
        stores = java, db
        check(not any(materialized(conn) for conn in stores), "run contains previous feedback submissions")
        db.execute(args.operations_schema.read_text())
        seed = args.seed.read_bytes()
        for conn in stores:
            conn.execute(seed.decode("utf-8"))
        baseline = checksums(java)
        check(baseline == checksums(db) and all(v["count"] == 25000 for v in baseline.values()),
              "seeded databases differ from each other or fixture counts")
        json_file(args.out / "seed-checksums.json", {
            "seed_sha256": hashlib.sha256(seed).hexdigest(), "java": baseline, "lambda": baseline,
        })
        slow_cases = [
            {"id": f"slow-{i}", "method": "POST", "path": ROOT, "contentType": "application/json",
             "body": json.dumps({"userId": f"live-slow-{i}", "rating": 4, "message": "slow-db run"})}
            for i in range(12)
        ]
        accepted = [{}, {}]
        proof_start = now()
        outcomes = {}
        duplicate = None
        for name, subset in (("normal", cases), ("validation", validation_cases()), ("slow_db", slow_cases)):
            if name == "slow_db":
                db.execute("""
                    CREATE FUNCTION feedback.wave1_delay() RETURNS trigger LANGUAGE plpgsql AS $$
                      BEGIN PERFORM pg_sleep(2.0); RETURN NEW; END
                    $$;
                    CREATE TRIGGER wave1_delay BEFORE INSERT ON feedback.feedback
                    FOR EACH ROW EXECUTE FUNCTION feedback.wave1_delay();
                """)
            monitor = DepthMonitor(observer.client("sqs", config=AWS_CONFIG), values["feedback_event_path"],
                                   args.out / f"{name}-depth.jsonl")
            try:
                with monitor:
                    outcomes[name] = replay(name, subset, clients, stores, accepted, monitor,
                                            args.out, slow=name == "slow_db")
                    if name == "normal" and accepted[1]:
                        duplicate = redeliver(aws, observer, values["feedback_event_path"], db, accepted[1], monitor)
                        json_file(args.out / "duplicate-delivery.json", duplicate)
            finally:
                if name == "slow_db":
                    db.execute("DROP TRIGGER wave1_delay ON feedback.feedback; DROP FUNCTION feedback.wave1_delay()")
            stats = outcomes[name][1]
            stats["samples"] = len(monitor.samples)
            stats["max_visible"], stats["max_in_flight"] = (
                max(sample["queue"][key] for sample in monitor.samples) for key in ATTRS
            )
            stats["max_dlq"] = max(sum(sample["dlq"].values()) for sample in monitor.samples)
            check(name != "slow_db" or stats["max_in_flight"] > 0, "no slow consumer backlog measured")
            json_file(args.out / "api-summary.json", {phase: data[1] for phase, data in outcomes.items()})
        final = reconcile(stores, [(None, accepted, None, None)], baseline)
    matching = {}
    for items, _ in outcomes.values():
        for item in items:
            if "responses" in item:
                response = item["responses"][1]
                request_id = response["request_id"]
                check(request_id and request_id not in matching, "missing or duplicated request ID")
                matching[request_id] = item["method"], urlsplit(item["path"]).path, response["status"]
    correlated = snapshot_logs(observer, serverless, matching, set(accepted[1]), proof_start, args.out)
    metrics(observer, values["feedback_event_path"], proof_start, args.out)
    summary = {
        "phases": {phase: data[1] for phase, data in outcomes.items()},
        "stored": dict(zip(("java", "lambda"), final)), "duplicate_delivery": duplicate, **correlated,
    }
    json_file(args.out / "summary.json", summary)
    print(json.dumps(summary, indent=2))
    return int(any(stats["failed"] or stats["unrun"] for _, stats in outcomes.values()))


if __name__ == "__main__":
    raise SystemExit(main())
