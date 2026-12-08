#!/usr/bin/env python3
"""Validate, replay and publish the CUSTBILL batch under one root lock."""

import argparse
from collections import defaultdict
import csv
from datetime import date, datetime, timezone
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import re
import socket
import sys
import tempfile
import time


ESTATE = Path(__file__).resolve().parents[1]
LEGACY = "CBCUST01"
FIELDS = ("customer_id", "name", "date", "amount_cents", "currency", "record_type")
CURRENCIES = {"USD", "EUR", "GBP"}
RECORD_TYPES = {"01": "INVOICE", "02": "CREDIT"}


class InvalidDrop(ValueError):
    pass


def load_layouts(directory):
    layouts = {}
    for path in sorted(directory.glob("*.json")):
        try:
            data = json.loads(path.read_text())
            width, fields = data["width"], data["fields"]
            if (not re.fullmatch(r"[A-Z][A-Z0-9_-]*", path.stem)
                    or type(width) is not int or width < 1 or set(fields) != set(FIELDS)):
                raise ValueError("invalid width, version or field names")
            spans = {}
            for field in FIELDS:
                start, length = fields[field]
                if (type(start) is not int or type(length) is not int or start < 1
                        or length < 1 or start + length - 1 > width):
                    raise ValueError(f"invalid span for {field}")
                spans[field] = slice(start - 1, start - 1 + length)
            ordered = sorted(spans.values(), key=lambda span: span.start)
            if any(left.stop > right.start for left, right in zip(ordered, ordered[1:])):
                raise ValueError("overlapping field spans")
        except (KeyError, ValueError, TypeError, AttributeError) as exc:
            raise ValueError(f"invalid copybook {path.name}: {exc}") from exc
        layouts[path.stem] = width, spans
    if LEGACY not in layouts or layouts[LEGACY][0] != 65:
        raise ValueError("registry must contain CBCUST01 with width 65")
    return layouts


def money(cents):
    return f"{cents // 100}.{cents % 100:02d}"


def normalize(rows, layout):
    width, spans = layout
    result = []
    for line, row in enumerate(rows, start=2):
        try:
            if len(row) != width:
                raise ValueError(f"record width {len(row)} != {width}")
            if not all(32 <= byte <= 126 for byte in row):
                raise ValueError("record must contain printable ASCII bytes")
            customer, name, bill_date, cents, currency, kind = (
                row[spans[field]].decode("ascii") for field in FIELDS
            )
            if not customer.strip() or "|" in customer or "|" in name:
                raise ValueError("invalid customer ID or name")
            if not re.fullmatch(r"[0-9]{8}", bill_date):
                raise ValueError("invalid billing date format")
            try:
                bill_date = date(int(bill_date[:4]), int(bill_date[4:6]), int(bill_date[6:]))
            except ValueError as exc:
                raise ValueError("invalid calendar date") from exc
            if not re.fullmatch(r"[0-9]+", cents):
                raise ValueError("invalid unsigned amount in cents")
            if currency not in CURRENCIES or kind not in RECORD_TYPES:
                raise ValueError("unknown currency or record type")
            result.append("|".join((customer.rstrip(), name.rstrip(), bill_date.isoformat(),
                                    money(int(cents)), currency, kind)) + "\n")
        except ValueError as exc:
            raise InvalidDrop(f"line {line}: {exc}") from exc
    return "".join(result).encode("ascii")


def parse_drop(raw, layouts):
    lines = raw.splitlines()
    if len(lines) < 2 or not re.fullmatch(rb"HDR CUSTBILL(?: [ -~]*)?", lines[0]):
        raise InvalidDrop("missing or invalid CUSTBILL header")
    trailer = re.fullmatch(rb"TRL([0-9]{10}) *", lines[-1])
    if not trailer:
        raise InvalidDrop("missing or invalid trailer")
    count = int(trailer[1])
    rows = lines[1:-1]
    if count != len(rows):
        raise InvalidDrop(f"trailer count {count} != body count {len(rows)}")

    tags = [token for token in lines[0].split() if re.match(rb"(?:LAYOUT|VERSION)(?:=|$)", token)]
    if tags:
        version = re.fullmatch(rb"(?:LAYOUT|VERSION)=([A-Z][A-Z0-9_-]*)", tags[0])
        if len(tags) != 1 or not version:
            raise InvalidDrop("invalid or ambiguous header layout version")
        version = version[1].decode("ascii")
        if version not in layouts:
            raise InvalidDrop(f"unknown header layout {version}")
        return normalize(rows, layouts[version]), count

    if not rows:
        raise InvalidDrop("empty drop requires an explicit header layout")
    psv = normalize(rows, layouts[LEGACY])
    for version, layout in layouts.items():
        if version == LEGACY or layout[0] != 65:
            continue
        try:
            normalize(rows, layout)
        except InvalidDrop:
            continue
        raise InvalidDrop(f"unversioned records also match {version}; specify layout in header")
    return psv, count


def atomic_write(path, payload, mode=0o600):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
            os.fchmod(stream.fileno(), mode)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def archive(root, name, raw):
    digest = hashlib.sha256(raw).hexdigest()
    path = root / "archive" / "guarded" / digest / name
    if not path.exists():
        atomic_write(path, raw)
    return digest


def stage(root, drop):
    files = sorted(drop.glob("CUSTBILL*.dat"))
    before = {path: path.stat() for path in files}
    if files:
        time.sleep(1)

    def signature(info):
        return info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns

    for source in files:
        raw = source.read_bytes()
        if signature(before[source]) != signature(source.stat()):
            raise InvalidDrop(f"{source.name}: transfer still changing; it remains in the drop")
        pending = root / "incoming" / source.name
        if pending.exists():
            archive(root, source.name, pending.read_bytes())
        archive(root, source.name, raw)
        atomic_write(pending, raw)
        source.unlink()


def report_bytes(validated):
    totals = defaultdict(lambda: [0, 0])
    records = 0
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(("Currency", "RecordType", "RecordCount", "TotalAmount"))
    for psv, expected in validated.values():
        rows = psv.decode("ascii").splitlines()
        if len(rows) != expected:
            raise InvalidDrop("PSV / validated trailer count mismatch")
        records += expected
        for row in rows:
            _, _, _, amount, currency, kind = row.split("|")
            group = totals[currency, kind]
            group[0] += 1
            group[1] += int(amount.replace(".", ""))
    if records != sum(count for count, _ in totals.values()):
        raise InvalidDrop("report / validated trailer count mismatch")
    for (currency, kind), (count, cents) in sorted(totals.items()):
        writer.writerow((currency, RECORD_TYPES[kind], count, money(cents)))
    return output.getvalue().encode("ascii"), records


def flag_stale(root, report_dirs, failures):
    alert = (json.dumps({"status": "stale", "at": datetime.now(timezone.utc).isoformat(),
                         "failures": failures}, indent=2) + "\n").encode()
    for directory in report_dirs:
        atomic_write(directory / "custbill.stale.json", alert, 0o644)
    atomic_write(root / "alerts" / "custbill.json", alert)
    for failure in failures:
        print(f"CUSTBILL ALERT: {failure}", file=sys.stderr)


def guarded_batch(root, layouts, report_dirs):
    incoming = root / "incoming"
    quarantine = root / "quarantine"
    state = root / "guarded" / "accepted.json"
    pending = {}
    if not state.exists():
        pending.update({p.stem: p for p in incoming.glob("CUSTBILL*.dat.done")})
    pending.update({p.name: p for p in quarantine.glob("CUSTBILL*.dat")})
    pending.update({p.name: p for p in incoming.glob("CUSTBILL*.dat")})
    failures, changed = [], {}
    if not state.exists():
        orphans = sorted(p.name for p in (root / "parsed").glob("CUSTBILL*.psv")
                         if p.with_suffix(".dat").name not in pending)
        if orphans:
            failures.append(f"no source drop to verify existing PSV files: {', '.join(orphans)}")
    accepted = json.loads(state.read_bytes()) if state.exists() else {}
    for name, path in sorted(pending.items()):
        raw = path.read_bytes()
        digest = archive(root, name, raw)
        if name in accepted and accepted[name]["sha256"] == digest:
            continue
        try:
            psv, count = parse_drop(raw, layouts)
        except InvalidDrop as exc:
            atomic_write(quarantine / name, raw)
            if path.parent == incoming:
                path.unlink()
            failures.append(f"{name}: {exc}")
            continue
        changed[name] = {"sha256": digest, "psv": psv.decode("ascii"), "count": count}
    if failures:
        flag_stale(root, report_dirs, failures)
        return 1
    if not pending:
        print("CUSTBILL: no pending drops; report unchanged")
        return 0

    stale = any((directory / "custbill.stale.json").exists() for directory in report_dirs)
    unpublished = any(not any(directory.glob("finance_billing_*.csv"))
                      for directory in report_dirs)
    if changed or stale or unpublished:
        accepted.update(changed)
        batch = {name: (item["psv"].encode("ascii"), item["count"])
                 for name, item in accepted.items()}
        payload, records = report_bytes(batch)
        for name, (psv, _) in batch.items():
            atomic_write(root / "parsed" / Path(name).with_suffix(".psv"), psv, 0o644)
        stem = f"finance_billing_{date.today():%Y%m%d}"
        for directory in report_dirs:
            xls, csv_path = directory / f"{stem}.xls", directory / f"{stem}.csv"
            atomic_write(xls, payload, 0o644)
            atomic_write(csv_path, payload, 0o644)
            if csv_path.read_bytes() != xls.read_bytes():
                raise InvalidDrop("published CSV and XLS differ")
        atomic_write(state, (json.dumps(accepted, sort_keys=True) + "\n").encode())
        print(f"CUSTBILL: reconciled {records} records; {stem}.csv and .xls match")
    else:
        print("CUSTBILL: replay already accepted; report unchanged")

    for name, path in pending.items():
        done = incoming / f"{name}.done"
        if path != done and (not done.exists() or done.read_bytes() != path.read_bytes()):
            atomic_write(done, path.read_bytes())
    for directory in report_dirs:
        (directory / "custbill.stale.json").unlink(missing_ok=True)
    for name, path in pending.items():
        (quarantine / name).unlink(missing_ok=True)
        if path != incoming / f"{name}.done":
            path.unlink(missing_ok=True)
    return 0


def locations():
    host = socket.gethostname()
    if host == "otterworks-etl-prod-01":
        return Path("/data/otterworks"), Path("/sftp/mainframe/upload")
    if host == "otterworks-etl-uat":
        return Path("/data2/otterworks_uat"), Path("/sftp_uat/mainframe/upload")
    root = Path(os.environ.get("OTTERWORKS_LEGACY_ROOT") or "/tmp/otterworks-legacy")
    return root, root / "sftp-drop" / "upload"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--layouts", type=Path, default=ESTATE / "layouts")
    parser.add_argument("--publish-dir", type=Path)
    parser.add_argument("--stage-only", action="store_true")
    args = parser.parse_args()
    root, drop = locations()
    report_dirs = [root / "reports"]
    if args.publish_dir is not None:
        report_dirs.append(args.publish_dir)
    root.mkdir(parents=True, exist_ok=True)
    with (root / ".custbill.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            stage(root, drop)
            if not args.stage_only:
                return guarded_batch(root, load_layouts(args.layouts), report_dirs)
        except (OSError, ValueError) as exc:
            flag_stale(root, report_dirs, [str(exc)])
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
