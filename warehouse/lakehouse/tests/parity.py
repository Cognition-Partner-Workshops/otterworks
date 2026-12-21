import argparse
import io
import json
import os
import subprocess
import sys
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import urlencode
from urllib.request import urlopen

from bteq.runner import Runner, literal

from gateway import LocalDelta, make_server, spark_session
from seed_delta import emulator_connection, seed

ROOT = Path(__file__).resolve().parents[3]
LEGACY = Path(__file__).with_name("legacy")
PARTNER = ROOT / "consumers/partner-extract"


def oracle(runner, name, as_of, parameters=()):
    source = (LEGACY / f"{name}.sql").read_text().replace("CURRENT_DATE", literal(as_of))
    for parameter in parameters:
        source = source.replace("?", literal(parameter), 1)
    runner.execute(source)
    assert not runner.errorcode, runner.output.getvalue()
    return [dict(zip((key.upper() for key in runner.headers), row)) for row in runner.rows]


def compare(label, expected, actual):
    assert len(expected) == len(actual), (label, len(expected), len(actual))
    for i, (left, right) in enumerate(zip(expected, actual)):
        assert left.keys() == right.keys(), (label, left.keys(), right.keys())
        for key, value in left.items():
            if isinstance(value, Decimal) and key in {"OPEN_RATIO", "DSO"}:
                assert abs(value - Decimal(right[key])) <= Decimal("0.000001"), (label, i, key, value, right[key])
            elif isinstance(value, Decimal) or (label.startswith("billing-service") and key in {
                "AMOUNT_DUE", "TAX_AMT", "OPEN_BALANCE",
            }):
                assert Decimal(value) == Decimal(right[key]), (label, i, key, value, right[key])
            else:
                assert (None if value is None else str(value).rstrip()) == right[key], (
                    label, i, key, value, right[key],
                )
    print(f"PASS {label}: {len(actual)} rows", flush=True)


def get(url, name, **params):
    with urlopen(f"{url}/queries/{name}?{urlencode(params)}", timeout=120) as response:
        return json.load(response)


def bteq_file(runner, source, replacements):
    for key, value in replacements.items():
        source = source.replace(key, str(value))
    assert runner.run(source) == 0, runner.output.getvalue()


def check_exports(runner, work, url, as_of):
    extract_date = as_of - timedelta(days=1)
    raw = work / "legacy-raw.csv"
    expected = work / "legacy-partner.csv"
    actual = work / "delta-partner.csv"
    extract_date_int = (extract_date.year - 1900) * 10000 + extract_date.month * 100 + extract_date.day
    source = (PARTNER / "sql/partner_invoice_extract.bteq").read_text()
    bteq_file(runner, source, {
        "@EXPORT_FILE@": raw, "@EXTRACT_DATE_INT@": extract_date_int, "CURRENT_DATE": literal(as_of),
    })
    subprocess.run(["bash", PARTNER / "bin/postprocess.sh", raw, expected], check=True)
    env = {**os.environ, "FINANCE_WAREHOUSE_URL": url, "SFTP_DRY_RUN": "1", "FINANCE_WAREHOUSE_ENABLED": "true"}
    subprocess.run(["bash", PARTNER / "bin/nightly_extract.sh", extract_date.isoformat(), actual],
                   check=True, env=env, capture_output=True, text=True)
    assert actual.read_bytes() == expected.read_bytes(), "partner CSV differs"
    print(f"PASS partner-extract: {len(actual.read_text().splitlines()) - 2} rows (CSV and trailer)", flush=True)

    legacy_bi = ROOT / "warehouse/teradata/scripts/billing/14_account_history_extract.bteq"
    business_date = as_of.strftime("%Y%m%d")
    bteq_file(runner, legacy_bi.read_text(), {
        "${EXPORT_DIR}": work, "${BUSINESS_DATE}": business_date,
        "${TD_HOST}": "localhost", "${TD_USER}": "parity", "${TD_PASSWORD}": "unused",
    })
    actual = work / "delta-account-status.psv"
    subprocess.run([sys.executable, ROOT / "warehouse/lakehouse/export.py", "account_status",
                    as_of.isoformat(), actual], check=True, env=env)
    assert actual.read_bytes() == (work / f"account_status_{business_date}.psv").read_bytes()
    print(f"PASS finance-account-workbook: {len(actual.read_text().splitlines())} rows (PSV)", flush=True)

    invalid_url = subprocess.run(
        [sys.executable, ROOT / "warehouse/lakehouse/export.py", "account_status", as_of.isoformat(), actual],
        env={**env, "FINANCE_WAREHOUSE_URL": work.as_uri()}, capture_output=True, text=True,
    )
    assert invalid_url.returncode != 0 and "must be an HTTP(S) base URL" in invalid_url.stderr
    assert actual.read_bytes() == (work / f"account_status_{business_date}.psv").read_bytes()


def verify(runner, work, url, as_of):
    period = 202601
    cases = [
        ("report-service summary", "report_summary", (period,) * 4, {"period": period}),
        ("report-service overdue", "report_overdue", (period,), {"period": period}),
        ("report-service empty period", "report_summary", (202001,) * 4, {"period": 202001}),
        ("analytics-service", "analytics", ("Active", "Team"), {"status": "Active", "plan": "Team"}),
        ("analytics-service no match", "analytics", ("__none__", "TEAM"), {"status": "__none__", "plan": "TEAM"}),
        ("billing-service explicit run date", "billing", (as_of,), {"run_date": as_of.isoformat()}),
        ("billing-service default date", "billing", (None,), {}),
        ("legacy-billing", "aging", (), {}),
        ("admin-service summary", "admin_summary", (), {}),
        ("admin-service overdue", "admin_overdue", (), {}),
    ]
    for label, name, legacy_args, params in cases:
        compare(label, oracle(runner, name, as_of, legacy_args), get(url, name, **params))
    check_exports(runner, work, url, as_of)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--business-date", type=lambda s: date(int(s[:4]), int(s[4:6]), int(s[6:])), required=True)
    args = parser.parse_args()
    spark = spark_session()
    try:
        with TemporaryDirectory(prefix="billing-delta-") as tmp, emulator_connection() as connection:
            work = Path(tmp)
            seed(spark, connection, work / "delta")
            connection.commit()
            backend = LocalDelta(spark, work / "delta", as_of=args.business_date)
            runner = Runner(connection=connection, output=io.StringIO())
            with make_server(backend, 0) as server:
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    verify(runner, work, f"http://127.0.0.1:{server.server_port}", args.business_date)
                finally:
                    server.shutdown()
                    thread.join()
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
