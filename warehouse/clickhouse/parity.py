"""Canonical ordered result fingerprints shared by the source and hosted runners."""

import hashlib
import json
import sys
from decimal import ROUND_HALF_UP, Decimal

KINDS = {
    "collections": "smm",
    "customer_date_drilldown": "ssssmm",
    "dso": "sr",
    "gl_journal": "im",
    "invoice_line_reconciliation": "ssmmm",
    "invoice_revenue": "sm",
    "invoices": "sm",
    "overdue": "sssm",
    "overdue_accounts": "sm",
    "partner_invoice_extract": "s",
    "payments": "sm",
    "revenue": "sm",
}


def canonical(value, kind):
    if value is None:
        return None
    if kind == "s":
        return str(value)
    if kind == "i":
        return str(int(str(value)))
    scale = Decimal("0.01") if kind == "m" else Decimal("0.000001")
    raw = Decimal(str(value))
    amount = raw.quantize(scale, rounding=ROUND_HALF_UP)
    if kind == "m" and raw != amount:
        raise ValueError(f"Expected an exact cent amount, found: {value}")
    return format(abs(amount) if not amount else amount, "f")


def fingerprint(rows, kinds):
    digest = hashlib.sha256()
    count = 0
    samples = []
    for row in rows:
        if len(row) != len(kinds):
            raise ValueError(f"Expected {len(kinds)} result columns, found {len(row)}")
        values = [canonical(v, k) for v, k in zip(row, kinds)]
        digest.update(
            json.dumps(values, ensure_ascii=False, separators=(",", ":")).encode()
        )
        digest.update(b"\n")
        if count < 3:
            samples.append(values)
        count += 1
    return {"rows": count, "sha256": digest.hexdigest(), "samples": samples}


if __name__ == "__main__":
    print(
        json.dumps(
            fingerprint(
                (json.loads(line, parse_float=Decimal) for line in sys.stdin),
                sys.argv[1],
            )
        )
    )
