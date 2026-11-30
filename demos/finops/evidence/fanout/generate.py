import argparse
import csv
from collections import defaultdict
from decimal import Decimal
from io import StringIO
import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
FIXTURES = HERE.parents[1] / "fixtures" / "fanout"
BASELINE = "2026-11-14..2026-11-20"
OBSERVED = "2026-11-21..2026-11-27"
ZERO = Decimal("0")
CENT4 = Decimal("0.0001")
AUDIT = "/otterworks/dev/audit-service"
SHARED_FLEET = "ec2nodeclass/default:/dev/xvda"
TRANSFER = "DataTransfer-Regional-Bytes"
SESSIONS = {
    "a101-7f4c-4c8b-9001-finops-logs": "f2e98365470b485aaef6ea3975d15474",
    "a202-8e5d-4d9c-9002-finops-storage": "30773a6157b24642b4b2f4c55e212af5",
    "a303-9f6e-4eaf-9003-finops-compute": "9a2135649c15474e890584db54d6164a",
    "a404-0a7f-4fb0-9004-finops-search": "306fd43a813c44faba794ecda68a2b70",
}
MONEY = (
    "baseline_usd", "observed_usd", "variance_usd", "config_change_usd",
    "demand_growth_usd", "unexplained_usd", "claimable_usd",
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def reconcile(amounts):
    baseline, observed, variance, config, demand, residual, _ = amounts
    require(observed - baseline == variance == config + demand + residual,
            f"Unreconciled totals: {amounts}")
    return dict(zip(MONEY, amounts))


def attribute(anomaly_id, service, windows, events):
    observed = windows["observed"]
    actual = Decimal(observed["cost_usd"])
    resource = observed["resource_id"]
    usage_type = observed["usage_type"]
    event = None
    if service:
        baseline = windows["baseline"]
        require(resource and baseline["resource_id"] == resource
                and baseline["usage_type"] == usage_type, f"Billing join failed: {service}")
        before = Decimal(baseline["cost_usd"])
        demand = (before * (Decimal(observed["workload_requests"])
                            / Decimal(baseline["workload_requests"]) - 1)).quantize(CENT4)
        event = events.pop(resource, None)
        if event:
            require(event["anomaly_id"] == anomaly_id and event["service"] == service,
                    f"CloudTrail service or anomaly differs: {resource}")
        config = actual - before - demand if event and resource != AUDIT else ZERO
        if resource == AUDIT:
            status = "audit-90d-untouched"
        elif resource == SHARED_FLEET:
            status = "shared-fleet-withheld"
        else:
            status = "fixture-eligible" if event else "no-configuration-claim"
    else:
        require(set(windows) == {"observed"} and not resource and usage_type == TRANSFER
                and not observed["workload_requests"], f"Invalid residual: {anomaly_id}")
        before = demand = config = ZERO
        status = "untagged-no-claim"

    variance = actual - before
    return {
        "anomaly_id": anomaly_id, "service": service, "resource_id": resource,
        "usage_type": usage_type, "gate": status,
        "config_event": event["changeSummary"] if event else "",
        "source_path": event["fixtureJoin"]["source_path"] if event else "",
        **reconcile((before, actual, variance, config, demand, variance - config - demand,
                     max(config, ZERO) if status == "fixture-eligible" else ZERO)),
    }


def sum_rows(rows):
    return reconcile(tuple(sum((row[key] for row in rows), ZERO) for key in MONEY))


def build():
    fixtures = json.loads((FIXTURES / "anomalies.json").read_text(), parse_float=Decimal)
    cloudtrail = json.loads((FIXTURES / "cloudtrail.json").read_text())
    tag = fixtures["run_tag"]
    require(cloudtrail["run_tag"] == tag, "CloudTrail run tag mismatch")
    events = {event["fixtureJoin"]["resource_id"]: event for event in cloudtrail["Records"]}
    require(len(events) == len(cloudtrail["Records"]), "Duplicate CloudTrail resource")
    billing = defaultdict(dict)
    with (FIXTURES / "billing.csv").open(newline="") as export:
        for row in csv.DictReader(export):
            windows = billing[row["anomaly_id"], row["service"]]
            window = row["window"]
            cost = Decimal(row["cost_usd"])
            require(row["run_tag"] == tag and row["environment"] == "dev"
                    and row["period"] == {"baseline": BASELINE, "observed": OBSERVED}[window],
                    f"Billing scope mismatch: {row}")
            require(window not in windows and cost == cost.quantize(CENT4)
                    and Decimal(row["usage_quantity"]) * Decimal(row["unit_rate_usd"]) == cost,
                    f"Duplicate window or invalid cost: {row}")
            windows[window] = row

    groups = []
    for anomaly in fixtures["anomalies"]:
        anomaly_id = anomaly["anomaly_id"]
        rows = [attribute(anomaly_id, service, billing.pop((anomaly_id, service)), events)
                for service in [*anomaly["services"], ""]]
        totals = sum_rows(rows)
        require((totals["baseline_usd"], totals["observed_usd"], totals["variance_usd"])
                == (anomaly["baseline_usd"], anomaly["observed_usd"], anomaly["delta_usd"]),
                f"Anomaly totals differ from fixture: {anomaly_id}")
        groups.append({"anomaly_id": anomaly_id, "group": anomaly["group"],
                       "worker_session_id": SESSIONS[anomaly_id], "rows": rows, "totals": totals})
    require(not billing and not events, "Unmatched billing or CloudTrail rows")
    return {"run_tag": tag, "environment": "dev", "baseline_period": BASELINE,
            "observed_period": OBSERVED, "anomalies": groups,
            "grand_total": sum_rows([group["totals"] for group in groups])}


def table(label, rows):
    header = [label, "Baseline", "Observed", "Variance", "Config", "Demand",
              "Unexplained", "Claimable"]
    lines = [header, ["---"] + ["---:"] * len(MONEY)]
    lines.extend([name, *(f"{row[key]:.4f}" for key in MONEY)] for name, row in rows)
    return "\n".join("| " + " | ".join(line) + " |" for line in lines)


def markdown(rollup):
    groups = rollup["anomalies"]
    rows = [row for group in groups for row in group["rows"]]
    services = {row["service"]: row for row in rows if row["service"]}
    audit = services["audit-service"]["demand_growth_usd"]
    fleet = services["tenant-compute"]["config_change_usd"]
    retention = sum(row["claimable_usd"] for row in rows
                    if row["config_event"].startswith("PutRetentionPolicy"))
    file, media, collab = (services[service]["claimable_usd"]
                           for service in ("file-service", "media-worker", "collab-service"))
    transfer = sum(row["unexplained_usd"] for row in rows if not row["service"])
    sections = [
        "# Dev FinOps attribution rollup",
        f"Run: `{rollup['run_tag']}`. Matched seven-day windows: **{BASELINE}** (baseline) "
        f"and **{OBSERVED}** (observed). All amounts are USD for the observed week; "
        "claimable means eligible under the fixture gates, not realized savings.",
        "## Anomaly summary",
        table("Anomaly", [(f"`{g['anomaly_id']}`", g["totals"]) for g in groups]
              + [("**Grand total**", rollup["grand_total"])]),
        "Demand is baseline cost × (observed requests / baseline requests − 1). "
        "Configuration is the remaining variance only on tagged rows joined to the synthetic "
        "CloudTrail snapshot by `resource_id`. The untagged charges are entirely unexplained. "
        "Every line, anomaly, and grand total reconciles to four decimal places.",
        "## Gate outcomes and follow-up\n\n"
        f"- **Eligible for retention review — ${retention:.4f}:** document, notification, search, and "
        "analytics log groups. Commit `a84f1b648` (#3405) sets the dev floor to 14 days "
        "from a 7-day variable default; the monitoring module lists all four services. "
        "Review the dev retention floor without changing audit retention.\n"
        f"- **Fixture-eligible, repo action unverified — ${file + media + collab:.4f}:** "
        f"file (${file:.4f}), media (${media:.4f}), and collab (${collab:.4f}). "
        "The referenced source files exist, but the storage "
        "module manages `otterworks-files-dev` with a 365-day noncurrent expiry, not a disabled "
        "14-day expiry on `otterworks-dev-uploads`; it defines no media scratch EBS volume. "
        "The cache module defines optional shared `otterworks-redis-dev`, defaulting to one node, "
        "not the fixture's collab-specific 1→2 change. Verify resource ownership and current "
        "settings before proposing any repo change; fixture attribution alone is not live proof.\n"
        f"- **Withheld — ${fleet:.4f} attributed, $0.0000 claimed:** shared-fleet `EC2NodeClass/default` "
        "gp3 30→50 GiB is corroborated by `a84f1b648`, but no shared-fleet change is proposed.\n"
        "- **Audit — $0.0000 claimed:** `/otterworks/dev/audit-service` stays untouched at 90 "
        f"days; its entire ${audit:.4f} variance is demand.\n"
        f"- **Untagged — ${transfer:.4f} residual, $0.0000 claimed:** all four "
        "`DataTransfer-Regional-Bytes` rows lack service and resource tags.\n"
        "- **Demand only — $0.0000 claimed:** auth, billing, and admin have no joined "
        "configuration event.",
        "## Worker cross-check\n\n"
        "The visible worker table amounts match recomputation and all anomaly totals match "
        "`anomalies.json`. The search/analytics worker's narrative misstated the multiplier: "
        "the 7→14 day change doubles demand-adjusted cost, so the configuration increment "
        "equals (not doubles) the demand-adjusted cost.",
        "## Per-service worksheet",
    ]
    for group in groups:
        sections.extend([
            f"### {group['group']}\n\nWorker session: `{group['worker_session_id']}`.",
            table("Service", [(r["service"] or f"Untagged `{TRANSFER}`", r) for r in group["rows"]]),
            "\n".join(f"- `{r['resource_id']}`: {r['config_event']} "
                      f"([`{r['source_path']}`](../../../../{r['source_path']}))."
                      for r in group["rows"] if r["config_event"]),
        ])
    return "\n\n".join(sections) + "\n"


def render():
    rollup = build()
    fields = ("anomaly_id", "service", "resource_id", "usage_type", *MONEY,
              "config_event", "source_path", "gate")
    export = StringIO()
    writer = csv.DictWriter(export, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    rows = [r for group in rollup["anomalies"] for r in group["rows"]]
    for row in [*rows, {"service": "Grand total", **rollup["grand_total"]}]:
        writer.writerow({**row, **{key: f"{row[key]:.4f}" for key in MONEY}})
    return {
        "rollup.json": json.dumps(rollup, indent=2, default=lambda value: f"{value:.4f}") + "\n",
        "rollup.csv": export.getvalue(),
        "rollup.md": markdown(rollup),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    for name, contents in render().items():
        path = HERE / name
        if args.check:
            require(path.read_text() == contents, f"Regenerate {path}")
        else:
            path.write_text(contents)
    print("Reconciled 12 tagged services and 4 untagged residuals across 4 anomalies.")
    print("Verified rollup.json, rollup.csv, and rollup.md." if args.check else "Wrote all three rollups.")


if __name__ == "__main__":
    main()
