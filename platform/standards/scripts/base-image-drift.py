#!/usr/bin/env python3
import argparse
import json
import os
import re
from datetime import date, datetime, timezone
from functools import cache
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit
from urllib.request import Request, parse_http_list, parse_keqv_list, urlopen

import yaml

INDEX_TYPES = (
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
)
ACCEPT = ", ".join((*INDEX_TYPES, "application/vnd.oci.image.manifest.v1+json",
                    "application/vnd.docker.distribution.manifest.v2+json"))
DIGEST = re.compile(r"sha256:[a-f0-9]{64}")


def fetch(url, *, headers=None, method="GET"):
    return urlopen(Request(url, headers=headers or {}, method=method), timeout=20)


def bearer_token(challenge):
    scheme, _, params = challenge.partition(" ")
    if scheme.lower() != "bearer":
        raise ValueError("registry did not offer Bearer authentication")
    options = parse_keqv_list(parse_http_list(params))
    realm = urlsplit(options.pop("realm"))
    if realm.scheme != "https":
        raise ValueError("registry Bearer realm is not HTTPS")
    query = urlencode([*parse_qsl(realm.query), *options.items()])
    with fetch(urlunsplit(realm._replace(query=query))) as response:
        body = json.load(response)
    return body.get("token") or body["access_token"]


def resolve_digest(tagged_image, mirror):
    registry, path = tagged_image.split("/", 1)
    repository, tag = path.rsplit(":", 1)
    if registry == "docker.io":
        registry = mirror
    url = f"https://{registry}/v2/{repository}/manifests/{quote(tag, safe='')}"
    headers = {"Accept": ACCEPT}
    try:
        response = fetch(url, headers=headers, method="HEAD")
    except HTTPError as error:
        if error.code != 401:
            raise
        headers["Authorization"] = f"Bearer {bearer_token(error.headers.get('WWW-Authenticate', ''))}"
        response = fetch(url, headers=headers, method="HEAD")
    with response:
        digest = response.headers.get("Docker-Content-Digest", "")
        if response.headers.get_content_type() not in INDEX_TYPES or not DIGEST.fullmatch(digest):
            raise ValueError("registry did not return a multi-arch index digest")
        return digest


@cache
def cycle_is_eol(product_cycle):
    product, cycle = product_cycle.split("/", 1)
    product = quote(product, safe="")
    cycle = quote(cycle, safe="")
    with fetch(f"https://endoflife.date/api/v1/products/{product}/releases/{cycle}") as response:
        return json.load(response)["result"]["isEol"]


def check_image(entry, today, mirror, fixture):
    image = entry["image"]
    tag, _, pinned = image.partition("@")
    current = "—"
    problems = []
    if not DIGEST.fullmatch(pinned):
        problems.append("invalid pin")
    try:
        current = fixture["digests"][tag] if fixture is not None else resolve_digest(tag, mirror)
        if not DIGEST.fullmatch(current):
            raise ValueError("invalid index digest")
        if current != pinned:
            problems.append("digest drift")
    except (KeyError, OSError, TypeError, ValueError) as error:
        problems.append(f"registry check failed: {error}")
    support_ends = date.fromisoformat(str(entry["support_ends"]))
    if today > support_ends:
        problems.append(f"support ended {support_ends}")
    cycles = entry["eol_products"]
    if not isinstance(cycles, list) or not cycles:
        raise ValueError(f"{entry['name']}: expected a non-empty eol_products list")
    for cycle in cycles:
        try:
            is_eol = fixture["eol"][cycle] if fixture is not None else cycle_is_eol(cycle)
            if type(is_eol) is not bool:
                raise ValueError("expected a Boolean EOL status")
            if is_eol:
                problems.append(f"{cycle} is EOL")
        except (KeyError, OSError, TypeError, ValueError) as error:
            problems.append(f"{cycle} lifecycle check failed: {error}")
    return (entry["name"], tag, pinned, current, "; ".join(problems) or "OK"), bool(problems)


def markdown_row(values):
    return "| " + " | ".join(str(value).replace("|", r"\|").replace("\n", " ") for value in values) + " |"


def main():
    parser = argparse.ArgumentParser(description="Check approved base image digests and support windows.")
    parser.add_argument("--registry", type=Path, default=Path(__file__).resolve().parents[1] / "base-images.yaml")
    parser.add_argument("--registry-mirror", default="mirror.gcr.io", help="Docker Hub registry hostname")
    parser.add_argument("--today", type=date.fromisoformat, default=datetime.now(timezone.utc).date())
    parser.add_argument("--offline", type=Path, help="JSON fixture with digests by tag and EOL flags by product/cycle")
    args = parser.parse_args()
    try:
        entries = yaml.safe_load(args.registry.read_text())["base_images"]
        if not isinstance(entries, list) or not entries:
            raise ValueError("expected a non-empty base_images list")
        fixture = json.loads(args.offline.read_text()) if args.offline else None
        if args.offline and not isinstance(fixture, dict):
            raise ValueError("expected an offline fixture object")
        results = [check_image(entry, args.today, args.registry_mirror, fixture) for entry in entries]
    except (KeyError, OSError, TypeError, ValueError, yaml.YAMLError) as error:
        parser.exit(1, f"Base image drift: {error}\n")

    failures = sum(failed for _, failed in results)
    report = "\n".join([
        markdown_row(("Base image", "Tag", "Pinned index digest", "Current index digest", "Status")),
        "| --- | --- | --- | --- | --- |",
        *(markdown_row(row) for row, _ in results),
        "",
        f"Base image drift: {len(entries) - failures} passed, {failures} failed ({len(entries)} total)",
    ])
    print(report)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a") as output:
            print(report, file=output)
    return int(failures > 0)


if __name__ == "__main__":
    raise SystemExit(main())
