"""Rehearse one clean night, a bad drop, and recovery on the next guarded run."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ESTATE = Path(__file__).resolve().parents[1]
V1 = "C000000001" + f"{'FIRST CUSTOMER':30}" + "20260228" + "000000001050USD01"
V2_BODY = "C000000002" + f"{'SECOND CUSTOMER':30}" + "BRCH" + "20260228" + "000000001234EUR02"
REPORT_HEADER = b"Currency,RecordType,RecordCount,TotalAmount\n"


def drop(body, version="", count=1):
    return f"HDR CUSTBILL EXTRACT{version}\n{body}\nTRL{count:010d}\n".encode()


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def run(root, layouts, expected, *args):
    env = dict(os.environ, OTTERWORKS_LEGACY_ROOT=str(root), LC_ALL="C", TZ="UTC")
    result = subprocess.run(["bash", ESTATE / "run_all.sh", "--layouts", layouts, *args],
                            env=env, capture_output=True, text=True, timeout=30)
    require(result.returncode == expected,
            f"expected exit {expected}, got {result.returncode}: {result.stdout}{result.stderr}")
    return result


def reports(directory):
    csv, = directory.glob("finance_billing_*.csv")
    return csv, csv.with_suffix(".xls")


def register_v2(layouts):
    v2 = json.loads((layouts / "CBCUST01.json").read_bytes())
    v2["width"] += 4
    for field in ("date", "amount_cents", "currency", "record_type"):
        v2["fields"][field][0] += 4
    (layouts / "CBCUST02.json").write_text(json.dumps(v2))


def rehearse(work):
    root, layouts, mirror = work / "batch", work / "layouts", work / "published"
    shutil.copytree(ESTATE / "layouts", layouts)
    upload = root / "sftp-drop" / "upload"
    upload.mkdir(parents=True)
    clean, changed = "CUSTBILL_CLEAN.dat", "CUSTBILL_CHANGED.dat"
    clean_bytes = drop(V1)
    (upload / clean).write_bytes(clean_bytes)
    run(root, layouts, 0, "--stage-only")
    require((root / "incoming" / clean).read_bytes() == clean_bytes
            and not (upload / clean).exists(), "clean drop was not staged")
    run(root, layouts, 0, "--publish-dir", mirror)
    csv, xls = reports(root / "reports")
    published = (*reports(mirror), csv, xls)
    first = REPORT_HEADER + b"USD,INVOICE,1,10.50\n"
    require(all(p.read_bytes() == first for p in published), "wrong v1 report")
    require((root / "incoming" / f"{clean}.done").read_bytes() == clean_bytes,
            "clean drop was not marked done")
    first_mtimes = [p.stat().st_mtime_ns for p in published]

    changed_bytes = drop(V2_BODY, " LAYOUT=CBCUST02")
    (upload / changed).write_bytes(changed_bytes)
    result = run(root, layouts, 1, "--publish-dir", mirror)
    quarantined = root / "quarantine" / changed
    alert = root / "alerts" / "custbill.json"
    stale = [directory / "custbill.stale.json" for directory in (csv.parent, mirror)]
    require("unknown header layout CBCUST02" in result.stderr
            and "unknown header layout CBCUST02" in alert.read_text()
            and all(p.exists() for p in stale), "missing layout alert or stale status")
    require(quarantined.read_bytes() == changed_bytes
            and not (root / "incoming" / f"{changed}.done").exists(), "raw drop not quarantined")
    require(all(p.read_bytes() == first for p in published)
            and [p.stat().st_mtime_ns for p in published] == first_mtimes,
            "failure changed the last good reports")

    register_v2(layouts)
    run(root, layouts, 0, "--publish-dir", mirror)
    final = REPORT_HEADER + b"EUR,CREDIT,1,12.34\nUSD,INVOICE,1,10.50\n"
    published = (*reports(mirror), *reports(root / "reports"))
    require(all(p.read_bytes() == final for p in published), "recovered report did not reconcile")
    parsed = root / "parsed"
    require((parsed / "CUSTBILL_CLEAN.psv").read_text() ==
            "C000000001|FIRST CUSTOMER|2026-02-28|10.50|USD|01\n"
            and (parsed / "CUSTBILL_CHANGED.psv").read_text() ==
            "C000000002|SECOND CUSTOMER|2026-02-28|12.34|EUR|02\n", "wrong normalized PSV")
    require(not any(p.exists() for p in [quarantined, *stale])
            and (root / "incoming" / f"{changed}.done").read_bytes() == changed_bytes,
            "replay did not resolve quarantine")
    archived = list((root / "archive" / "guarded").glob(f"*/{changed}"))
    require(len(archived) == 1 and archived[0].read_bytes() == changed_bytes,
            "archive did not preserve the original raw drop")

    final_mtimes = [p.stat().st_mtime_ns for p in published]
    (upload / changed).write_bytes(changed_bytes)
    run(root, layouts, 0, "--publish-dir", mirror)
    require(all(p.read_bytes() == final for p in published)
            and [p.stat().st_mtime_ns for p in published] == final_mtimes,
            "idempotent replay changed the report")
    return (
        "PASS clean night: CBCUST01 published 1 USD invoice for 10.50\n"
        "PASS layout drift: CBCUST02 quarantined and alerted; last good CSV/XLS unchanged and stale\n"
        "PASS automatic recovery: registered CBCUST02; replay cleared stale status without a re-upload\n"
        "PASS reconciliation: 2 trailer records = 2 PSV rows = 2 report records; CSV == XLS\n"
        "PASS recovered totals: EUR CREDIT 12.34; USD INVOICE 10.50; duplicate replay unchanged\n"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ESTATE / "reports" / "guard-proof")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    summary = args.output / "summary.txt"
    summary.unlink(missing_ok=True)
    work = Path(tempfile.mkdtemp(prefix="run-", dir=args.output))
    result = rehearse(work)
    summary.write_text(result + f"Artifacts: {work}\n")
    print(result + f"Summary: {summary}", end="\n")


if __name__ == "__main__":
    main()
