import argparse
import json
import os
import re
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path


IDENT = re.compile(r"[a-z_][a-z0-9_]*")
REDACT_PATTERNS = (
    (re.compile(r"arn:aws[a-z-]*:[^\s'\",]+"), "<redacted-arn>"),
    (re.compile(r"[a-z0-9-]+\.cluster-[a-z0-9-]+\.[a-z0-9-]+\.rds\.amazonaws\.com"), "<redacted-endpoint>"),
    (re.compile(r"(?i)(password|secret|token)\s*[:=]\s*\S+"), r"\1=<redacted>"),
)


def sanitize_error(text):
    cleaned = text or ""
    for pattern, replacement in REDACT_PATTERNS:
        cleaned = pattern.sub(replacement, cleaned)
    return cleaned.strip()


def split_statements(sql_text):
    return [stmt.strip() for stmt in sql_text.split(";") if stmt.strip()]


def aws_env(environ=None):
    src = os.environ if environ is None else environ
    env = dict(src)
    env["AWS_ACCESS_KEY_ID"] = src["CSEC_APP_ACCESS_KEY_ID"]
    env["AWS_SECRET_ACCESS_KEY"] = src["CSEC_APP_SECRET_ACCESS_KEY"]
    env["AWS_SESSION_TOKEN"] = src["CSEC_APP_SESSION_TOKEN"]
    env.setdefault("AWS_DEFAULT_REGION", "us-east-1")
    env["AWS_PAGER"] = ""
    return env


class DataApiClient:
    def __init__(self, cluster_arn, database, env):
        self.cluster_arn = cluster_arn
        self.database = database
        self.env = env

    def _call(self, operation, payload):
        with os.fdopen(os.memfd_create("rds-data-req"), "wb") as req:
            req.write(json.dumps(payload).encode())
            req.flush()
            fd = req.fileno()
            result = subprocess.run(
                ["aws", "rds-data", operation, "--cli-input-json", f"file:///proc/self/fd/{fd}", "--output", "json"],
                pass_fds=(fd,), env=self.env, text=True, capture_output=True, timeout=30,
            )
        if result.returncode != 0:
            code = re.search(r"An error occurred \(([\w.]+)\)", result.stderr)
            tail = result.stderr.strip().splitlines()[-1] if result.stderr.strip() else ""
            raise RuntimeError(f"{code[1] if code else result.returncode}: {sanitize_error(tail)}")
        return json.loads(result.stdout) if result.stdout else {}

    def execute(self, secret_arn, sql, transaction_id=None):
        payload = {
            "resourceArn": self.cluster_arn,
            "secretArn": secret_arn,
            "database": self.database,
            "sql": sql,
        }
        if transaction_id:
            payload["transactionId"] = transaction_id
        return self._call("execute-statement", payload)

    @contextmanager
    def transaction(self, secret_arn, commit=True):
        tx_id = self._call("begin-transaction", {
            "resourceArn": self.cluster_arn,
            "secretArn": secret_arn,
            "database": self.database,
        })["transactionId"]
        committed = False
        try:
            yield tx_id
            if commit:
                self._call("commit-transaction", {
                    "resourceArn": self.cluster_arn,
                    "secretArn": secret_arn,
                    "transactionId": tx_id,
                })
                committed = True
        finally:
            if not committed:
                self._call("rollback-transaction", {
                    "resourceArn": self.cluster_arn,
                    "secretArn": secret_arn,
                    "transactionId": tx_id,
                })


def verify_ordinary_role(client, secret_arn, role, table="isolation.documents"):
    if not IDENT.fullmatch(role) or table.count(".") != 1 or not all(IDENT.fullmatch(p) for p in table.split(".")):
        raise ValueError("expected an ordinary role and schema-qualified table")
    sql = f"""
SELECT CASE
    WHEN session_user <> '{role}' OR current_user <> '{role}' THEN 'wrong login'
    WHEN pg_has_role(c.relowner, 'MEMBER') THEN 'owns table or can assume its owner'
    WHEN r.rolsuper OR r.rolbypassrls THEN 'bypasses RLS'
    ELSE 'ok' END,
    c.relrowsecurity
FROM pg_class c JOIN pg_roles r ON r.rolname = current_user
WHERE c.oid = '{table}'::regclass
"""
    record = client.execute(secret_arn, sql)["records"][0]
    status = record[0]["stringValue"]
    rls_enabled = record[1]["booleanValue"]
    if status != "ok":
        raise ValueError(f"refusing {role}: {status}")
    return rls_enabled


def apply_migration(client, migrator_secret, sql_path):
    statements = split_statements(Path(sql_path).read_text())
    if not statements:
        raise ValueError("migration file contains no SQL statements")
    with client.transaction(migrator_secret, commit=True) as tx_id:
        for stmt in statements:
            client.execute(migrator_secret, stmt, transaction_id=tx_id)
    return len(statements)


def run_checks(client, role_secrets):
    results = []
    for role, secret_arn in role_secrets.items():
        other = "tenant_b" if role == "tenant_a" else "tenant_a"
        rls_enabled = verify_ordinary_role(client, secret_arn, role)

        counts = client.execute(secret_arn, f"""
SELECT count(*) FILTER (WHERE tenant = '{role}'),
       count(*) FILTER (WHERE tenant = '{other}'),
       count(*)
FROM isolation.documents
""")["records"][0]
        own, cross, total = (field["longValue"] for field in counts)

        results.extend([
            {"role": role, "check": "rls_enabled", "access": "state", "expected": True, "actual": rls_enabled, "passed": rls_enabled is True},
            {"role": role, "check": f"read own ({role})", "access": "allow", "expected": 10, "actual": own, "passed": own == 10},
            {"role": role, "check": f"read other ({other})", "access": "deny", "expected": 0, "actual": cross, "passed": cross == 0},
            {"role": role, "check": "read total", "access": "allow", "expected": 10, "actual": total, "passed": total == 10},
        ])

        write_probes = (
            ("insert own", f"INSERT INTO isolation.documents (tenant, document_id) VALUES ('{role}', 999)"),
            ("insert other", f"INSERT INTO isolation.documents (tenant, document_id) VALUES ('{other}', 999)"),
            ("update own", f"UPDATE isolation.documents SET document_id = 999 WHERE tenant = '{role}' AND document_id = 1"),
            ("delete own", f"DELETE FROM isolation.documents WHERE tenant = '{role}' AND document_id = 1"),
        )
        for label, sql in write_probes:
            with client.transaction(secret_arn, commit=False) as tx_id:
                try:
                    client.execute(secret_arn, sql, transaction_id=tx_id)
                    denied = False
                    detail = "UNEXPECTED_ALLOW"
                except RuntimeError as error:
                    denied = "42501" in str(error) or "permission denied" in str(error).lower()
                    detail = "denied (SQLState 42501)" if denied else f"error ({error})"
            results.append({
                "role": role,
                "check": label,
                "access": "deny",
                "expected": "denied (SQLState 42501)",
                "actual": detail,
                "passed": denied,
            })
    return results


def format_report(phase, results):
    lines = [f"=== Live Aurora RLS checks ({phase}) ==="]
    for row in results:
        status = "PASS" if row["passed"] else "FAIL"
        lines.append(
            f"[{status}] {row['role']:<8} | {row['check']:<22} | {row['access']:<5} | "
            f"expected={row['expected']} actual={row['actual']}"
        )
    allowed = [r for r in results if r["access"] == "allow"]
    denied = [r for r in results if r["access"] == "deny"]
    lines.append(
        f"Summary ({phase}): "
        f"allow={sum(r['passed'] for r in allowed)}/{len(allowed)} passed, "
        f"deny={sum(r['passed'] for r in denied)}/{len(denied)} passed, "
        f"total={sum(r['passed'] for r in results)}/{len(results)} passed"
    )
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Apply and verify Aurora RLS migration via RDS Data API")
    parser.add_argument("--apply", metavar="SQL_FILE", help="Apply migration SQL once using CSEC_APP_MIGRATOR")
    parser.add_argument("--check", action="store_true", help="Run read and write-denial checks as tenant_a and tenant_b")
    parser.add_argument("--phase", default="after", help="Label for check output (e.g. before, after)")
    args = parser.parse_args()

    if not args.apply and not args.check:
        parser.error("specify --apply and/or --check")

    try:
        env = aws_env()
        client = DataApiClient(os.environ["CSEC_APP_CLUSTER"], os.environ["CSEC_APP_DB"], env)
        if args.apply:
            count = apply_migration(client, os.environ["CSEC_APP_MIGRATOR"], args.apply)
            print(f"Applied {Path(args.apply).name} ({count} statements) as fixture_migrator in a single transaction.")
        if args.check:
            role_secrets = {
                "tenant_a": os.environ["CSEC_APP_TENANT_A"],
                "tenant_b": os.environ["CSEC_APP_TENANT_B"],
            }
            results = run_checks(client, role_secrets)
            print(format_report(args.phase, results))
            return 0 if all(r["passed"] for r in results) else 1
        return 0
    except (KeyError, ValueError, RuntimeError, OSError, subprocess.TimeoutExpired) as error:
        print(f"RLS Data API run failed: {sanitize_error(str(error))}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
