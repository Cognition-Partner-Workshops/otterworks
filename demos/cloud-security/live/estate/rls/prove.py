import json
import os
from pathlib import Path
import re
import subprocess
import sys


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[4] / "security" / "tools"))

import rls_assertions


REGION = "us-east-1"
ACCOUNT = "599083837640"
RUN_TOKEN = "CSEC_20261129L"
CLUSTER = "csec-20261129l-postgres"
TABLE = "isolation.documents"
ROLES = ("tenant_a", "tenant_b")
WRITE_CHECKS = {
    "insert": f"INSERT INTO {TABLE} (tenant, document_id) SELECT current_user, 0 WHERE false",
    "update": f"UPDATE {TABLE} SET document_id = 0 WHERE false",
    "delete": f"DELETE FROM {TABLE} WHERE false",
}


class AwsError(Exception):
    def __init__(self, service, operation, stderr):
        code = re.search(r"An error occurred \(([\w.]+)\)", stderr)
        self.permission_denied = (
            code is not None and code[1] == "DatabaseErrorException"
            and "permission denied for table documents" in stderr
        )
        super().__init__(f"{service} {operation}: {code[1] if code else 'AWS CLI failed'}")


def aws(service, operation, *args):
    result = subprocess.run(
        ["aws", service, operation, "--region", REGION, "--output", "json", *args],
        env={**os.environ, "AWS_MAX_ATTEMPTS": "1", "AWS_PAGER": ""},
        capture_output=True, text=True, timeout=30,
    )
    if result.returncode:
        raise AwsError(service, operation, result.stderr)
    return json.loads(result.stdout) if result.stdout else {}


def verify_tag(tags):
    if not any(tag == {"Key": "run_token", "Value": RUN_TOKEN} for tag in tags):
        raise ValueError("unexpected run token")


def connect():
    caller = aws("sts", "get-caller-identity")["Arn"]
    if not caller.startswith(f"arn:aws:sts::{ACCOUNT}:assumed-role/devin-aws-engineer/"):
        raise ValueError("refusing to run without the approved AWS engineer role")
    cluster, = aws("rds", "describe-db-clusters", "--db-cluster-identifier", CLUSTER)["DBClusters"]
    verify_tag(cluster["TagList"])
    if not cluster["HttpEndpointEnabled"]:
        raise ValueError("Data API is not enabled")
    secrets = {}
    for role in ROLES:
        name = f"csec-20261129l/{role}"
        secret = aws("secretsmanager", "describe-secret", "--secret-id", name)
        verify_tag(secret["Tags"])
        if secret["Name"] != name:
            raise ValueError("unexpected database login secret")
        secrets[role] = secret["ARN"]
    return cluster["DBClusterArn"], cluster["DatabaseName"], secrets


def check_writes(execute, secret):
    for name, sql in WRITE_CHECKS.items():
        try:
            execute(secret, f"EXPLAIN {sql}")
        except AwsError as error:
            if not error.permission_denied:
                raise
            yield name, True
        else:
            yield name, False


def run():
    cluster, database, secrets = connect()

    def execute(secret, sql):
        return aws(
            "rds-data", "execute-statement", "--resource-arn", cluster,
            "--database", database, "--secret-arn", secret, "--sql", sql,
        )

    def scalar(secret, sql):
        record, = execute(secret, sql)["records"]
        field, = record
        return next(iter(field.values()))

    spec = rls_assertions.load(HERE.parents[2] / "rls" / "assertions.yaml")
    rows = rls_assertions.run(spec, secrets, scalar)
    for role, secret in secrets.items():
        print(f"{role}: ordinary role check pass")
        enabled = scalar(secret, f"SELECT row_security_active('{TABLE}'::regclass)")
        print(f"{role}: RLS active={str(enabled).lower()}")
    for row in rows:
        label = "own" if row["access"] == "allow" else "other"
        result = "pass" if row["passed"] else "fail"
        print(f"{row['role']}: read_{label} count={row['actual']} expected={row['expected']} {result}")
    failed = 0
    for access in ("allow", "deny"):
        checks = [row["passed"] for row in rows if row["access"] == access]
        print(f"read_{access}: passed={sum(checks)} failed={checks.count(False)}")
        failed += checks.count(False)
    writes = []
    for role, secret in secrets.items():
        for name, denied in check_writes(execute, secret):
            writes.append(denied)
            print(f"{role}: {name}_denied {'pass' if denied else 'fail'}")
    print(f"write_deny: passed={sum(writes)} failed={writes.count(False)}")
    return int(bool(failed or writes.count(False)))


def main():
    print("live AWS readback")
    try:
        return run()
    except (AwsError, ValueError, OSError, KeyError, subprocess.TimeoutExpired) as error:
        if isinstance(error, (ValueError, AwsError)) and not isinstance(error, json.JSONDecodeError):
            print(f"RLS proof not-run: {error}")
        else:
            print(f"RLS proof not-run: {type(error).__name__}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
