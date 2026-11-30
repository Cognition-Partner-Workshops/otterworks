import base64
import json
import logging
import os
import re
from datetime import datetime, timezone
from functools import lru_cache
from http import HTTPStatus
from urllib.parse import unquote

from botocore.exceptions import ClientError
from botocore.session import get_session

SELECT = ("SELECT user_id, theme, locale, email_notifications FROM user_preferences.user_preference"
          " WHERE user_id = :u")
UPSERT = ("INSERT INTO user_preferences.user_preference (user_id, theme, locale, email_notifications)"
          " VALUES (:u, :t, :l, :e)"
          " ON CONFLICT (user_id) DO UPDATE SET"
          " theme=EXCLUDED.theme, locale=EXCLUDED.locale,"
          " email_notifications=EXCLUDED.email_notifications")
PATH = re.compile(r"/api/preferences/([^/]+)/?")
FIELDS = ("userId", "theme", "locale", "emailNotifications")
TYPES = ("stringValue", "stringValue", "stringValue", "booleanValue")
METHODS = "GET,HEAD,PUT,OPTIONS"
REQUEST_MEDIA = "application/json, application/*+json"
LOG = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def data_api():
    return get_session().create_client("rds-data", region_name=os.environ["AWS_REGION"])


def execute(sql, values):
    return data_api().execute_statement(
        resourceArn=os.environ["CLUSTER_ARN"],
        secretArn=os.environ["SECRET_ARN"],
        database=os.environ["DB_NAME"],
        sql=sql,
        parameters=[{"name": name, "value": {kind: value}}
                    for (name, value), kind in zip(values.items(), TYPES)],
    )


def response(status, body=None, media=None, **headers):
    if media and body is not None:
        headers["content-type"] = media
    return {"statusCode": status, "headers": headers,
            "body": "" if body is None else json.dumps(body, ensure_ascii=False, separators=(",", ":"))}


def error(status, path, media, **headers):
    now = datetime.now(timezone.utc)
    reason = HTTPStatus(status).phrase
    if media == "text/html":
        headers.update({"content-type": "text/html;charset=UTF-8", "content-language": "en-US"})
        return {"statusCode": status, "headers": headers, "body": (
            "<html><body><h1>Whitelabel Error Page</h1><p>This application has no explicit mapping for /error, "
            "so you are seeing this as a fallback.</p>"
            f"<div id='created'>{now:%a %b %d %H:%M:%S UTC %Y}</div>"
            f"<div>There was an unexpected error (type={reason}, status={status}).</div></body></html>"
        )}
    return response(status, {"timestamp": now.isoformat(timespec="milliseconds"),
                             "status": status, "error": reason, "path": path} if media else None, media, **headers)


def json_media(accept):
    choices = []
    for item in accept.split(","):
        media, *params = map(str.strip, item.lower().split(";"))
        quality = next((p[2:] for p in params if p.startswith("q=")), "1")
        try:
            quality = float(quality)
        except ValueError:
            continue
        if media == "application/json" or (media.startswith("application/") and media.endswith("+json")
                                           and "*" not in media):
            choices.append((quality, 1, media))
        elif media in ("*/*", "application/*", "application/*+json"):
            choices.append((quality, 0, "application/json"))
    return max(choices, key=lambda choice: choice[:2])[2] if choices else None


def preference_text(value):
    if isinstance(value, bool):
        value = str(value).lower()
    elif isinstance(value, (int, float)):
        value = str(value)
    if not isinstance(value, str) or not any(ord(char) > 32 for char in value):
        raise ValueError("blank preference")
    if len(value.encode("utf-16-le")) > 40:
        raise ValueError("preference exceeds 20 UTF-16 code units")
    return value


def preference_bool(value):
    if value is None:
        return False
    if isinstance(value, int):
        return bool(value)
    if isinstance(value, str):
        value = value.strip()
        if value in ("true", "True", "TRUE"):
            return True
        if value in ("false", "False", "FALSE", "", "null"):
            return False
    raise ValueError("invalid boolean")


def invalid_constant(token):
    raise ValueError(token)


def read_update(event):
    body = event.get("body") or ""
    if event.get("isBase64Encoded"):
        raw = base64.b64decode(body, validate=True)
        body = raw.decode(json.detect_encoding(raw))
    request, _ = json.JSONDecoder(parse_constant=invalid_constant).raw_decode(body.lstrip(" \t\n\r"))
    if not isinstance(request, dict):
        raise ValueError("expected object")
    return (preference_text(request.get("theme")), preference_text(request.get("locale")),
            preference_bool(request.get("emailNotifications")))


def handler(event, context):
    http = event["requestContext"]["http"]
    method, path = http["method"], event.get("rawPath", http["path"])
    headers = {key.lower(): value for key, value in (event.get("headers") or {}).items()}
    accept_header = headers.get("accept") or "*/*"
    accept = json_media(accept_header)
    error_media = ("text/html" if any(item.split(";", 1)[0].strip().lower() in ("text/html", "text/*")
                                     for item in accept_header.split(",")) else accept)
    match = PATH.fullmatch(path)
    if not match:
        return error(404, path, error_media, vary="Origin, Access-Control-Request-Method, Access-Control-Request-Headers")
    user = unquote(match[1].split(";", 1)[0])
    if not user:
        return error(404, path, error_media)
    if method == "OPTIONS":
        return response(200, allow=METHODS, **{"accept-patch": ""})
    if method not in ("GET", "HEAD", "PUT"):
        return error(405, path, error_media, allow="GET, PUT")
    try:
        if method == "PUT":
            content_type = headers.get("content-type", "").split(";", 1)[0].strip().lower()
            if ((content_type or event.get("body")) and content_type != "application/json"
                    and not (content_type.startswith("application/") and content_type.endswith("+json"))):
                return error(415, path, error_media, accept=REQUEST_MEDIA)
            try:
                theme, locale, email = read_update(event)
            except ValueError:
                return error(400, path, error_media)
            execute(UPSERT, {"u": user, "t": theme, "l": locale, "e": email})
            values = (user, theme, locale, email)
        else:
            rows = execute(SELECT, {"u": user}).get("records", [])
            values = ([field[kind] for field, kind in zip(rows[0], TYPES)] if rows
                      else (user, "light", "en-US", True))
    except ClientError as exc:
        LOG.error("Preferences Data API error: %s", exc.response["Error"]["Code"])
        return error(500, path, error_media)
    if not accept:
        return error(406, path, error_media)
    result = response(200, dict(zip(FIELDS, values)), accept)
    if method == "HEAD":
        result["body"] = ""
    return result
