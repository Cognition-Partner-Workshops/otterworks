"""feedback context of services/legacy-portal as a Python 3.12 Lambda (API Gateway v2 payload, RDS Data API).

Mirrors FeedbackController, FeedbackService and FeedbackRepository on the Java portal (Spring Boot 2.7):
  POST /api/feedback                 201 FeedbackResponse, 400 on bean-validation or unreadable body
  GET  /api/feedback?userId=<id>     200 [FeedbackResponse] newest first, 400 without userId
  GET  /api/feedback/average-rating  200 {"averageRating": <double>}
Errors use the Spring Boot default error body (timestamp, status, error, path).
"""
import base64
import json
import math
import os
from datetime import datetime, timezone
from urllib.parse import unquote_plus

ROOT = "/api/feedback"
AVERAGE = "/api/feedback/average-rating"
REASONS = {400: "Bad Request", 404: "Not Found", 405: "Method Not Allowed", 406: "Not Acceptable",
           415: "Unsupported Media Type", 500: "Internal Server Error"}
JSON_HEADERS = {"Content-Type": "application/json"}

INSERT_SQL = ("INSERT INTO feedback.feedback (created_at, message, rating, user_id) "
              "VALUES (:createdAt, :message, :rating, :userId) RETURNING id")
BY_USER_SQL = ("SELECT id, created_at, message, rating, user_id FROM feedback.feedback"
               " WHERE user_id = :userId ORDER BY created_at DESC, id DESC")
AGGREGATE_SQL = "SELECT count(*), coalesce(sum(rating), 0) FROM feedback.feedback"

INT_MIN, INT_MAX = -(2 ** 31), 2 ** 31 - 1


class BadRequest(Exception):
    pass


class DataApiRepository:
    def __init__(self, client=None):
        self._client = client
        self.cluster = os.environ.get("CLUSTER_ARN", "")
        self.secret = os.environ.get("SECRET_ARN", "")
        self.database = os.environ.get("DB_NAME", "legacyportal")

    @property
    def client(self):
        if self._client is None:
            import boto3
            from botocore.config import Config
            region = os.environ.get("AWS_REGION") or (self.cluster.split(":")[3:4] or [None])[0] or None
            self._client = boto3.client("rds-data", region_name=region, config=Config(
                connect_timeout=5, read_timeout=30, retries={"max_attempts": 3, "mode": "standard"}))
        return self._client

    def _execute(self, sql, parameters=()):
        for attempt in range(10):
            try:
                return self.client.execute_statement(
                    resourceArn=self.cluster, secretArn=self.secret, database=self.database,
                    sql=sql, parameters=list(parameters))
            except Exception as exc:  # DatabaseResumingException while Aurora wakes from 0 ACU
                code = getattr(exc, "response", {}).get("Error", {}).get("Code")
                if code != "DatabaseResumingException" or attempt == 9:
                    raise
                import time
                time.sleep(3)

    def insert(self, user_id, rating, message, created_at):
        result = self._execute(INSERT_SQL, [
            {"name": "createdAt", "value": {"stringValue": db_timestamp(created_at)}, "typeHint": "TIMESTAMP"},
            {"name": "message", "value": {"stringValue": message}},
            {"name": "rating", "value": {"longValue": rating}},
            {"name": "userId", "value": {"stringValue": user_id}},
        ])
        return result["records"][0][0]["longValue"]

    def by_user(self, user_id):
        result = self._execute(BY_USER_SQL, [{"name": "userId", "value": {"stringValue": user_id}}])
        return [{"id": r[0]["longValue"], "createdAt": parse_db_timestamp(r[1]["stringValue"]),
                 "message": r[2]["stringValue"], "rating": r[3]["longValue"], "userId": r[4]["stringValue"]}
                for r in result.get("records", [])]

    def aggregate(self):
        row = self._execute(AGGREGATE_SQL)["records"][0]
        return row[0]["longValue"], row[1]["longValue"]


def db_timestamp(instant):
    return instant.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")


def parse_db_timestamp(text):
    """Data API text of a timestamp without time zone; the Java portal reads it in UTC."""
    date, _, clock = text.partition(" ")
    whole, _, fraction = clock.partition(".")
    micros = int((fraction + "000000")[:6]) if fraction else 0
    parsed = datetime.strptime(f"{date} {whole}", "%Y-%m-%d %H:%M:%S")
    return parsed.replace(microsecond=micros, tzinfo=timezone.utc)


def iso_instant(instant):
    """java.time.Instant#toString: fraction omitted at zero, else 3 or 6 digits."""
    instant = instant.astimezone(timezone.utc)
    text = instant.strftime("%Y-%m-%dT%H:%M:%S")
    micros = instant.microsecond
    if micros:
        text += f".{micros // 1000:03d}" if micros % 1000 == 0 else f".{micros:06d}"
    return text + "Z"


def error_timestamp(now):
    return now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}+00:00"


def respond(status, body, headers=None):
    return {"statusCode": status, "headers": dict(headers or JSON_HEADERS),
            "body": body if isinstance(body, str) else json.dumps(body, ensure_ascii=False, separators=(",", ":")),
            "isBase64Encoded": False}


def error(status, path, now=None, headers=None):
    body = {"timestamp": error_timestamp(now or datetime.now(timezone.utc)), "status": status,
            "error": REASONS[status], "path": path}
    return respond(status, body, {**JSON_HEADERS, **(headers or {})})


def header(event, name):
    for key, value in (event.get("headers") or {}).items():
        if key.lower() == name:
            return value
    return None


def query_values(raw, name):
    values = []
    for pair in (raw or "").split("&"):
        if not pair:
            continue
        key, sep, value = pair.partition("=")
        if unquote_plus(key) == name:
            values.append(unquote_plus(value) if sep else "")
    return values


def is_json(content_type):
    media = (content_type or "").split(";", 1)[0].strip().lower()
    return media == "application/json" or (media.startswith("application/") and media.endswith("+json")
                                             and len(media) > len("application/+json"))


def accepts_json(accept):
    if not accept or not accept.strip():
        return True
    for item in accept.split(","):
        parts = item.strip().split(";")
        media = parts[0].strip().lower()
        quality = 1.0
        for p in parts[1:]:
            k, _, v = p.strip().partition("=")
            if k.strip().lower() == "q":
                try:
                    quality = float(v)
                except ValueError:
                    quality = 0.0
        if quality <= 0 or not math.isfinite(quality):
            continue
        if media in ("*/*", "application/*", "application/json") or (
                media.startswith("application/") and media.endswith("+json")):
            return True
    return False


def coerce_string(value):
    """Jackson's coercion of a JSON scalar into a String field."""
    if value is None or isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return json.dumps(value)
    raise BadRequest("not a string")


def coerce_int(value):
    """Jackson's coercion of a JSON value into a primitive int field (null and absent are 0)."""
    if value is None:
        return 0
    if isinstance(value, bool):
        raise BadRequest("boolean for int")
    if isinstance(value, int):
        if not INT_MIN <= value <= INT_MAX:
            raise BadRequest("int overflow")
        return value
    if isinstance(value, float):
        if not math.isfinite(value) or not INT_MIN <= value <= INT_MAX:
            raise BadRequest("int overflow")
        return int(value)
    if isinstance(value, str):
        text = value.strip()
        if text == "":
            return 0
        try:
            number = int(text)
        except ValueError:
            try:
                number = int(float(text))
            except (ValueError, OverflowError):
                raise BadRequest("not an int") from None
        if not INT_MIN <= number <= INT_MAX:
            raise BadRequest("int overflow")
        return number
    raise BadRequest("not an int")


def not_blank(value):
    return value is not None and value.strip() != "" and any(not c.isspace() for c in value)


def parse_submit(event):
    body = event.get("body")
    if body is None or body == "":
        raise BadRequest("missing body")
    if event.get("isBase64Encoded"):
        try:
            body = base64.b64decode(body, validate=True).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            raise BadRequest("undecodable body") from None
    try:
        data = json.loads(body)
    except ValueError:
        raise BadRequest("unreadable JSON") from None
    if data is None:
        raise BadRequest("null body")
    if not isinstance(data, dict):
        raise BadRequest("not an object")
    user_id = coerce_string(data.get("userId"))
    rating = coerce_int(data.get("rating"))
    message = coerce_string(data.get("message"))
    if not (not_blank(user_id) and len(user_id) <= 100 and 1 <= rating <= 5
            and not_blank(message) and len(message) <= 2000):
        raise BadRequest("validation failed")
    return user_id, rating, message


def to_response(row):
    return {"id": row["id"], "userId": row["userId"], "rating": row["rating"], "message": row["message"],
            "createdAt": iso_instant(row["createdAt"])}


def handle(event, repository, now=None):
    path = event.get("rawPath") or ""
    method = (((event.get("requestContext") or {}).get("http") or {}).get("method") or "").upper()
    # FAIL_READS=1 is the canary demo's bad build (make lp-break): the same code, with every GET answering 500.
    if method == "GET" and os.environ.get("FAIL_READS") == "1":
        return error(500, path, now)
    if path in (ROOT, ROOT + "/"):
        allowed = ("GET", "POST")
    elif path in (AVERAGE, AVERAGE + "/"):
        allowed = ("GET",)
    else:
        return error(404, path, now)
    if method not in allowed:
        return error(405, path, now, {"Allow": ", ".join(allowed)})

    if method == "POST":
        if not is_json(header(event, "content-type")):
            return error(415, path, now)
        try:
            user_id, rating, message = parse_submit(event)
        except BadRequest:
            return error(400, path, now)
        if not accepts_json(header(event, "accept")):
            return respond(406, "", {})
        created = now or datetime.now(timezone.utc)
        new_id = repository.insert(user_id, rating, message, created)
        return respond(201, {"id": new_id, "userId": user_id, "rating": rating, "message": message,
                             "createdAt": iso_instant(created)})

    if path.startswith(AVERAGE):
        if not accepts_json(header(event, "accept")):
            return respond(406, "", {})
        count, total = repository.aggregate()
        return respond(200, {"averageRating": float(total) / count if count else 0.0})

    values = query_values(event.get("rawQueryString"), "userId")
    if not values:
        return error(400, path, now)
    if not accepts_json(header(event, "accept")):
        return respond(406, "", {})
    return respond(200, [to_response(r) for r in repository.by_user(",".join(values))])


_REPOSITORY = None


def handler(event, context):
    global _REPOSITORY
    if _REPOSITORY is None:
        _REPOSITORY = DataApiRepository()
    try:
        return handle(event or {}, _REPOSITORY)
    except Exception as exc:  # noqa: BLE001 - the Java portal answers 500 with the Boot error body
        print(f"feedback handler error: {type(exc).__name__}: {exc}")
        return error(500, (event or {}).get("rawPath") or "")
