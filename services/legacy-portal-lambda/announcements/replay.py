#!/usr/bin/env python3
"""Compare the assigned announcements/common cases against two live PostgreSQL-backed targets."""

import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import http.client
import json
import os
import re
from pathlib import Path
from urllib.parse import quote, urlsplit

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
PG_TIMESTAMP = re.compile(r"(\d{4}-\d\d-\d\d[ T]\d\d:\d\d:\d\d)(?:\.(\d{1,6}))?")
UNKNOWN_VARY = {"origin", "access-control-request-method", "access-control-request-headers"}
SUPPLEMENTAL_CASES = (
    {"id": "unknown-get", "method": "GET", "path": "/does-not-exist", "status": 404},
    {"id": "unknown-post", "method": "POST", "path": "/does-not-exist", "status": 404},
    {"id": "draft-create", "method": "POST", "path": "/api/announcements", "status": 201,
     "body": {"title": "Supplemental draft", "body": "Create, publish, and read", "published": False},
     "published": False},
    {"id": "draft-publish", "method": "POST", "path": "/api/announcements/{id}/publish", "status": 200,
     "published": True},
    {"id": "draft-read", "method": "GET", "path": "/api/announcements/{id}", "status": 200, "published": True},
)
TRANSPORT_HEADERS = {"connection", "content-length", "date", "server", "transfer-encoding",
                     "apigw-requestid", "x-amz-apigw-id", "x-amzn-requestid", "x-amzn-trace-id",
                     "x-lp-local-function"}


def selected_cases(cases):
    for case in cases:
        if case["context"] in SCOPES:
            yield case


def sigv4_headers(method, url, path, body, credentials, region, now):
    access_key, secret, token = credentials
    target = urlsplit(path)
    timestamp = now.strftime("%Y%m%dT%H%M%SZ")
    date = timestamp[:8]
    scope = f"{date}/{region}/execute-api/aws4_request"
    headers = {"host": url.netloc, "x-amz-date": timestamp}
    if token:
        headers["x-amz-security-token"] = token
    names = ";".join(sorted(headers))
    query = "&".join(f"{key}={value}" for key, _, value in sorted(
        pair.partition("=") for pair in target.query.split("&") if pair))
    canonical = "\n".join([method, quote(target.path, safe="/"), query,
                           "".join(f"{key}:{headers[key]}\n" for key in sorted(headers)),
                           names, hashlib.sha256(body or b"").hexdigest()])
    message = "\n".join(["AWS4-HMAC-SHA256", timestamp, scope, hashlib.sha256(canonical.encode()).hexdigest()])
    key = ("AWS4" + secret).encode()
    for part in (date, region, "execute-api", "aws4_request"):
        key = hmac.digest(key, part.encode(), "sha256")
    signature = hmac.digest(key, message.encode(), "sha256").hex()
    headers["authorization"] = (f"AWS4-HMAC-SHA256 Credential={access_key}/{scope}, "
                                f"SignedHeaders={names}, Signature={signature}")
    return headers


def send(base, case, credentials=None, region=None):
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
    path = url.path.rstrip("/") + case["path"]
    if credentials:
        signed = sigv4_headers(case["method"], url, path, body, credentials, region, datetime.now(timezone.utc))
        headers = {key: value for key, value in headers.items() if key.lower() not in signed}
        headers.update(signed)
    try:
        connection.connect()
        peer = connection.sock.getpeername()[0]
        connection.request(case["method"], path, body=body, headers=headers)
        response = connection.getresponse()
        response_headers = {}
        for key, value in response.getheaders():
            response_headers.setdefault(key.lower(), []).append(value)
        return {
            "status": response.status,
            "mediaType": (response.getheader("Content-Type") or "").split(";", 1)[0].lower(),
            "body": response.read().decode("utf-8"),
            "requestId": response.getheader("apigw-requestid") or response.getheader("x-amzn-RequestId"),
            "headers": response_headers,
            "peer": peer,
        }
    except (OSError, http.client.HTTPException, UnicodeError) as error:
        return {"transportError": str(error)}
    finally:
        connection.close()


def pg_instant(value, *, round_fraction=False):
    if not isinstance(value, str) or not INSTANT.fullmatch(value):
        return None
    whole, _, fraction = value[:-1].partition(".")
    nanos = int(fraction.ljust(9, "0"))
    if nanos % 1000 and not round_fraction:
        return None
    try:
        return datetime.fromisoformat(whole) + timedelta(microseconds=(nanos + 500) // 1000)
    except (ValueError, OverflowError):
        return None


def pg_timestamp(value):
    match = PG_TIMESTAMP.fullmatch(value) if isinstance(value, str) else None
    if match is None:
        return None
    whole, fraction = match.groups(default="")
    try:
        return datetime.fromisoformat(whole).replace(microsecond=int(fraction.ljust(6, "0")))
    except ValueError:
        return None


def header_tokens(values):
    return {token.strip() for field in values for token in field.split(",")}


def vary_tokens(values):
    return {token.lower() for token in header_tokens(values)}


def service_headers(response):
    normalizers = {"vary": vary_tokens, "allow": header_tokens}
    return {key: normalizers[key](value) if key in normalizers else value
            for key, value in response["headers"].items() if key not in TRANSPORT_HEADERS}


def normalized_body(response, created_at=None):
    raw = response["body"]
    try:
        body = json.loads(raw)
    except ValueError:
        return raw, False
    if isinstance(body, dict) and response["status"] >= 400 and ERROR_TIME.fullmatch(str(body.get("timestamp", ""))):
        body["timestamp"] = "<Spring error timestamp>"
    changed_creation_time = False
    for row in (body if isinstance(body, list) else [body]):
        if not isinstance(row, dict):
            continue
        identifier = row.get("id")
        timestamp = row.get("createdAt")
        if response["status"] == 201 and pg_instant(timestamp, round_fraction=True) is not None:
            row["createdAt"] = "<creation instant>"
        elif created_at is not None and type(identifier) is int and identifier in created_at:
            if (expected := pg_instant(created_at[identifier])) is not None and expected == pg_instant(timestamp):
                row["createdAt"] = "<creation instant>"
            else:
                changed_creation_time = True
    return body, changed_creation_time


def compare(left, right, left_created_at=None, right_created_at=None):
    if "transportError" in left or "transportError" in right:
        return ["transport failure"]
    differences = [key for key in ("status", "mediaType") if left[key] != right[key]]
    left_body, left_changed = normalized_body(left, left_created_at)
    right_body, right_changed = normalized_body(right, right_created_at)
    if left_changed or right_changed or left_body != right_body:
        differences.append("body")
    if "headers" in left and "headers" in right and service_headers(left) != service_headers(right):
        differences.append("headers")
    return differences


def snapshot(dsn, tables, created_at=None):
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
            remaining = dict(created_at or {}) if table == ANNOUNCEMENTS else {}
            mismatches = {}
            for row, in cur.execute(query):
                if row.get("id") in remaining:
                    expected = pg_instant(remaining.pop(row["id"]))
                    if expected is not None and pg_timestamp(row["created_at"]) == expected:
                        row["created_at"] = "<creation instant>"
                    else:
                        mismatches[row["id"]] = row["created_at"]
                digest.update(json.dumps(row, sort_keys=True, ensure_ascii=False).encode("utf-8") + b"\n")
            result[table] = {"count": count, "sha256": digest.hexdigest()}
            if remaining or mismatches:
                result[table]["timestampMismatches"] = {**dict.fromkeys(remaining), **mismatches}
    return result


def empty_counts(selected):
    return {"selected": selected, "passed": 0, "failed": 0, "unrun": selected}


def record(counts, failed):
    counts["unrun"] -= 1
    counts["failed" if failed else "passed"] += 1


def object_body(response):
    try:
        body = json.loads(response.get("body", ""))
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def execute(cases, bases, stores, send_case=send, read_state=snapshot, starting_state=None, *,
            reference_statuses=None, supplemental=False):
    cases = list(selected_cases(cases))
    counts = {
        scope: {
            "api": empty_counts(sum(c["context"] == scope for c in cases)),
            "storedData": empty_counts(sum(c["context"] == scope and c["method"] in WRITES for c in cases)),
        }
        for scope in SCOPES
    }
    if starting_state is not None and (supplemental or any(group["storedData"]["selected"] for group in counts.values())):
        raise ValueError("An external starting snapshot can only be used for a read-only corpus")
    starting = (starting_state if starting_state is not None else
                {target: read_state(dsn, TABLES) for target, dsn in stores.items()})
    initial_equal = starting["java"] == starting["lambda"]
    report = {"counts": counts, "startingState": {"equal": initial_equal, **starting}, "results": []}
    if supplemental:
        report["supplemental"] = {
            "counts": {"api": empty_counts(len(SUPPLEMENTAL_CASES)),
                       "storedData": empty_counts(sum(c["method"] in WRITES for c in SUPPLEMENTAL_CASES))},
            "results": [],
        }
    if not initial_equal:
        return report

    created = {target: {} for target in bases}
    previous = {target: starting[target].get(ANNOUNCEMENTS) for target in bases}
    draft_id = None
    for case, is_supplemental in [(c, False) for c in cases] + [
            (c, True) for c in SUPPLEMENTAL_CASES if supplemental]:
        scope = case.get("context")
        identifier = case["id"]
        if is_supplemental:
            group = report["supplemental"]
            if "{id}" in case["path"]:
                if draft_id is None:
                    group["results"].append({"id": identifier, "unrun": "No verified draft ID"})
                    continue
                case = {**case, "path": case["path"].format(id=draft_id)}
            case_counts, results = group["counts"], group["results"]
        else:
            case_counts, results = counts[scope], report["results"]
        java = send_case(bases["java"], case)
        target = send_case(bases["lambda"], case)
        responses = {"java": java, "lambda": target}
        announcements = scope == "announcements" or (is_supplemental and "published" in case)
        differences = compare(java, target, created["java"], created["lambda"]) if announcements else compare(java, target)
        expected_status = case["status"] if is_supplemental else (reference_statuses or {}).get(identifier)
        statuses = [response.get("status") for response in responses.values()]
        if expected_status is not None and any(status != expected_status for status in statuses):
            differences.append("expected status")
        if is_supplemental and identifier.startswith("unknown-") and any(
            not UNKNOWN_VARY <= vary_tokens(response.get("headers", {}).get("vary", []))
            for response in responses.values()
        ):
            differences.append("required Vary")
        creating = announcements and case["method"] == "POST" and statuses == [201, 201]
        rows = ({name: object_body(response) for name, response in responses.items()}
                if creating or (is_supplemental and "published" in case) else {})
        if is_supplemental and "published" in case and any(
            row.get("published") is not case["published"] or (draft_id is not None and row.get("id") != draft_id)
            for row in rows.values()
        ):
            differences.append("draft state")
        new_id = None
        if creating:
            ids = [row.get("id") for row in rows.values()]
            instants = {name: pg_instant(row.get("createdAt"), round_fraction=True) for name, row in rows.items()}
            if (any(type(row_id) is not int or row_id <= 0 for row_id in ids) or ids[0] != ids[1]
                    or any(instant is None for instant in instants.values())
                    or any(ids[0] in times for times in created.values())):
                differences.append("created announcement")
            elif not differences:
                new_id = ids[0]
                for name, instant in instants.items():
                    created[name][new_id] = instant.isoformat(timespec="microseconds") + "Z"
        result = {
            "id": identifier, "context": scope, "method": case["method"], "path": case["path"],
            "javaStatus": java.get("status"), "lambdaStatus": target.get("status"),
            "lambdaRequestId": target.get("requestId"), "apiDifferences": differences,
            "javaPeer": java.get("peer"), "lambdaPeer": target.get("peer"),
            "javaHeaders": java.get("headers"), "lambdaHeaders": target.get("headers"),
        }
        if expected_status is not None:
            result["expectedStatus"] = expected_status
        if differences or creating:
            result.update(javaResponse=java, lambdaResponse=target)
        record(case_counts["api"], bool(differences))
        if case["method"] in WRITES:
            state = {name: read_state(dsn, (ANNOUNCEMENTS,), created[name]) for name, dsn in stores.items()}
            current = {name: snapshot.get(ANNOUNCEMENTS) for name, snapshot in state.items()}
            timestamp_mismatch = any(table and table.get("timestampMismatches") for table in current.values())
            stored = {"equal": state["java"] == state["lambda"], **state}
            if (expected_status is not None and expected_status >= 400) or all(
                status is not None and status >= 400 for status in statuses
            ):
                stored["unchanged"] = current == previous
            stored_failed = not stored["equal"] or timestamp_mismatch or stored.get("unchanged") is False
            result["storedData"] = {**stored, "passed": not stored_failed}
            record(case_counts["storedData"], stored_failed)
            previous = current
            if is_supplemental and identifier == "draft-create" and not stored_failed:
                draft_id = new_id
        results.append(result)
    if supplemental:
        report["diagnostics"] = {"lambdaIdentity": send_case(
            bases["lambda"], {"method": "GET", "path": "/__lp_local/identity"})}
    return report


def private_stage_sender(base, region, credentials):
    url = urlsplit(base)
    if (url.scheme != "https" or url.netloc != url.hostname or
            not re.fullmatch(rf"[a-z0-9]+\.execute-api\.{re.escape(region)}\.amazonaws\.com(?:\.cn)?",
                             url.hostname or "")):
        raise ValueError("Private-stage mode requires a regional HTTPS execute-api endpoint")

    def send_case(target, case):
        return send(target, case, credentials if target == base else None, region)

    return send_case


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--requests", type=Path, required=True)
    parser.add_argument("--seed", type=Path, required=True)
    parser.add_argument("--java", required=True)
    parser.add_argument("--lambda", dest="lambda_base", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--private-stage", action="store_true", help="Sign Lambda requests using AWS environment credentials")
    parser.add_argument("--starting-state", type=Path, help="Verified external database snapshot for a read-only corpus")
    parser.add_argument("--java-reference", type=Path, help="Recorded Java corpus used to check expected HTTP statuses")
    parser.add_argument("--supplemental", action="store_true", help="Run separately counted 404 and draft lifecycle checks")
    args = parser.parse_args()
    request_bytes = args.requests.read_bytes()
    corpus = json.loads(request_bytes)["cases"]
    reference_statuses = None
    if args.java_reference:
        reference_bytes = args.java_reference.read_bytes()
        reference_statuses = {case["id"]: case["response"]["status"] for case in json.loads(reference_bytes)["cases"]}
        if any(case["id"] not in reference_statuses for case in selected_cases(corpus)):
            parser.error("--java-reference must include every selected corpus case")
    bases = {"java": args.java, "lambda": args.lambda_base}
    send_case = send
    if args.private_stage:
        credentials = (os.environ.get("AWS_ACCESS_KEY_ID"), os.environ.get("AWS_SECRET_ACCESS_KEY"),
                       os.environ.get("AWS_SESSION_TOKEN"))
        region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION")
        if not all(credentials[:2]) or not region:
            parser.error("--private-stage requires AWS environment credentials and region")
        if bases["java"] == bases["lambda"]:
            parser.error("Java and the private stage must be different targets")
        try:
            send_case = private_stage_sender(bases["lambda"], region, credentials)
        except ValueError as error:
            parser.error(str(error))
    starting_state = None
    if args.starting_state:
        if args.supplemental or any(case["method"] in WRITES for case in selected_cases(corpus)):
            parser.error("--starting-state requires a read-only corpus and no supplemental cases")
        external = json.loads(args.starting_state.read_text())
        starting_state = {side: external.get(side) for side in bases}
        if any(not isinstance(store, dict) or set(store) != set(TABLES) or any(
                not isinstance(row, dict) or type(row.get("count")) is not int or
                not re.fullmatch(r"[0-9a-f]{64}", str(row.get("sha256", ""))) for row in store.values()
        ) for store in starting_state.values()):
            parser.error("--starting-state requires counts and SHA-256 checksums for both stores")
    stores = {} if starting_state else {"java": os.environ["JAVA_DB_DSN"], "lambda": os.environ["LAMBDA_DB_DSN"]}
    report = execute(corpus, bases, stores, send_case=send_case, starting_state=starting_state,
                     reference_statuses=reference_statuses, supplemental=args.supplemental)
    report.update(
        runToken=os.environ.get("RUN_TOKEN"),
        bases=bases,
        requestsSha256=hashlib.sha256(request_bytes).hexdigest(),
        seedSha256=hashlib.sha256(args.seed.read_bytes()).hexdigest(),
    )
    if args.java_reference:
        report["javaReferenceSha256"] = hashlib.sha256(reference_bytes).hexdigest()
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print("Starting state (row counts and SHA-256):", "identical" if report["startingState"]["equal"] else "different")
    print("scope / assertion: selected / passed / failed / unrun")
    groups = dict(report["counts"])
    if args.supplemental:
        groups["supplemental"] = report["supplemental"]["counts"]
    for scope, group in groups.items():
        for assertion, counts in group.items():
            print(f"{scope} / {assertion}: " + " / ".join(map(str, counts.values())))
    print(f"Evidence: {args.output}")
    return int(not report["startingState"]["equal"] or any(
        counts["failed"] or counts["unrun"] for group in groups.values() for counts in group.values()
    ))


if __name__ == "__main__":
    raise SystemExit(main())
