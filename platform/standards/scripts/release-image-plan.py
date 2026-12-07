#!/usr/bin/env python3
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[3]
RELEASE_WORKFLOW = ".github/workflows/docker-build.yml"
GUARDRAIL_PATHS = {
    RELEASE_WORKFLOW,
    ".github/workflows/release-image-guardrail.yml",
    "platform/standards/base-images.yaml",
    "platform/standards/dockerfile-exceptions.yaml",
    "platform/standards/policy/conftest/dockerfile.rego",
    "platform/standards/scripts/install-release-image-tools.sh",
    "platform/standards/scripts/release-image-gate.sh",
    "platform/standards/scripts/release-image-plan.py",
    "platform/standards/scripts/release-image-scan.sh",
}


def plan(services, changed, present=None):
    audit = not GUARDRAIL_PATHS.isdisjoint(changed)
    jobs = []
    for service in services:
        context = service["context"]
        modified = any(path == context or path.startswith(context + "/") for path in changed)
        if modified or audit:
            jobs.append({**service, "mode": "full" if modified else "policy"})
    canonical = {f"{service['context']}/Dockerfile" for service in services}
    for path in sorted((changed if present is None else changed & present) - canonical):
        name = Path(path).name
        if name == "Dockerfile" or name.endswith(".Dockerfile"):
            jobs.append({"name": path, "dockerfile": path, "mode": "static"})
    return jobs


def rescan_plan(services, catalog):
    jobs = [{**service, "mode": "rescan"} for service in services]
    seen = set()
    for entry in catalog["base_images"]:
        image = entry["image"]
        if not re.fullmatch(r"[^@\s]+@sha256:[0-9a-f]{64}", image):
            raise ValueError(f"Catalog image is not digest-pinned: {image}")
        if image not in seen:
            jobs.append({"name": entry["name"], "image": image, "mode": "base"})
            seen.add(image)
    return jobs


def changed_paths(base, head, root=ROOT):
    if base == "0" * 40:
        base = subprocess.check_output(
            ["git", "hash-object", "-t", "tree", "-w", "--stdin"], input=b"", cwd=root
        ).decode().strip()
    paths = subprocess.check_output(
        ["git", "diff", "--name-only", "--no-renames", "-z", base, head, "--"], cwd=root
    )
    return {os.fsdecode(path) for path in paths.split(b"\0") if path}


def main():
    release = yaml.safe_load((ROOT / RELEASE_WORKFLOW).read_text())
    services = release["jobs"]["build-and-push"]["strategy"]["matrix"]["service"]
    if sys.argv[1:] == ["--rescan"]:
        catalog = yaml.safe_load((ROOT / "platform/standards/base-images.yaml").read_text())
        jobs = rescan_plan(services, catalog)
    elif len(sys.argv) == 3:
        base, head = sys.argv[1:]
        present = subprocess.check_output(["git", "ls-tree", "-r", "--name-only", "-z", head],
                                          cwd=ROOT)
        jobs = plan(services, changed_paths(base, head), set(os.fsdecode(present).split("\0")))
    else:
        sys.exit(f"Usage: {sys.argv[0]} <base-revision> <head-revision> | --rescan")
    print(json.dumps({"include": jobs}, separators=(",", ":")))


if __name__ == "__main__":
    main()
