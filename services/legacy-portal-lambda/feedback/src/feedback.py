import base64
import binascii
import json
import logging
import os
import re
from datetime import datetime, timezone
from http import HTTPStatus
from uuid import UUID, uuid4

LOG = logging.getLogger(__name__)
ROOT = "/api/feedback"
AVERAGE = ROOT + "/average-rating"
SOURCE = "otterworks.portal.feedback"
DETAIL_TYPE = "FeedbackSubmitted.v1"
TRIM = "".join(map(chr, range(33)))
MEDIA_TOKEN = r"[!#$%&'*+.^_`|~0-9A-Za-z-]+"
QUOTED = r'"(?:[\t !#-\[\]-~\x80-\xff]|\\[\t -~\x80-\xff])*"'
OWS = r"[ \t]*"
MEDIA_PARAM = rf"{OWS};(?:{OWS}({MEDIA_TOKEN}){OWS}={OWS}({MEDIA_TOKEN}|{QUOTED}))?"
MEDIA_PARAMS = re.compile(MEDIA_PARAM)
MEDIA_RANGE = re.compile(rf"{OWS}(?:({MEDIA_TOKEN}(?:/{MEDIA_TOKEN})?)((?:{MEDIA_PARAM})*))?{OWS}(?:,|\Z)")
QUALITY = re.compile(r"(?:0(?:\.[0-9]{0,3})?|1(?:\.0{0,3})?)")

INSERT = (
    "INSERT INTO feedback.feedback (submission_id, user_id, rating, message, created_at) "
    "VALUES (:submissionId, :userId, :rating, :message, :createdAt) "
    "ON CONFLICT (submission_id) DO NOTHING"
)
BY_USER = (
    "SELECT id, user_id, rating, message, CAST(created_at AS text) FROM feedback.feedback "
    "WHERE user_id = :userId ORDER BY created_at DESC, id DESC"
)
AVERAGE_SQL = "SELECT count(*), COALESCE(sum(rating), 0) FROM feedback.feedback"


def utc_now():
    return datetime.now(timezone.utc)


def iso(dt):
    precision = "seconds" if not dt.microsecond else (
        "milliseconds" if dt.microsecond % 1000 == 0 else "microseconds"
    )
    return dt.isoformat(timespec=precision).replace("+00:00", "Z")


def parse_accepted_at(value):
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    return datetime.fromisoformat(value)


def json_response(status, body):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body, separators=(",", ":"), ensure_ascii=True),
        "isBase64Encoded": False,
    }


def error(status, path):
    return json_response(status, {
        "timestamp": utc_now().isoformat(timespec="milliseconds"),
        "status": status,
        "error": HTTPStatus(status).phrase,
        "path": path,
    })


def validate(body):
    if not isinstance(body, dict):
        raise ValueError("expected an object")
    user_id, rating, message = (body.get(key) for key in ("userId", "rating", "message"))
    if type(rating) is not int or not 1 <= rating <= 5:
        raise ValueError("rating")
    for value, limit in ((user_id, 100), (message, 2000)):
        if (not isinstance(value, str) or not value.strip(TRIM) or "\0" in value
                or len(value.encode("utf-16-le")) // 2 > limit):
            raise ValueError("text")
    return {"userId": user_id, "rating": rating, "message": message}


def aws_client(service):
    import boto3
    from botocore.config import Config

    return boto3.client(service, config=Config(
        connect_timeout=2, read_timeout=4 if service == "events" else 22,
        retries={"total_max_attempts": 1},
    ))


class DataStore:
    def __init__(self, client):
        self.client = client

    def execute(self, sql, parameters=()):
        return self.client.execute_statement(
            resourceArn=os.environ["CLUSTER_ARN"], secretArn=os.environ["SECRET_ARN"],
            database=os.environ["DB_NAME"], sql=sql, parameters=list(parameters),
        )

    def persist(self, detail):
        values = [
            {"name": name, "value": {"stringValue": detail[name]}}
            for name in ("submissionId", "userId", "message")
        ]
        created_at = parse_accepted_at(detail["acceptedAt"])
        values.extend([
            {"name": "rating", "value": {"longValue": detail["rating"]}},
            {"name": "createdAt", "typeHint": "TIMESTAMP", "value": {
                "stringValue": created_at.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f"),
            }},
        ])
        return self.execute(INSERT, values)["numberOfRecordsUpdated"] == 1

    def by_user(self, user_id):
        result = self.execute(BY_USER, [{"name": "userId", "value": {"stringValue": user_id}}])
        return [
            {"id": row[0]["longValue"], "userId": row[1]["stringValue"],
             "rating": row[2]["longValue"], "message": row[3]["stringValue"],
             "createdAt": iso(datetime.fromisoformat(row[4]["stringValue"]).replace(tzinfo=timezone.utc))}
            for row in result.get("records", [])
        ]

    def average(self):
        count, total = (cell["longValue"] for cell in self.execute(AVERAGE_SQL)["records"][0])
        return total / count if count else 0.0


class Intake:
    def __init__(self, client, bus):
        self.client = client
        self.bus = bus

    def accept(self, payload):
        submission_id = str(uuid4())
        result = self.client.put_events(Entries=[{
            "EventBusName": self.bus,
            "Source": SOURCE,
            "DetailType": DETAIL_TYPE,
            "Detail": json.dumps({**payload, "submissionId": submission_id, "acceptedAt": iso(utc_now())}),
        }])
        entries = result.get("Entries", [])
        if result.get("FailedEntryCount") != 0 or len(entries) != 1 or not entries[0].get("EventId"):
            raise RuntimeError("EventBridge did not confirm acceptance")
        return submission_id


def invalid_constant(_):
    raise ValueError("invalid JSON constant")


def accepts_json(value):
    specificity = {"*": 0, "*/*": 0, "application/*": 1, "application/json": 2}
    empty = True
    matches = []
    offset = 0
    while offset < len(value):
        entry = MEDIA_RANGE.match(value, offset)
        if not entry:
            return False
        offset = entry.end()
        media_type = entry[1]
        if media_type is None:
            continue
        empty = False
        media_type = media_type.lower()
        if media_type != "*" and ("/" not in media_type or media_type.startswith("*/") and media_type != "*/*"):
            return False
        quality, profile = 1, False
        for name, parameter in MEDIA_PARAMS.findall(entry[2]):
            if name.lower() == "q":
                if not QUALITY.fullmatch(parameter):
                    return False
                quality = float(parameter)
            elif name:
                profile = True
        if media_type in specificity and not profile:
            matches.append((specificity[media_type], quality))
    return empty or max(matches, default=(-1, 0))[1] > 0


def accepts_json_response(event, headers):
    multi_headers = {key.lower(): values for key, values in (event.get("multiValueHeaders") or {}).items()}
    accept = ",".join(multi_headers.get("accept") or [headers.get("accept") or ""])
    return accepts_json(accept)


def not_acceptable():
    return {"statusCode": 406, "headers": {"Content-Type": "application/json"},
            "body": "", "isBase64Encoded": False}


def read(event, headers, path, store):
    if not accepts_json_response(event, headers):
        return not_acceptable()
    user_id = (event.get("queryStringParameters") or {}).get("userId")
    values = (event.get("multiValueQueryStringParameters") or {}).get("userId")
    if values:
        user_id = ",".join(values)
    if path == ROOT and user_id is None:
        return error(400, path)
    try:
        if os.getenv("FAIL_READS") == "1":
            return error(500, path)
        body = store.by_user(user_id) if path == ROOT else {"averageRating": store.average()}
        return json_response(200, body)
    except Exception:
        LOG.exception("feedback read failed")
        return error(500, path)


def handle(event, intake, store):
    http = event.get("requestContext", {}).get("http", {})
    method = event.get("httpMethod") or http.get("method")
    path = event.get("path") or event.get("rawPath") or http.get("path") or ROOT
    headers = {key.lower(): value for key, value in (event.get("headers") or {}).items()}
    if path == ROOT and method == "POST":
        content_type = (headers.get("content-type") or "").split(";", 1)[0].strip().lower()
        if content_type != "application/json" and not (
            content_type.startswith("application/") and content_type.endswith("+json")
            and len(content_type) > len("application/+json")
        ):
            return error(415, path)
        if not accepts_json_response(event, headers):
            return not_acceptable()
        try:
            body = event.get("body") or ""
            if event.get("isBase64Encoded"):
                body = base64.b64decode(body, validate=True).decode("utf-8")
            payload = validate(json.loads(body, parse_constant=invalid_constant))
        except (ValueError, binascii.Error, RecursionError):
            return error(400, path)
        try:
            return json_response(202, {"submissionId": intake.accept(payload)})
        except Exception:
            LOG.exception("feedback enqueue failed")
            return error(503, path)
    if method in ("GET", "HEAD") and path in (ROOT, AVERAGE):
        response = read(event, headers, path, store)
        response["headers"]["Vary"] = "Accept"
        if method == "HEAD":
            response["body"] = ""
        return response
    if method == "OPTIONS" and path in (ROOT, AVERAGE):
        allow = "GET,HEAD,POST,OPTIONS" if path == ROOT else "GET,HEAD,OPTIONS"
        return {"statusCode": 200, "headers": {"Allow": allow}, "body": ""}
    return error(405 if path in (ROOT, AVERAGE) else 404, path)


def consume(event, store):
    failures = []
    for record in event["Records"]:
        message_id = record["messageId"]
        try:
            envelope = json.loads(record["body"])
            if envelope["source"] != SOURCE or envelope["detail-type"] != DETAIL_TYPE:
                raise ValueError("unexpected event")
            detail = envelope["detail"]
            validate(detail)
            submission_id = detail["submissionId"]
            if str(UUID(submission_id)) != submission_id:
                raise ValueError("noncanonical submission ID")
            if parse_accepted_at(detail["acceptedAt"]).utcoffset() is None:
                raise ValueError("acceptance timestamp is missing offset")
            inserted = store.persist(detail)
            LOG.info("feedback consumed messageId=%s submissionId=%s inserted=%s",
                     message_id, submission_id, inserted)
        except Exception:
            LOG.exception("feedback consume failed messageId=%s", message_id)
            failures.append({"itemIdentifier": message_id})
    return {"batchItemFailures": failures}


class LazyClient:
    def __init__(self, service):
        self.service = service
        self.client = None

    def __getattr__(self, name):
        if self.client is None:
            self.client = aws_client(self.service)
        return getattr(self.client, name)


STORE = DataStore(LazyClient("rds-data"))
EVENTS = LazyClient("events")


def api_handler(event, _context):
    return handle(event, Intake(EVENTS, os.environ["FEEDBACK_BUS_ARN"]), STORE)


def consumer_handler(event, _context):
    LOG.setLevel(logging.INFO)
    return consume(event, STORE)
