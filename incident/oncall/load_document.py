"""Exercise the document export cache through a loopback port-forward."""

import argparse
import base64
from http.client import HTTPConnection
import json
import os
import time
from urllib.parse import urlencode, urlparse
from uuid import UUID

TITLE_PREFIX = "Export queue fixture "


def run(url, token, cleanup):
    parsed = urlparse(url)
    if (parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or not parsed.port
            or parsed.username is not None or parsed.password is not None
            or parsed.path or parsed.params or parsed.query or parsed.fragment):
        raise ValueError("expected a loopback port-forward")
    payload = token.split(".")[1]
    claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    owner = str(UUID(claims.get("user_id") or claims["sub"]))
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    def request(path, method="GET", body=None, decode=False):
        data = json.dumps(body).encode() if body is not None else None
        connection = HTTPConnection("127.0.0.1", parsed.port, timeout=8)
        try:
            connection.request(method, "/api/v1/documents" + path, body=data, headers=headers)
            with connection.getresponse() as response:
                if not 200 <= response.status < 300:
                    raise RuntimeError(f"Document service returned HTTP {response.status} for {method}")
                if decode:
                    return json.load(response)
                while response.read(65536):
                    pass
        finally:
            connection.close()

    if cleanup:
        found, page = [], 1
        while True:
            query = urlencode({"owner_id": owner, "page": page, "size": 100})
            items = request(f"/?{query}", decode=True)["items"]
            found.extend(item["id"] for item in items if item["title"].startswith(TITLE_PREFIX))
            if len(items) < 100:
                break
            page += 1
        for doc_id in found:
            request(f"/{doc_id}", method="DELETE")
        print(f"Removed {len(found)} fixture documents")
        return

    content = ('<section aria-label="Research & planning">&</section>\n' * 8000)
    for i in range(180):
        doc = request("", "POST", {"title": f"{TITLE_PREFIX}{i + 1}", "content": content},
                      decode=True)
        request(f"/{doc['id']}/export?format=html")
        if (i + 1) % 20 == 0:
            print(f"Exported {i + 1} distinct documents", flush=True)
        time.sleep(0.35)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("--cleanup", action="store_true")
    args = parser.parse_args()
    run(args.url, os.environ["ONCALL_ACCESS_TOKEN"], args.cleanup)
