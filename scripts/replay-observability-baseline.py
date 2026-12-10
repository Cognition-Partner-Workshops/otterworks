#!/usr/bin/env python3
import argparse
import json
import secrets
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

# Refresh proactively before the default 3600s access token expires.
TOKEN_REFRESH_SECONDS = 2700


def login(api, credentials):
    req = Request(
        api + "/api/v1/auth/login",
        json.dumps({"email": credentials["email"], "password": credentials["password"]}).encode(),
        {"Content-Type": "application/json"},
    )
    with urlopen(req, timeout=15) as response:
        return json.load(response)["accessToken"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seconds", type=int, default=300)
    args = parser.parse_args()
    if not 1 <= args.seconds <= 3600:
        parser.error("--seconds must be between 1 and 3600")
    api = "https://api-t-clickhouse.demo.otterworks.app"
    credentials = {
        "email": f"observability-{secrets.token_hex(8)}@example.test",
        "password": secrets.token_urlsafe(24),
        "displayName": "Observability fixture",
    }
    register = Request(
        api + "/api/v1/auth/register", json.dumps(credentials).encode(),
        {"Content-Type": "application/json"},
    )
    token_issued = time.monotonic()
    with urlopen(register, timeout=15) as response:
        token = json.load(response)["accessToken"]
    start = time.monotonic()
    count = 0
    while time.monotonic() - start < args.seconds:
        if time.monotonic() - token_issued >= TOKEN_REFRESH_SECONDS:
            token_issued = time.monotonic()
            token = login(api, credentials)
        request = Request(
            api + "/api/v1/documents/?size=20", headers={"Authorization": f"Bearer {token}"}
        )
        try:
            with urlopen(request, timeout=15) as response:
                response.read()
        except HTTPError as exc:
            if exc.code != 401:
                raise
            token_issued = time.monotonic()
            token = login(api, credentials)
            retry = Request(
                api + "/api/v1/documents/?size=20", headers={"Authorization": f"Bearer {token}"}
            )
            with urlopen(retry, timeout=15) as response:
                response.read()
        count += 1
        time.sleep(max(0, start + count / 2 - time.monotonic()))
    print(f"Hosted replay: {count} successful document-list requests in {args.seconds} seconds")


if __name__ == "__main__":
    main()
