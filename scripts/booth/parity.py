"""Booth parity: replay every read route against the Oracle app and the Atlas app and diff the JSON.

Ids come from the Oracle source (read-only). Writes a counts-only summary (no row values).
Usage: python scripts/booth/parity.py [--oracle URL] [--mongo URL] [--out path]
Oracle connection: BOOTH_ORACLE_HOST/PORT/USER and BOOTH_ORACLE_PASSWORD_FILE or ORACLE_PASSWORD.
"""

import argparse
import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timezone

import oracledb


def oracleConnect():
    passwordFile = os.getenv("BOOTH_ORACLE_PASSWORD_FILE")
    password = open(passwordFile).read().strip() if passwordFile else os.getenv("ORACLE_PASSWORD", "ow_billing")
    dsn = f"{os.getenv('BOOTH_ORACLE_HOST', 'localhost')}:{os.getenv('BOOTH_ORACLE_PORT', '52521')}/FREEPDB1"
    return oracledb.connect(user=os.getenv("BOOTH_ORACLE_USER", "ow_billing"), password=password, dsn=dsn)


def routes(cur, invoiceStride):
    cur.execute("SELECT id FROM ow_billing.tenants ORDER BY id")
    tenantIds = [r[0] for r in cur.fetchall()]
    cur.execute("SELECT invoice_id FROM ow_billing.invoice_header ORDER BY invoice_id")
    invoiceIds = [r[0] for r in cur.fetchall()][::invoiceStride]
    paths = ["/plans", "/api/dunning/overdue"]
    paths += [f"/plans/{t}/entitlement" for t in tenantIds]
    paths += [f"/api/invoices/{t}/preview" for t in tenantIds]
    paths += [f"/api/invoices/{i}/lines" for i in invoiceIds]
    return paths


def fetch(base, path):
    try:
        with urllib.request.urlopen(base + path, timeout=60) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as err:
        return err.code, err.read()


def same(a, b):
    if a[0] != b[0]:
        return False
    try:
        return json.loads(a[1]) == json.loads(b[1])
    except ValueError:
        return a[1] == b[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--oracle", default="http://localhost:5101")
    parser.add_argument("--mongo", default="http://localhost:5102")
    parser.add_argument("--invoice-stride", type=int, default=250)
    parser.add_argument("--out", default=".migration/booth/parity.json")
    args = parser.parse_args()

    conn = oracleConnect()
    try:
        paths = routes(conn.cursor(), args.invoice_stride)
    finally:
        conn.close()

    byRoute = {}
    mismatches = []
    for path in paths:
        route = "/" + "/".join(p if not p[:1].isdigit() and not p.startswith(("T", "INV")) else "<id>" for p in path.strip("/").split("/"))
        oracleResp, mongoResp = fetch(args.oracle, path), fetch(args.mongo, path)
        bucket = byRoute.setdefault(route, {"requests": 0, "identical": 0})
        bucket["requests"] += 1
        if same(oracleResp, mongoResp):
            bucket["identical"] += 1
        else:
            mismatches.append({"path": path, "oracle_status": oracleResp[0], "mongo_status": mongoResp[0]})

    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "oracle_app": args.oracle,
        "mongo_app": args.mongo,
        "requests": len(paths),
        "identical": len(paths) - len(mismatches),
        "different": len(mismatches),
        "by_route": byRoute,
        "mismatches": mismatches[:50],
    }
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w") as fh:
        json.dump(summary, fh, indent=2, sort_keys=True)
        fh.write("\n")
    print(json.dumps({k: summary[k] for k in ("requests", "identical", "different")}))
    raise SystemExit(0 if not mismatches else 1)


if __name__ == "__main__":
    main()
