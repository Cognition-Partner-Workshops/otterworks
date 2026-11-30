#!/usr/bin/env python3
import json
import os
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
    "platform/standards/policy/conftest/dockerfile.rego",
    "platform/standards/scripts/install-release-image-tools.sh",
    "platform/standards/scripts/release-image-gate.sh",
    "platform/standards/scripts/release-image-plan.py",
}


def plan(services, changed):
    audit = not GUARDRAIL_PATHS.isdisjoint(changed)
    jobs = []
    for service in services:
        context = service["context"]
        modified = any(path == context or path.startswith(context + "/") for path in changed)
        if modified or audit:
            jobs.append({**service, "mode": "full" if modified else "policy"})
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
    if len(sys.argv) != 3:
        sys.exit(f"Usage: {sys.argv[0]} <base-revision> <head-revision>")
    release = yaml.safe_load((ROOT / RELEASE_WORKFLOW).read_text())
    services = release["jobs"]["build-and-push"]["strategy"]["matrix"]["service"]
    jobs = plan(services, changed_paths(*sys.argv[1:]))
    print(json.dumps({"include": jobs}, separators=(",", ":")))


if __name__ == "__main__":
    main()
