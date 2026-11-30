import sys
import unittest
from contextlib import contextmanager
from pathlib import Path

RLS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(RLS_DIR))

import data_api_rls as rls


class FakeDataApiClient:
    def __init__(self, role_status="ok", rls_enabled=True, counts=None, allow_writes=False):
        self.role_status = role_status
        self.rls_enabled = rls_enabled
        self.counts = counts or {"tenant_a": (10, 0, 10), "tenant_b": (10, 0, 10)}
        self.allow_writes = allow_writes
        self.transactions = []
        self.executed = []

    @contextmanager
    def transaction(self, secret_arn, commit=True):
        tx = {"secret": secret_arn, "commit": commit, "rolled_back": False, "committed": False}
        self.transactions.append(tx)
        try:
            yield f"tx-{len(self.transactions)}"
            if commit:
                tx["committed"] = True
        finally:
            if not tx["committed"]:
                tx["rolled_back"] = True

    def execute(self, secret_arn, sql, transaction_id=None):
        self.executed.append((secret_arn, sql.strip(), transaction_id))
        if "pg_has_role(c.relowner" in sql:
            return {"records": [[{"stringValue": self.role_status}, {"booleanValue": self.rls_enabled}]]}
        if "count(*) FILTER" in sql:
            role = "tenant_a" if secret_arn == "secret-a" else "tenant_b"
            own, other, total = self.counts[role]
            return {"records": [[{"longValue": own}, {"longValue": other}, {"longValue": total}]]}
        if any(sql.lstrip().upper().startswith(verb) for verb in ("INSERT", "UPDATE", "DELETE")):
            if not self.allow_writes:
                raise RuntimeError("DatabaseErrorException: ERROR: permission denied for table documents; SQLState: 42501")
            return {"numberOfRecordsUpdated": 1}
        return {}


class MigrationFileTests(unittest.TestCase):
    def test_up_and_down_migrations_are_minimal_and_reversible(self):
        up_sql = (RLS_DIR / "migrations" / "001_enable_rls.up.sql").read_text()
        down_sql = (RLS_DIR / "migrations" / "001_enable_rls.down.sql").read_text()

        self.assertIn("ALTER TABLE isolation.documents ENABLE ROW LEVEL SECURITY", up_sql)
        self.assertIn("CREATE POLICY documents_tenant_isolation ON isolation.documents", up_sql)
        self.assertIn("USING (tenant = current_user)", up_sql)
        self.assertIn("WITH CHECK (tenant = current_user)", up_sql)
        self.assertNotIn("GRANT ", up_sql.upper())
        self.assertNotIn("FORCE ROW LEVEL SECURITY", up_sql.upper())

        self.assertIn("DROP POLICY IF EXISTS documents_tenant_isolation ON isolation.documents", down_sql)
        self.assertIn("ALTER TABLE isolation.documents DISABLE ROW LEVEL SECURITY", down_sql)
        self.assertEqual(len(rls.split_statements(up_sql)), 3)
        self.assertEqual(len(rls.split_statements(down_sql)), 2)

    def test_seed_keeps_select_only_baseline(self):
        seed_sql = (RLS_DIR / "seed.sql").read_text()
        self.assertIn("GRANT SELECT ON isolation.documents TO tenant_a, tenant_b;", seed_sql)
        self.assertNotIn("ENABLE ROW LEVEL SECURITY", seed_sql.upper())


class DataApiRunnerTests(unittest.TestCase):
    def test_refuses_table_owner_before_assertions(self):
        client = FakeDataApiClient(role_status="owns table or can assume its owner")
        with self.assertRaisesRegex(ValueError, "refusing tenant_a"):
            rls.run_checks(client, {"tenant_a": "secret-a", "tenant_b": "secret-b"})

    def test_after_checks_pass_and_rollback_all_write_probes(self):
        client = FakeDataApiClient(rls_enabled=True)
        results = rls.run_checks(client, {"tenant_a": "secret-a", "tenant_b": "secret-b"})
        self.assertTrue(all(r["passed"] for r in results))
        self.assertEqual(len(client.transactions), 8)
        self.assertTrue(all(tx["rolled_back"] and not tx["committed"] for tx in client.transactions))

    def test_unexpected_write_allow_fails_and_still_rolls_back(self):
        client = FakeDataApiClient(rls_enabled=True, allow_writes=True)
        results = rls.run_checks(client, {"tenant_a": "secret-a", "tenant_b": "secret-b"})
        write_rows = [r for r in results if r["check"].startswith(("insert", "update", "delete"))]
        self.assertTrue(all(not r["passed"] for r in write_rows))
        self.assertTrue(all(tx["rolled_back"] and not tx["committed"] for tx in client.transactions))

    def test_apply_migration_commits_once_as_migrator(self):
        client = FakeDataApiClient()
        count = rls.apply_migration(client, "secret-migrator", RLS_DIR / "migrations" / "001_enable_rls.up.sql")
        self.assertEqual(count, 3)
        self.assertEqual(len(client.transactions), 1)
        self.assertTrue(client.transactions[0]["committed"])
        self.assertFalse(client.transactions[0]["rolled_back"])

    def test_sanitize_error_strips_arns_endpoints_and_secrets(self):
        raw = (
            "failed on arn:aws:rds:us-east-1:599083837640:cluster:demo "
            "at demo.cluster-abc123.us-east-1.rds.amazonaws.com password=supersecret"
        )
        cleaned = rls.sanitize_error(raw)
        self.assertNotIn("599083837640", cleaned)
        self.assertNotIn("rds.amazonaws.com", cleaned)
        self.assertNotIn("supersecret", cleaned)
        self.assertIn("<redacted-arn>", cleaned)
        self.assertIn("<redacted-endpoint>", cleaned)


if __name__ == "__main__":
    unittest.main()
