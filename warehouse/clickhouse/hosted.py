"""Run the warehouse fixture through SSM and the tenant-local ClickHouse client."""

import argparse
import base64
import json
import os
import shlex
import subprocess
import time
from pathlib import Path

from seed import COUNTS

ROOT = Path(__file__).resolve().parent
INSTANCE_FILTERS = (
    "Name=tag:Name,Values=otterworks-dev-k3s",
    "Name=tag:Project,Values=otterworks",
    "Name=tag:Layer,Values=k3s",
    "Name=instance-state-name,Values=running",
)
POD = """
set -euo pipefail
K=(k3s kubectl -n otterworks-clickhouse)
P=$("${K[@]}" get pod -l app=clickstack --field-selector=status.phase=Running -o name)
[[ "$P" =~ ^pod/clickstack-[a-z0-9-]+$ ]]
CH=("${K[@]}" exec -i "$P" -- clickhouse-client)
"""


def b64(value):
    return base64.b64encode(value.encode()).decode()


class Hosted:
    def __init__(self):
        self.region = os.environ.get("AWS_REGION", "us-east-1")
        ids = self.aws(
            "ec2",
            "describe-instances",
            "--filters",
            *INSTANCE_FILTERS,
            "--query",
            "Reservations[].Instances[].InstanceId",
            "--output",
            "text",
        ).split()
        if len(ids) != 1 or not ids[0].startswith("i-"):
            raise RuntimeError("Expected exactly one running OtterWorks k3s instance")
        self.instance = ids[0]

    def aws(self, *args):
        return subprocess.check_output(
            ["aws", "--region", self.region, *args],
            text=True,
            timeout=30,
            stderr=subprocess.PIPE,
        )

    def run(self, script, timeout=300):
        cid = self.aws(
            "ssm",
            "send-command",
            "--instance-ids",
            self.instance,
            "--document-name",
            "AWS-RunShellScript",
            "--comment",
            "dw_copy warehouse fixture",
            "--parameters",
            json.dumps(
                {
                    "commands": ["#!/usr/bin/env bash\n" + POD + "\n" + script],
                    "executionTimeout": [str(timeout)],
                }
            ),
            "--query",
            "Command.CommandId",
            "--output",
            "text",
        ).strip()
        deadline = time.monotonic() + timeout + 30
        while time.monotonic() < deadline:
            try:
                result = json.loads(
                    self.aws(
                        "ssm",
                        "get-command-invocation",
                        "--command-id",
                        cid,
                        "--instance-id",
                        self.instance,
                        "--output",
                        "json",
                    )
                )
            except subprocess.CalledProcessError as error:
                if "InvocationDoesNotExist" not in (error.stderr or ""):
                    raise RuntimeError(f"SSM {cid}: {error.stderr.strip()}") from error
                time.sleep(2)
                continue
            status = result["Status"]
            if status == "Success":
                return result["StandardOutputContent"]
            if status not in {"Pending", "InProgress", "Delayed"}:
                raise RuntimeError(
                    f"SSM {cid}: {status}: {result['StandardErrorContent']}"
                )
            time.sleep(2)
        raise RuntimeError(f"SSM {cid} did not finish before the deadline")

    def sql(self, sql, *, query_id=None, kinds=None):
        flags = "--readonly=1 --max_execution_time=120 --max_memory_usage=2147483648"
        flags += " --database=dw_copy --max_threads=2 --format=JSONCompactEachRow"
        if query_id:
            flags += " --query_id=" + shlex.quote(query_id)
        pipeline = f'printf %s {b64(sql)} | base64 -d | "${{CH[@]}}" {flags}'
        if kinds:
            code = b64((ROOT / "parity.py").read_text())
            pipeline += f' | python3 -c "$(printf %s {code} | base64 -d)" {kinds}'
        return self.run(pipeline, timeout=150)

    def load(self):
        schema = b64((ROOT / "schema.sql").read_text())
        seed = b64((ROOT / "seed.py").read_text())
        commands = [
            f'printf %s {schema} | base64 -d | "${{CH[@]}}" --multiquery',
            """[[ $("${CH[@]}" --query "SELECT count() FROM system.parts
                 WHERE active AND database = 'dw_copy'") == 0 ]] || {
              echo 'dw_copy already contains data; refusing to append' >&2
              exit 1
            }""",
        ]
        for table, expected in COUNTS.items():
            commands += [
                (
                    f'python3 -c "$(printf %s {seed} | base64 -d)" {table} | '
                    f'"${{CH[@]}}" --max_threads=2 --query "INSERT INTO dw_copy.{table} FORMAT TabSeparated"'
                ),
                f'rows=$("${{CH[@]}}" --query "SELECT count() FROM dw_copy.{table}")',
                f'[[ "$rows" == {expected} ]]',
                f'printf "%s\t%s\n" {table} "$rows"',
            ]
        print(self.run("\n".join(commands), timeout=300), end="")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["load"])
    parser.parse_args()
    Hosted().load()
