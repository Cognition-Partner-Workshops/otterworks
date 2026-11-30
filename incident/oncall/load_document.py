"""Run a bounded batch of document exports through a loopback port-forward."""

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
import json
import os
import time
from urllib.parse import urlencode, urlparse
from uuid import UUID, uuid4

TITLE_PREFIX = "Export queue fixture "
DOCUMENT_COUNT = 16
DOCUMENT_BYTES = 2 * 1024 * 1024
EXPORT_CONCURRENCY = 8
EXPORT_PASSES = 4
CLEANUP_PAGE_SIZE = 4


def token_parts(token):
    try:
        header, payload, signature = token.split(".")
        if not signature:
            raise ValueError("unsigned token")
        def decode(part):
            return json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
        header, claims = decode(header), decode(payload)
        algorithm = header["alg"]
        owner = str(UUID(claims.get("user_id") or claims["sub"]))
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise ValueError("Expected a signed access token with a UUID user ID") from error
    if algorithm not in ("HS256", "HS384"):
        raise ValueError("document-service requires HS256 or HS384; use an on-call fixture credential")
    return owner


def document_token(env):
    secret = env.get("ONCALL_DOCUMENT_JWT_SECRET")
    user_id = env.get("ONCALL_DOCUMENT_USER_ID")
    if secret or user_id:
        if not (secret and user_id):
            raise ValueError("Set both ONCALL_DOCUMENT_JWT_SECRET and ONCALL_DOCUMENT_USER_ID")
        try:
            import jwt
        except ImportError as error:
            raise ValueError("Install PyJWT to sign an on-call fixture token") from error
        owner = str(UUID(user_id))
        return jwt.encode({"user_id": owner, "sub": owner, "exp": int(time.time()) + 600},
                          secret, algorithm="HS256")
    token = env.get("ONCALL_ACCESS_TOKEN")
    if token:
        token_parts(token)
    return token


def run(url, token, cleanup, check_auth=False):
    parsed = urlparse(url)
    if (parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or not parsed.port
            or parsed.username is not None or parsed.password is not None
            or parsed.path or parsed.params or parsed.query or parsed.fragment):
        raise ValueError("expected a loopback port-forward")
    owner = token_parts(token)
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    def request(path, method="GET", body=None, decode=False, allow_missing=False):
        data = json.dumps(body).encode() if body is not None else None
        connection = HTTPConnection("127.0.0.1", parsed.port, timeout=8)
        try:
            connection.request(method, "/api/v1/documents" + path, body=data, headers=headers)
            with connection.getresponse() as response:
                if allow_missing and response.status == 404:
                    return
                if not 200 <= response.status < 300:
                    raise RuntimeError(f"Document service returned HTTP {response.status} for {method}")
                if decode:
                    return json.load(response)
                while response.read(65536):
                    pass
        finally:
            connection.close()

    if check_auth:
        request(f"/{uuid4()}", allow_missing=True)
        print("Document fixture authentication verified", flush=True)
        return

    if cleanup:
        found, page = [], 1
        while True:
            query = urlencode({"owner_id": owner, "page": page, "size": CLEANUP_PAGE_SIZE})
            items = request(f"/?{query}", decode=True)["items"]
            found.extend(item["id"] for item in items if item["title"].startswith(TITLE_PREFIX))
            if len(items) < CLEANUP_PAGE_SIZE:
                break
            page += 1
        for doc_id in found:
            request(f"/{doc_id}", method="DELETE")
        print(f"Removed {len(found)} fixture documents")
        return

    section = '<section>Research & planning: release notes, review and sign-off.</section>\n'
    content = section * (DOCUMENT_BYTES // len(section))
    documents = [
        request("", "POST", {"title": f"{TITLE_PREFIX}{i + 1}", "content": content},
                decode=True)["id"]
        for i in range(DOCUMENT_COUNT)
    ]

    def export(doc_id):
        request(f"/{doc_id}/export?format=html")

    with ThreadPoolExecutor(max_workers=EXPORT_CONCURRENCY) as pool:
        for i in range(EXPORT_PASSES):
            for _ in pool.map(export, documents):
                pass
            print(f"Export pass {i + 1}: {len(documents)} documents", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--cleanup", action="store_true")
    mode.add_argument("--check-auth", action="store_true")
    args = parser.parse_args()
    try:
        token = document_token(os.environ)
        if not token:
            raise ValueError("Set ONCALL_ACCESS_TOKEN or configure an on-call document fixture")
        run(args.url, token, args.cleanup, args.check_auth)
    except (ValueError, RuntimeError, OSError) as error:
        parser.exit(1, f"{error}\n")
