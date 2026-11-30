#!/usr/bin/env python3
"""Compare the assigned announcements/common cases against two live PostgreSQL-backed targets."""

import argparse
import hashlib
import http.client
import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

SCOPES = ("announcements", "common")
ANNOUNCEMENTS = "announcements.announcement"
TABLES = {
    ANNOUNCEMENTS: "id",
    "feedback.feedback": "id",
    "user_preferences.user_preference": "user_id",
    "portal_operations.notification": "id",
    "portal_operations.saved_search": "id",
    "portal_operations.audit_entry": "id",
    "portal_operations.billing_statement": "id",
    "portal_operations.profile_photo": "id",
}
WRITES = {"POST", "PUT", "PATCH", "DELETE"}
ERROR_TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}\+00:00")
INSTANT = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{3,9})?Z")


def selected_cases(cases):
    for case in cases:
        if case["context"] in SCOPES:
            yield case


def send(base, case):
    url = urlsplit(base)
    connection = (http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection)(
        url.hostname, url.port, timeout=35
    )
    headers = {"Accept": case.get("accept", "application/json"), **case.get("headers", {})}
    body = case.get("body")
    if body is not None:
        headers.setdefault("Content-Type", case.get("contentType", "application/json"))
        if not isinstance(body, str):
            body = json.dumps(body)
        body = body.encode(case.get("bodyEncoding", "utf-8"))
    try:
        connection.request(case["method"], url.path.rstrip("/") + case["path"], body=body, headers=headers)
        response = connection.getresponse()
        return {
            "status": response.status,
            "mediaType": (response.getheader("Content-Type") or "").split(";", 1)[0].lower(),
            "body": response.read().decode("utf-8"),
            "requestId": response.getheader("apigw-requestid") or response.getheader("x-amzn-RequestId"),
        }
    except (OSError, http.client.HTTPException, UnicodeError) as error:
        return {"transportError": str(error)}
    finally:
        connection.close()


def normalized_body(response):
    raw = response["body"]
    try:
        body = json.loads(raw)
    except ValueError:
        return raw
    if isinstance(body, dict):
        if response["status"] >= 400 and ERROR_TIME.fullmatch(str(body.get("timestamp", ""))):
            body["timestamp"] = "<Spring error timestamp>"
        if response["status"] == 201 and INSTANT.fullmatch(str(body.get("createdAt", ""))):
            body["createdAt"] = "<creation instant>"
    return body


def compare(left, right):
    if "transportError" in left or "transportError" in right:
        return ["transport failure"]
    differences = [key for key in ("status", "mediaType") if left[key] != right[key]]
    if normalized_body(left) != normalized_body(right):
        differences.append("body")
    return differences


def snapshot(dsn, tables, created_ids=()):
    import psycopg
    from psycopg import sql

    result = {}
    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
        for table in tables:
            identifier = sql.Identifier(*table.split("."))
            pk = sql.Identifier(TABLES[table])
            cur.execute(sql.SQL("SELECT count(*) FROM {}").format(identifier))
            count = cur.fetchone()[0]
            digest = hashlib.sha256()
            query = sql.SQL("SELECT to_jsonb(r) FROM {} r ORDER BY {}").format(identifier, pk)
            for row, in cur.execute(query):
                if table == ANNOUNCEMENTS and row["id"] in created_ids:
                    row["created_at"] = "<creation instant>"
                digest.update(json.dumps(row, sort_keys=True, ensure_ascii=False).encode("utf-8") + b"\n")
            result[table] = {"count": count, "sha256": digest.hexdigest()}
    return result


def empty_counts(selected):
    return {"selected": selected, "passed": 0, "failed": 0, "unrun": selected}


def record(counts, failed):
    counts["unrun"] -= 1
    counts["failed" if failed else "passed"] += 1


def execute(cases, bases, stores, send_case=send, read_state=snapshot):
    cases = list(selected_cases(cases))
    counts = {
        scope: {
            "api": empty_counts(sum(c["context"] == scope for c in cases)),
            "storedData": empty_counts(sum(c["context"] == scope and c["method"] in WRITES for c in cases)),
        }
        for scope in SCOPES
    }
    starting = {target: read_state(dsn, TABLES) for target, dsn in stores.items()}
    initial_equal = starting["java"] == starting["lambda"]
    report = {"counts": counts, "startingState": {"equal": initial_equal, **starting}, "results": []}
    if not initial_equal:
        return report

    created = set()
    for case in cases:
        java = send_case(bases["java"], case)
        target = send_case(bases["lambda"], case)
        differences = compare(java, target)
        result = {
            "id": case["id"], "context": case["context"], "method": case["method"], "path": case["path"],
            "javaStatus": java.get("status"), "lambdaStatus": target.get("status"),
            "lambdaRequestId": target.get("requestId"), "apiDifferences": differences,
        }
        if differences:
            result.update(javaResponse=java, lambdaResponse=target)
        case_counts = counts[case["context"]]
        record(case_counts["api"], bool(differences))
        if case["method"] in WRITES:
            if not differences and java["status"] == 201 and case["context"] == "announcements":
                created.add(json.loads(java["body"])["id"])
            state = {name: read_state(dsn, (ANNOUNCEMENTS,), created) for name, dsn in stores.items()}
            result["storedData"] = {"equal": state["java"] == state["lambda"], **state}
            record(case_counts["storedData"], not result["storedData"]["equal"])
        report["results"].append(result)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--requests", type=Path, required=True)
    parser.add_argument("--seed", type=Path, required=True)
    parser.add_argument("--java", required=True)
    parser.add_argument("--lambda", dest="lambda_base", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    request_bytes = args.requests.read_bytes()
    corpus = json.loads(request_bytes)["cases"]
    bases = {"java": args.java, "lambda": args.lambda_base}
    stores = {"java": os.environ["JAVA_DB_DSN"], "lambda": os.environ["LAMBDA_DB_DSN"]}
    report = execute(corpus, bases, stores)
    report.update(
        runToken=os.environ.get("RUN_TOKEN"),
        bases=bases,
        requestsSha256=hashlib.sha256(request_bytes).hexdigest(),
        seedSha256=hashlib.sha256(args.seed.read_bytes()).hexdigest(),
    )
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print("Starting state (row counts and SHA-256):", "identical" if report["startingState"]["equal"] else "different")
    print("scope / assertion: selected / passed / failed / unrun")
    for scope, group in report["counts"].items():
        for assertion, counts in group.items():
            print(f"{scope} / {assertion}: " + " / ".join(map(str, counts.values())))
    print(f"Evidence: {args.output}")
    return int(not report["startingState"]["equal"] or any(
        counts["failed"] or counts["unrun"] for group in report["counts"].values() for counts in group.values()
    ))


if __name__ == "__main__":
    raise SystemExit(main())
