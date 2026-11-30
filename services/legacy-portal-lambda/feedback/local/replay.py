"""Run the Wave 1 feedback corpus against Java and the real Lambda code on local Postgres."""

import argparse
import hashlib
import http.client
import json
import logging
import os
import re
import threading
import time
from collections import deque
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit
from uuid import UUID, uuid4

import psycopg

from feedback import AVERAGE, DETAIL_TYPE, ROOT, SOURCE, DataStore, Intake, consume, handle, iso

TABLES = (
    "announcements.announcement", "feedback.feedback", "user_preferences.user_preference",
    "portal_operations.notification", "portal_operations.saved_search",
    "portal_operations.audit_entry", "portal_operations.billing_statement", "portal_operations.profile_photo",
)


def check(condition, message):
    if not condition:
        raise AssertionError(message)


class LocalDataApi:
    def __init__(self, dsn):
        self.connections = {
            "read": psycopg.connect(dsn, autocommit=True, options="-c statement_timeout=5000"),
            "write": psycopg.connect(dsn, autocommit=True, options="-c statement_timeout=5000"),
        }

    def close(self):
        for conn in self.connections.values():
            conn.close()

    def execute_statement(self, *, sql, parameters, **_):
        params = {}
        for param in parameters:
            value = next(iter(param["value"].values()))
            if param.get("typeHint") == "TIMESTAMP":
                value = datetime.fromisoformat(value)
            params[param["name"]] = value
        statement = re.sub(r":([A-Za-z][A-Za-z0-9]*)", r"%(\1)s", sql)
        mode = "read" if sql.startswith("SELECT") else "write"
        with self.connections[mode].cursor() as cursor:
            cursor.execute(statement, params)
            if cursor.description is None:
                return {"numberOfRecordsUpdated": cursor.rowcount}
            return {"records": [
                [{"longValue" if isinstance(value, int) else "stringValue": value} for value in row]
                for row in cursor.fetchall()
            ]}


class LocalEventPath:
    def __init__(self, store):
        self.store = store
        self.lock = threading.Condition()
        self.pending = deque()
        self.in_flight = 0
        self.dlq = []
        self.reads = 0
        self.stopping = False
        self.worker = threading.Thread(target=self.poll, daemon=True)
        self.worker.start()

    def put_events(self, *, Entries):
        entry, = Entries
        detail = json.loads(entry["Detail"])
        message_id = str(uuid4())
        body = json.dumps({
            "source": entry["Source"], "detail-type": entry["DetailType"], "detail": detail,
        })
        with self.lock:
            self.pending.append(({"messageId": message_id, "body": body}, 1))
            self.lock.notify()
        return {"FailedEntryCount": 0, "Entries": [{"EventId": message_id}]}

    def poll(self):
        log = logging.getLogger("standin")
        while True:
            with self.lock:
                self.lock.wait_for(lambda: self.pending or self.stopping)
                if self.stopping:
                    return
                record, attempt = self.pending.popleft()
                self.in_flight += 1
                self.reads += 1
            log.info("queue read messageId=%s attempt=%s", record["messageId"], attempt)
            result = consume({"Records": [record]}, self.store)
            with self.lock:
                self.in_flight -= 1
                if result["batchItemFailures"]:
                    if attempt == 5:
                        self.dlq.append(record)
                    else:
                        self.pending.append((record, attempt + 1))

    def depth(self):
        with self.lock:
            return {
                "queue": {"ApproximateNumberOfMessagesVisible": len(self.pending),
                          "ApproximateNumberOfMessagesNotVisible": self.in_flight},
                "dlq": {"ApproximateNumberOfMessagesVisible": len(self.dlq),
                        "ApproximateNumberOfMessagesNotVisible": 0},
            }

    def close(self):
        with self.lock:
            self.stopping = True
            self.lock.notify()
        self.worker.join(timeout=6)


def start_gateway(path, store):
    class Gateway(BaseHTTPRequestHandler):
        def do_GET(self):
            parts = urlsplit(self.path)
            query = parse_qs(parts.query, keep_blank_values=True)
            response = handle({
                "httpMethod": self.command,
                "path": parts.path,
                "headers": dict(self.headers.items()),
                "multiValueQueryStringParameters": query,
                "body": self.rfile.read(int(self.headers.get("Content-Length", "0"))).decode("utf-8"),
            }, Intake(path, "local-feedback"), store)
            body = response["body"].encode("utf-8")
            self.send_response(response["statusCode"])
            for key, value in response["headers"].items():
                self.send_header(key, value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_POST = do_GET

        def log_message(self, fmt, *args):
            logging.getLogger("gateway").info(fmt, *args)

    gateway = ThreadingHTTPServer(("127.0.0.1", 0), Gateway)
    threading.Thread(target=gateway.serve_forever, daemon=True).start()
    return gateway


def request_headers(case):
    headers = dict(case.get("headers") or {})
    for field, name in (("accept", "Accept"), ("contentType", "Content-Type")):
        if field in case and name.lower() not in {key.lower() for key in headers}:
            headers[name] = case[field]
    return headers


def request(port, case):
    body = case.get("body")
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=6)
    start = time.monotonic()
    try:
        conn.request(case["method"], case["path"], body.encode("utf-8") if body else body, request_headers(case))
        response = conn.getresponse()
        data = response.read()
        media = response.headers.get_content_type() if response.getheader("Content-Type") else None
        return response.status, media, json.loads(data) if data else None, (time.monotonic() - start) * 1000
    finally:
        conn.close()


def checksums(conn, initial_only=False):
    result = {}
    for table in TABLES:
        where = "WHERE submission_id IS NULL" if initial_only and table == "feedback.feedback" else ""
        with conn.cursor() as cur:
            cur.execute(f"SELECT to_jsonb(t)::text FROM {table} t {where} ORDER BY 1")
            digest = hashlib.sha256()
            count = 0
            for row, in cur:
                digest.update(row.encode("utf-8") + b"\n")
                count += 1
        result[table] = {"count": count, "sha256": digest.hexdigest()}
    return result


def materialized(conn, where="submission_id IS NOT NULL", params=()):
    return conn.execute(
        "SELECT submission_id, id, user_id, rating, message, created_at FROM feedback.feedback "
        f"WHERE {where} ORDER BY created_at DESC, id DESC", params,
    ).fetchall()


def compare_read(conn, result, case, identities):
    parts = urlsplit(case["path"])
    user_id = ",".join(parse_qs(parts.query, keep_blank_values=True)["userId"])
    rows = materialized(conn, "user_id = %s", (user_id,))
    check(len(rows) == len(result), "read count does not match store")
    normalized = []
    for (submission, row_id, user, rating, message, created), actual in zip(rows, result):
        check(actual == {"id": row_id, "userId": user, "rating": rating, "message": message,
                         "createdAt": iso(created.replace(tzinfo=timezone.utc))},
              "GET response differs from its persisted row")
        normalized.append({**actual, **({
            "id": identities[submission], "createdAt": "<acceptance time>",
        } if submission else {})})
    return normalized


def wait_drained(java, path, deadline):
    end = time.monotonic() + deadline
    while time.monotonic() < end:
        depth = path.depth()
        check(not any(depth["dlq"].values()), "local DLQ is nonzero")
        outstanding = java.execute("SELECT count(*) FROM feedback.submission_outbox").fetchone()[0]
        if not any(depth["queue"].values()) and outstanding == 0:
            return
        time.sleep(0.02)
    raise AssertionError(f"consumption deadline ({deadline}s) exceeded")


def replay(cases, java_port, gateway_port, stores, path, deadline, *, slow=False, duplicate=False):
    accepted = [{}, {}]
    results = []
    samples = []
    monitor_stop = threading.Event()

    def monitor():
        while not monitor_stop.is_set():
            samples.append({"monotonic_ms": round(time.monotonic() * 1000), **path.depth()})
            monitor_stop.wait(0.02)

    monitor_thread = threading.Thread(target=monitor)
    monitor_thread.start()
    reads_before = path.reads
    try:
        pending = False
        for case in cases:
            label = case["id"]
            item = {"case": label, "method": case["method"], "path": case["path"]}
            try:
                expected = case.get("status", 202 if case["method"] == "POST" else 200)
                if case["method"] == "GET" and pending:
                    wait_drained(stores[0], path, deadline)
                    pending = False
                replies = [request(port, case) for port in (java_port, gateway_port)]
                item["status"] = [reply[0] for reply in replies]
                item["latency_ms"] = [round(reply[3], 2) for reply in replies]
                for i, (status, media, body, _) in enumerate(replies):
                    if status == 202:
                        check(set(body) == {"submissionId"}, "unexpected acceptance body")
                        sid = body["submissionId"]
                        check(str(UUID(sid)) == sid and sid not in accepted[i], "invalid or repeated ID")
                        accepted[i][sid] = (label, json.loads(case["body"]))
                media = None if expected == 406 else "application/json"
                check(all(r[0] == expected and r[1] == media for r in replies),
                      f"status or media mismatch (expected {expected} {media})")
                if expected == 202:
                    pending = True
                    item["submissions"] = [reply[2]["submissionId"] for reply in replies]
                    if slow:
                        check(max(reply[3] for reply in replies) < 250, "acceptance exceeded 250ms budget")
                elif expected == 406:
                    check(all(reply[2] is None for reply in replies), "406 must not return a receipt")
                elif expected >= 400:
                    bodies = [{k: v for k, v in reply[2].items() if k != "timestamp"} for reply in replies]
                    check(bodies[0] == bodies[1], f"validation bodies differ: {bodies}")
                    check(all(isinstance(reply[2].get("timestamp"), str) for reply in replies),
                          "validation response timestamp missing")
                elif case["path"] == AVERAGE:
                    check(replies[0][2] == replies[1][2], "average ratings differ")
                else:
                    bodies = [compare_read(conn, reply[2], case, {
                        sid: value[0] for sid, value in ids.items()
                    }) for conn, reply, ids in zip(stores, replies, accepted)]
                    check(bodies[0] == bodies[1], "normalized GET bodies differ")
                item["passed"] = True
            except Exception as exc:
                item.update(passed=False, failure=str(exc))
                logging.getLogger("replay").exception("case %s failed", label)
            results.append(item)
        if slow:
            check(any(path.depth()["queue"].values()), "slow consumer already drained at last 202")
        wait_drained(stores[0], path, deadline)
        duplicate_id = None
        if duplicate:
            sid, (_, submitted) = next(iter(accepted[1].items()))
            row, = materialized(stores[1], "submission_id = %s", (sid,))
            path.put_events(Entries=[{
                "Source": SOURCE, "DetailType": DETAIL_TYPE,
                "Detail": json.dumps({**submitted, "submissionId": sid,
                                      "acceptedAt": iso(row[-1].replace(tzinfo=timezone.utc))}),
            }])
            wait_drained(stores[0], path, deadline)
            check(materialized(stores[1], "submission_id = %s", (sid,)) == [row],
                  "duplicate delivery changed the persisted row")
            duplicate_id = sid
        return results, accepted, samples, {
            "queue_reads": path.reads - reads_before,
            "duplicate_delivery_id": duplicate_id,
        }
    finally:
        samples.append({"monotonic_ms": round(time.monotonic() * 1000), **path.depth()})
        monitor_stop.set()
        monitor_thread.join()


def reconcile(stores, runs, baseline):
    rows_by_case = []
    checks = []
    for index, conn in enumerate(stores):
        all_ids = {sid: value for _, accepted, _, _ in runs for sid, value in accepted[index].items()}
        check(checksums(conn, initial_only=True) == baseline, "seeded rows changed")
        rows = materialized(conn)
        dupe_count = len(rows) - len({row[0] for row in rows})
        check(dupe_count == 0 and set(all_ids) == {row[0] for row in rows},
              "lost, unexpected, or duplicate persisted submissions")
        normalized = {}
        for sid, _, user, rating, message, _ in rows:
            label, payload = all_ids[sid]
            normalized[label] = {"userId": user, "rating": rating, "message": message}
            check(payload == normalized[label], f"persisted fields do not match accepted payload ({label})")
        checks.append({"accepted": len(all_ids), "persisted": len(rows), "duplicates": dupe_count})
        rows_by_case.append(normalized)
    check(rows_by_case[0] == rows_by_case[1], "stores differ after mapping by submission")
    return checks


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--requests", type=Path, required=True)
    ap.add_argument("--seed", type=Path, required=True)
    ap.add_argument("--java-port", type=int, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=args.out / "processing.log", filemode="w", level=logging.INFO,
                        format="%(asctime)s %(name)s %(message)s")
    os.environ.update(CLUSTER_ARN="local-feedback", SECRET_ARN="local-feedback", DB_NAME="local-feedback")
    java, db = [psycopg.connect(os.environ[k], autocommit=True) for k in ("JAVA_DSN", "LAMBDA_DSN")]
    data_api = LocalDataApi(os.environ["LAMBDA_DSN"])
    store = DataStore(data_api)
    path = LocalEventPath(store)
    gateway = start_gateway(path, store)
    runs = {}
    try:
        for conn in (java, db):
            conn.execute(args.seed.read_text())
        baseline = checksums(java)
        check(baseline == checksums(db), "initial fixture differs across stores")
        cases = [case for case in json.loads(args.requests.read_text())["cases"] if case["context"] == "feedback"]
        check(len(cases) == 555, f"expected 555 feedback cases, got {len(cases)}")
        validation = [
            {"method": "GET", "path": ROOT, "status": 400},
            {"method": "POST", "path": ROOT, "status": 400, "contentType": "application/json",
             "body": '{"userId":"validation","rating":"4","message":"x"}'},
            {"method": "POST", "path": ROOT, "status": 400, "contentType": "application/json",
             "body": '{"userId":"validation","rating":4,"message":"x"} {}'},
            {"method": "POST", "path": ROOT, "status": 415, "contentType": "text/plain", "body": "bad"},
            {"method": "POST", "path": ROOT, "status": 406, "accept": "application/xml",
             "contentType": "application/json", "body": '{"userId":"xml-client","rating":5,"message":"On time"}'},
            {"method": "GET", "path": ROOT + "?" + urlencode({"userId": "an empty + user/&"})},
        ]
        for index, case in enumerate(validation):
            case["id"] = f"validation-{index}"
        settings = (args.java_port, gateway.server_port, (java, db), path, 12)
        runs["corpus"] = replay(cases, *settings, duplicate=True)
        runs["validation"] = replay(validation, *settings)
        db.execute("""
            CREATE FUNCTION feedback.local_latency() RETURNS trigger LANGUAGE plpgsql AS $$
              BEGIN PERFORM pg_sleep(0.30); RETURN NEW; END
            $$;
            CREATE TRIGGER local_latency BEFORE INSERT ON feedback.feedback
            FOR EACH ROW EXECUTE FUNCTION feedback.local_latency();
        """)
        slow_cases = [
            {"id": f"slow-{i}", "method": "POST", "path": ROOT, "contentType": "application/json",
             "body": json.dumps({"userId": f"local-slow-{i}", "rating": 4, "message": "slow-db run"})}
            for i in range(12)
        ]
        runs["slow_db"] = replay(slow_cases, *settings, slow=True)
        final = reconcile((java, db), runs.values(), baseline)
        summary = {"baseline": baseline, "final": dict(zip(("java", "lambda"), final)), "phases": {}}
        for name, (results, accepted, samples, metadata) in runs.items():
            passed = sum(result["passed"] for result in results)
            depth = max(sum(sample["dlq"].values()) for sample in samples)
            check(depth == 0, f"{name}: nonzero sampled DLQ")
            check(metadata["queue_reads"] == len(accepted[1]) + bool(metadata["duplicate_delivery_id"]),
                  f"{name}: missing or retried deliveries")
            summary["phases"][name] = {
                "selected": len(results), "passed": passed, "failed": len(results) - passed, "unrun": 0,
                "accepted": [len(ids) for ids in accepted],
                "max_latency_ms": [max(r["latency_ms"][i] for r in results if "latency_ms" in r) for i in range(2)],
                "max_queue_visible": max(s["queue"]["ApproximateNumberOfMessagesVisible"] for s in samples),
                "max_queue_in_flight": max(s["queue"]["ApproximateNumberOfMessagesNotVisible"] for s in samples),
                "max_dlq": depth, "depth_samples": len(samples), **metadata,
            }
        (args.out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
        print(json.dumps({"final": summary["final"], **summary["phases"]}, indent=2))
        return int(any(p["failed"] for p in summary["phases"].values()))
    finally:
        for name, (results, _, samples, _) in runs.items():
            for suffix, records in (("cases", results), ("depth", samples)):
                (args.out / f"{name}-{suffix}.jsonl").write_text(
                    "".join(json.dumps(row) + "\n" for row in records)
                )
        gateway.shutdown()
        gateway.server_close()
        path.close()
        data_api.close()
        java.close()
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
