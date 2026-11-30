"""Build .migration/booth/evidence.json (schemaVersion 1) for the estate explorer.

Reads only recon harness result.json files and the booth parity summary; never a database.
A unit is `passed` only when every harness result it names has verdict PASS; units with no
result stay `pending`. Counts are taken from the loader records next to each result.
Usage: python scripts/booth/build_evidence.py --evidence-root DIR --run-id ID [--parity FILE]
"""

import argparse
import json
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

UNITS = [
    ("customers", "Customers (CUSTOMER_MASTER + EAV attributes)", ["U1"]),
    ("invoices", "Invoices (INVOICE_HEADER + INVOICE_LINE, orphans quarantined)", ["U2"]),
    ("billing", "Reference data, billing core and app backend", ["U0", "U3", "U4"]),
    ("documents", "Postgres documents (out of scope for this run)", []),
    ("files", "DynamoDB file metadata (out of scope for this run)", []),
]


def readJson(path):
    return json.loads(path.read_text()) if path.exists() else None


def unitEvidence(root, unitId, label, parts, evidenceUrl):
    checks, sourceCount, targetCount = [], 0, 0
    if not parts:
        return {"id": unitId, "label": label, "status": "pending", "checks": [], "evidenceUrl": evidenceUrl}
    statuses = []
    for part in parts:
        result = readJson(root / part / "recon" / "result.json")
        load = readJson(root / part / "load-live.json")
        if result is None:
            checks.append({"name": f"{part} recon", "status": "untested", "detail": "no harness result"})
            statuses.append("pending")
            continue
        verdict = result.get("verdict")
        tiers = result.get("tiers") or {}
        tierNames = ", ".join(sorted(tiers)) if isinstance(tiers, dict) else ""
        checks.append({
            "name": f"{part} recon harness ({', '.join(result.get('collections', []))})",
            "status": "passed" if verdict == "PASS" else "failed",
            "detail": f"verdict {verdict}; merge_eligible {result.get('merge_eligible')}; tiers {tierNames}".strip(),
        })
        statuses.append("passed" if verdict == "PASS" else "failed")
        if load:
            sourceCount += sum(v for k, v in (load.get("source_counts") or {}).items() if not k.endswith(("_matched", "_orphans")))
            targetCount += sum((load.get("doc_counts") or {}).values())
    status = "failed" if "failed" in statuses else ("pending" if "pending" in statuses else "passed")
    return {
        "id": unitId,
        "label": label,
        "status": status,
        "sourceCount": sourceCount,
        "sourceCountLabel": "Oracle rows across the unit's source tables",
        "targetCount": targetCount,
        "targetCountLabel": "Atlas documents across the unit's collections (embedded rows are not counted separately)",
        "checks": checks,
        "evidenceUrl": evidenceUrl,
    }


def fetchSample(base, path):
    req = urllib.request.Request(base + path, headers={"X-User-ID": "booth-evidence-sample"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        body = json.loads(resp.read())
    return {"route": path, "app": base, "body": body[0] if isinstance(body, list) and body else body}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--evidence-root", required=True, type=Path)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--parity", type=Path)
    parser.add_argument("--evidence-url", default="")
    parser.add_argument("--sample-oracle", help="Oracle app base URL for a paired catalog sample")
    parser.add_argument("--sample-mongo", help="Atlas app base URL for a paired catalog sample")
    parser.add_argument("--sample-route", default="/api/v1/billing/plans")
    parser.add_argument("--out", type=Path, default=Path(".migration/booth/evidence.json"))
    args = parser.parse_args()

    units = [unitEvidence(args.evidence_root, uid, label, parts, args.evidence_url) for uid, label, parts in UNITS]
    parity = readJson(args.parity) if args.parity else None
    if parity:
        billing = next(u for u in units if u["id"] == "billing")
        billing["checks"].append({
            "name": "App parity: Oracle app vs Atlas app, every read route",
            "status": "passed" if parity["different"] == 0 else "failed",
            "detail": f"{parity['identical']}/{parity['requests']} responses identical",
        })
        if parity["different"]:
            billing["status"] = "failed"

    if args.sample_oracle and args.sample_mongo:
        billing = next(u for u in units if u["id"] == "billing")
        billing["sourceSample"] = fetchSample(args.sample_oracle, args.sample_route)
        billing["targetSample"] = fetchSample(args.sample_mongo, args.sample_route)

    evidence = {
        "schemaVersion": 1,
        "runId": args.run_id,
        "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "sourceLabel": "Oracle OW_BILLING (NS=demo)",
        "targetLabel": "MongoDB Atlas otterworks-demo / ow_tp_mmp_live",
        "scope": {"label": "Oracle billing migration", "unitIds": [uid for uid, _, parts in UNITS if parts]},
        "units": units,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(evidence, indent=2) + "\n")
    print(json.dumps({u["id"]: u["status"] for u in units}))


if __name__ == "__main__":
    main()
