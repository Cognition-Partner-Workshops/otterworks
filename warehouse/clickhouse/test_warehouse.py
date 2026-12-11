import io
import json
import re
from decimal import Decimal

import pytest
import seed
from benchmark import KINDS, ROOT, run
from build_snapshot import SNAPSHOTS, build
from parity import fingerprint


def test_seed_links_invoice_lines_and_preserves_cent_values():
    invoice = next(seed.rows("invoice_header"))
    lines = seed.rows("invoice_line")
    first = [next(lines) for _ in range(5)]
    assert {line[1] for line in first} == {invoice[0]}
    assert sum(Decimal(line[-1]) for line in first) == Decimal(invoice[5])
    exported = io.StringIO()
    seed.write_table("gl_account", exported)
    assert len(exported.getvalue().splitlines()) == seed.COUNTS["gl_account"]


def test_fingerprint_preserves_order_nulls_and_exact_money():
    reference = [("2026-02", Decimal("10.00")), ("2026-03", None)]
    assert fingerprint(reference, "sm") == fingerprint(
        [["2026-02", 10], ["2026-03", None]], "sm"
    )
    assert fingerprint(reference, "sm") != fingerprint(reversed(reference), "sm")
    assert fingerprint(reference, "sm") != fingerprint(
        [reference[0], ("2026-03", 0)], "sm"
    )
    with pytest.raises(ValueError, match="exact cent"):
        fingerprint([("2026-02", "10.003")], "sm")


def test_translations_cover_all_legacy_queries_and_reference_results():
    legacy = {path.stem for path in (ROOT / "legacy").glob("*.sql")}
    translated = {path.stem for path in (ROOT / "translated").glob("*.sql")}
    expected = json.loads((ROOT / "expected.json").read_text())
    assert translated == legacy == set(expected) == set(KINDS)


def test_optimized_queries_overlay_the_direct_translations():
    optimized = {path.stem for path in (ROOT / "optimized").glob("*.sql")}
    assert optimized == {
        "collections",
        "gl_journal",
        "invoice_line_reconciliation",
        "overdue",
        "overdue_accounts",
        "partner_invoice_extract",
    }
    assert optimized < set(KINDS)


def test_snapshot_builder_refuses_to_overwrite_existing_tables():
    class ExistingHost:
        def sql(self, sql):
            assert "database = 'dw_copy'" in sql
            assert all(name in sql for name in SNAPSHOTS)
            return '["billing_opt_metrics"]\n'

    with pytest.raises(RuntimeError, match="refusing to overwrite: billing_opt_metrics"):
        build(ExistingHost())


def test_report_interleaves_inputs_and_suppresses_metrics_on_parity_failure(tmp_path):
    translations = tmp_path / "translations"
    translations.mkdir()
    for name in ("collections", "payments"):
        (translations / f"{name}.sql").write_text(f"SELECT '{name}'")
    source = json.loads((ROOT / "expected.json").read_text())
    names = []
    ids = []

    class FakeHost:
        def sql(self, sql, *, query_id=None, kinds=None):
            if query_id:
                name = re.search(r"'([a-z_]+)'", sql)[1]
                assert kinds == KINDS[name]
                names.append(name)
                ids.append(query_id)
                return json.dumps(
                    source[name] if name == "payments" else fingerprint([], kinds)
                )
            if "system.tables" in sql:
                return "\n".join(json.dumps([table]) for table in seed.COUNTS)
            assert all(query_id in sql for query_id in ids)
            return "\n".join(
                json.dumps([query_id, 10, 20, 30, 40, 50]) for query_id in ids
            )

    output = tmp_path / "report"
    assert not run(FakeHost(), translations, 2, output)
    assert names == ["collections", "payments"] * 2
    assert len(set(ids)) == 4
    report = json.loads((output / "report.json").read_text())["queries"]
    assert report["collections"]["status"] == "parity failed"
    assert "median" not in report["collections"]
    assert report["payments"]["median"]["cpu_us"] == 50
    assert report["dso"]["status"] == "not translated"
    assert "| payments | parity passed |" in (output / "report.md").read_text()
