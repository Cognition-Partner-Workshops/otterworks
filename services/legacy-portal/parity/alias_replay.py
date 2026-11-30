import base64
import json
import re
import time
import uuid
from urllib.parse import parse_qsl, urlsplit

ROUTES = {"announcements": "/api/announcements", "preferences": "/api/preferences", "feedback": "/api/feedback"}
ALIAS = re.compile(r"arn:aws:lambda:([^:]+):([0-9]{12}):function:(lp-[0-9]{8}-[a-z0-9]{2})-([a-z]+):live")


def build_event(case):
    url = urlsplit(case["path"])
    method = case["method"].upper()
    context, route, proxy = "announcements", "$default", None
    for name, prefix in ROUTES.items():
        if url.path == prefix:
            context, route = name, f"ANY {prefix}"
            break
        if url.path.startswith(prefix + "/") and len(url.path) > len(prefix) + 1:
            context, route, proxy = name, f"ANY {prefix}/{{proxy+}}", url.path[len(prefix) + 1:]
            break
    headers = {"accept": case.get("accept", "application/json")}
    event = {
        "version": "2.0", "routeKey": route, "rawPath": url.path, "rawQueryString": url.query,
        "headers": headers, "isBase64Encoded": False,
        "requestContext": {"http": {"method": method, "path": url.path, "protocol": "HTTP/1.1"},
                           "requestId": str(uuid.uuid4()), "routeKey": route},
    }
    if proxy:
        event["pathParameters"] = {"proxy": proxy}
    if url.query:
        query = {}
        for key, value in parse_qsl(url.query, keep_blank_values=True):
            query[key] = f"{query[key]},{value}" if key in query else value
        event["queryStringParameters"] = query
    if case.get("body") is not None:
        headers["content-type"] = case.get("contentType", "application/json")
        raw = case["body"].encode(case.get("bodyEncoding", "utf-8"))
        try:
            event["body"] = raw.decode("utf-8")
        except UnicodeDecodeError:
            event["body"], event["isBase64Encoded"] = base64.b64encode(raw).decode(), True
    return context, event


def make_invoker(aliases, region, timeout):
    from botocore.config import Config
    from botocore.exceptions import BotoCoreError, ClientError
    from botocore.session import get_session

    if not aliases or not set(aliases) <= set(ROUTES):
        raise ValueError("expected one or more context live aliases from Terraform")
    matches = {name: ALIAS.fullmatch(arn) for name, arn in aliases.items()}
    if (any(match is None or match[1] != region or match[4] != name for name, match in matches.items())
            or len({(match[2], match[3]) for match in matches.values()}) != 1):
        raise ValueError("live aliases must belong to one run, account and region")
    client = get_session().create_client(
        "lambda", region_name=region, config=Config(read_timeout=timeout, retries={"total_max_attempts": 1}))

    def invoke(case, sent_utc):
        context, event = build_event(case)
        # A run that ports one context answers that context's cases (including unknown paths) itself.
        if case.get("context") in aliases:
            context = case["context"]
        elif context not in aliases:
            context = next(iter(sorted(aliases)))
        started = time.monotonic()
        try:
            response = client.invoke(FunctionName=aliases[context], InvocationType="RequestResponse",
                                     Payload=json.dumps(event).encode())
            with response["Payload"] as stream:
                if response["StatusCode"] != 200 or response.get("FunctionError"):
                    raise RuntimeError(f"{context} alias invocation failed: {response.get('FunctionError', 'status')}")
                proxy = json.load(stream)
            status = proxy["statusCode"]
            headers = {key.lower(): value for key, value in proxy.get("headers", {}).items()}
            body = proxy.get("body") or ""
            if proxy.get("isBase64Encoded"):
                body = base64.b64decode(body, validate=True).decode("utf-8", errors="replace")
        except (BotoCoreError, ClientError, KeyError, TypeError, ValueError) as exc:
            raise RuntimeError(f"{context} alias invocation: {exc}") from exc
        return {"status": status, "mediaType": headers.get("content-type", "").split(";")[0].strip().lower(),
                "body": body, "sentUtc": sent_utc, "elapsedMs": round((time.monotonic() - started) * 1000),
                "identity": {"alias": aliases[context], "executedVersion": response.get("ExecutedVersion")}}

    return invoke
