import base64
import json
import os
import re
from datetime import datetime, timezone
from functools import lru_cache
from http import HTTPStatus
from urllib.parse import parse_qs, unquote

from botocore.session import get_session


PREFIX = "/api/announcements"
ITEM = re.compile(PREFIX + r"/([^/]+)")
PUBLISH = re.compile(PREFIX + r"/([^/]+)/publish")
JSON = "application/json"
ACTUATOR = "application/vnd.spring-boot.actuator.v3+json"
BANNER = "OtterWorks Portal (on-prem) - contact portal-support@otterworks.example"
UP = {"status": "UP"}
COMMON = {
    "/health": {"status": "UP", "service": "legacy-portal", "banner": BANNER},
    "/actuator": None,
    "/actuator/health": {"status": "UP", "groups": ["liveness", "readiness"]},
    "/actuator/health/liveness": UP,
    "/actuator/health/readiness": UP,
    "/actuator/info": {},
}

TABLE = "announcements.announcement"
COLUMNS = "id, title, body, published, created_at"
SELECT = f"SELECT {COLUMNS} FROM {TABLE}"
BY_ID = f"{SELECT} WHERE id = :id"
PUBLISHED = f"{SELECT} WHERE published = true ORDER BY created_at DESC"
INSERT = (
    f"INSERT INTO {TABLE} (title, body, published, created_at)"
    f" VALUES (:title, :body, :published, CAST(:created_at AS timestamp)) RETURNING {COLUMNS}"
)
PUBLISH_SQL = (
    f"UPDATE {TABLE} SET title = :title, body = :body, published = :published,"
    " created_at = CAST(:created_at AS timestamp) WHERE id = :id"
)
FIELDS = dict(zip(COLUMNS.split(", "), ("longValue", "stringValue", "stringValue", "booleanValue", "stringValue")))
JAVA_TRIM = "".join(map(chr, range(33)))


@lru_cache
def data_api():
    return get_session().create_client("rds-data", region_name=os.environ["AWS_REGION"])


def execute(sql, *, large_result=False, **values):
    parameters = [{"name": key, "value": {FIELDS[key]: value}} for key, value in values.items()]
    result = data_api().execute_statement(
        resourceArn=os.environ["CLUSTER_ARN"],
        secretArn=os.environ["SECRET_ARN"],
        database=os.environ["DB_NAME"],
        sql=sql,
        parameters=parameters,
        **({"formatRecordsAs": "JSON"} if large_result else {}),
    )
    if "formattedRecords" in result:
        return json.loads(result["formattedRecords"])
    return [{key: cell[field] for (key, field), cell in zip(FIELDS.items(), row)} for row in result.get("records", [])]


def response_row(row):
    created = datetime.fromisoformat(row["created_at"])
    if created.tzinfo is not None:
        created = created.astimezone(timezone.utc).replace(tzinfo=None)
    fraction = f"{created.microsecond:06d}"
    instant = created.isoformat(timespec="seconds")
    if fraction != "000000":
        instant += "." + (fraction[:3] if fraction.endswith("000") else fraction)
    return {
        "id": row["id"], "title": row["title"], "body": row["body"],
        "published": row["published"], "createdAt": instant + "Z",
    }


def proxy(status, body="", media=None, headers=None):
    response_headers = dict(headers or {})
    if media:
        response_headers["content-type"] = media
    return {"statusCode": status, "headers": response_headers, "body": body, "isBase64Encoded": False}


def json_response(status, value, media=JSON, headers=None):
    return proxy(status, json.dumps(value, ensure_ascii=False, separators=(",", ":")), media, headers)


def negotiated_media(accept, available):
    ranges = []
    for option in accept.split(","):
        media, *params = (part.strip().lower() for part in option.split(";"))
        if "/" not in media:
            continue
        try:
            quality = float(next((p[2:] for p in params if p.startswith("q=")), "1"))
        except ValueError:
            continue
        ranges.append((media, quality, media.count("*")))
    for media, quality, _ in sorted(ranges, key=lambda item: (item[2], -item[1])):
        if quality <= 0:
            continue
        group, subtype = media.split("/", 1)
        for candidate in available:
            cgroup, csubtype = candidate.split("/", 1)
            if group in ("*", cgroup) and (subtype in ("*", csubtype)
                                            or subtype.startswith("*+") and csubtype.endswith(subtype[1:])):
                return candidate
        if media.startswith("application/") and media.endswith("+json") and available == (JSON,):
            return JSON if subtype == "*+json" else media
    return None


def standard_error(status, path, accept, headers=None):
    now = datetime.now(timezone.utc)
    if any(value.split(";", 1)[0].strip().lower() == "text/html" for value in accept.split(",")):
        created = now.strftime("%a %b %d %H:%M:%S UTC %Y")
        error = HTTPStatus(status).phrase
        body = (
            "<html><body><h1>Whitelabel Error Page</h1><p>This application has no explicit mapping "
            "for /error, so you are seeing this as a fallback.</p>"
            f"<div id='created'>{created}</div>"
            f"<div>There was an unexpected error (type={error}, status={status}).</div></body></html>"
        )
        return proxy(status, body, "text/html;charset=UTF-8", headers)
    candidate = negotiated_media(accept, (JSON,))
    if not candidate:
        return proxy(status, headers=headers)
    return json_response(status, {
        "timestamp": now.isoformat(timespec="milliseconds"),
        "status": status, "error": HTTPStatus(status).phrase, "path": path,
    }, candidate, headers)


def controller_error(status, message, path, accept):
    media = negotiated_media(accept, (JSON,))
    if not media:
        return standard_error(400 if status == 400 else 500, path, accept)
    return json_response(status, {"error": HTTPStatus(status).phrase, "message": message}, media)


def identifier(value):
    value = "".join(value.split())
    hexadecimal = re.fullmatch(r"(-?)(?:0[xX]|#)([0-9a-fA-F]+)", value)
    if hexadecimal:
        ident = int(hexadecimal[1] + (hexadecimal[2].lstrip("0") or "0"), 16)
    elif re.fullmatch(r"([+-]?)(\d+)", value) and len(value.lstrip("+-0")) <= 19:
        ident = int(("-" if value.startswith("-") else "") + (value.lstrip("+-").lstrip("0") or "0"))
    else:
        raise ValueError(f'For input string: "{value}"')
    if not -(2**63) <= ident < 2**63:
        raise ValueError(f'For input string: "{value}"')
    return ident


def published_only(event):
    raw = event.get("rawQueryString")
    if raw is None:
        value = (event.get("queryStringParameters") or {}).get("publishedOnly", "")
    else:
        value = parse_qs(raw, keep_blank_values=True).get("publishedOnly", [""])[0]
    token = value.strip(JAVA_TRIM).lower()
    if token in ("", "true", "on", "yes", "1"):
        return True
    if token in ("false", "off", "no", "0"):
        return False
    raise ValueError(f"Invalid boolean value [{value}]")


def request_fields(event, content_type):
    raw = event.get("body") or ""
    if event.get("isBase64Encoded"):
        raw = base64.b64decode(raw, validate=True)
        charset = re.search(r';\s*charset\s*=\s*"?([^;"\s]+)', content_type, re.I)
        raw = raw.decode(charset[1] if charset else "utf-8-sig")
    payload, _ = json.JSONDecoder().raw_decode(raw.lstrip("\ufeff \t\n\r"))
    if not isinstance(payload, dict):
        raise ValueError
    fields = {}
    for field, size in (("title", 200), ("body", 4000)):
        value = payload.get(field)
        if isinstance(value, (int, float, bool)):
            value = json.dumps(value)
        if not isinstance(value, str) or not value.strip(JAVA_TRIM) or len(value.encode("utf-16-le")) > 2 * size:
            raise ValueError
        fields[field] = value
    published = payload.get("published")
    if isinstance(published, str):
        token = published.strip()
        if token not in ("", "null", "true", "True", "TRUE", "false", "False", "FALSE"):
            raise ValueError
        published = token in ("true", "True", "TRUE")
    if published is not None and not isinstance(published, (int, bool)):
        raise ValueError
    fields["published"] = bool(published)
    return fields


def dispatch(event, method, path, headers):
    accept = headers.get("accept", "*/*")
    route = "/".join(unquote(segment.split(";", 1)[0]) for segment in path.removesuffix("/").split("/"))
    item = ITEM.fullmatch(route)
    publish = PUBLISH.fullmatch(route)
    actuator_health_subpath = route.startswith("/actuator/health/")
    if route == PREFIX:
        allowed = ("GET", "POST")
    elif item or route in COMMON or actuator_health_subpath:
        allowed = ("GET",)
    elif publish:
        allowed = ("POST",)
    else:
        return standard_error(404, path, accept)
    if method == "OPTIONS":
        options = ("GET", "HEAD", *allowed[1:]) if "GET" in allowed else allowed
        return proxy(200, headers={"allow": ",".join((*options, "OPTIONS"))})
    if ("GET" if method == "HEAD" else method) not in allowed:
        return standard_error(405, path, accept, {"allow": ", ".join(allowed)})

    status, available = 200, (JSON,)
    if route in COMMON or actuator_health_subpath:
        value = COMMON.get(route)
        if route.startswith("/actuator"):
            available = (ACTUATOR, "application/vnd.spring-boot.actuator.v2+json", JSON)
        if actuator_health_subpath and route not in COMMON:
            return proxy(404) if negotiated_media(accept, available) else standard_error(406, path, accept)
        if route == "/actuator":
            scheme = headers.get("x-forwarded-proto", "https")
            host = headers.get("host") or event["requestContext"].get("domainName", "localhost")
            root = f"{scheme}://{host}/actuator"
            value = {"_links": {
                "self": {"href": root, "templated": False},
                "health-path": {"href": f"{root}/health/{{*path}}", "templated": True},
                "health": {"href": f"{root}/health", "templated": False},
                "info": {"href": f"{root}/info", "templated": False},
            }}
    elif route == PREFIX and method == "POST":
        content_type = headers.get("content-type", "")
        media = content_type.split(";", 1)[0].strip().lower()
        if not media and not event.get("body"):
            return standard_error(400, path, accept)
        if media != JSON and not (media.startswith("application/") and media.endswith("+json")):
            return standard_error(415, path, accept, {"accept": "application/json, application/*+json"})
        try:
            values = request_fields(event, content_type)
        except (ValueError, LookupError):
            return standard_error(400, path, accept)
        values["created_at"] = datetime.now(timezone.utc).replace(tzinfo=None).isoformat(sep=" ")
        status, value = 201, response_row(execute(INSERT, **values)[0])
    elif route == PREFIX:
        try:
            only_published = published_only(event)
        except ValueError as exc:
            return controller_error(400, str(exc), path, accept)
        value = [response_row(row) for row in execute(PUBLISHED if only_published else SELECT, large_result=True)]
    else:
        try:
            ident = identifier((publish or item)[1])
        except ValueError as exc:
            return controller_error(400, str(exc), path, accept)
        rows = execute(BY_ID, id=ident)
        if not rows:
            return controller_error(404, f"announcement {ident} not found", path, accept)
        row = rows[0]
        if publish and not row["published"]:
            row = {**row, "published": True}
            execute(PUBLISH_SQL, **row)
        value = response_row(row)
    media = negotiated_media(accept, available)
    return json_response(status, value, media) if media else standard_error(406, path, accept)


def handler(event, context):
    http = event["requestContext"]["http"]
    method = http["method"].upper()
    path = event.get("rawPath") or http["path"]
    headers = {name.lower(): value for name, value in (event.get("headers") or {}).items()}
    response = dispatch(event, method, path, headers)
    if method == "HEAD":
        response["body"] = ""
    return response
