"""App-level parity runner for the parallel-run window (UNT22-21, p5).

Compares billing read-surface payloads between the migrated MongoDB backend
(BILLING_BACKEND=mongodb) and the legacy Oracle backend (BILLING_BACKEND=oracle)
through the real Flask app, per the ticket's parity query set:

    /plans, /customer, /customer attrs, month-end RPT-114, reconciliation,
    /me, /entitlement, /usage, /invoices, /invoices/<id>/lines,
    /admin/overdue, /admin/dunning

Backends and sources:

- mongo side, primary: the Atlas migration cluster (secret env
  MONGODB_ATLAS_URI_SCOPED), database tp_mongodb_20261208T155825Z.
- oracle side, primary: the frozen EC2 source via its RO principal (env
  OW_PARITY_ORACLE_JSON = {"user","password","host","port","service"} —
  derived inline from the run's RO DSN secret, never persisted), with
  CURRENT_SCHEMA=OW_BILLING. Read-only: every parity request is a GET, and
  tenant ids are pre-existing so facade ensure_tenant never writes.
- pkg_*-dependent surfaces (/plans, /me, /entitlement, /invoices/<id>/lines,
  /admin/overdue): the RO principal has no EXECUTE on the OW_BILLING packages
  (PLS-00904), so the oracle side falls back to the local fixture Oracle
  (env FIXTURE_ORACLE_JSON), per the wave-2/3 precedent, with attribution
  recorded per surface. The fixture's statically-seeded rows were verified
  byte-identical to the frozen source for every table those functions read
  (tenants/subscriptions/plans/codes/invoices/invoice_lines/rating_periods/
  rating_results/dunning_attempts/credit_notes/customer_master static rows),
  so the fixture payload is a faithful stand-in.
- /usage (pkg_rating): fixture usage_events differ from the frozen source's
  for the static tenants, so a direct stand-in is invalid. Instead the
  oracle backend on the fixture Oracle is byte-compared against the mongodb
  backend on the rehearsal MongoDB (env MONGO_REHEARSAL_URI) loaded from the
  same fixture, plus an availability/shape check of the Atlas endpoint on
  production data.
- /customer, /customer attrs, /invoices, /admin/dunning, month-end RPT-114
  and reconciliation are pure SQL on the oracle side and compare directly
  against the frozen source.

Designed divergences (not drift): report payloads carry a volatile
generated_at and a source.engine label that flips oracle->mongodb by
contract; reconciliation is "baseline" with no checks on the legacy estate
and pass/fail with self-checks on the migrated backend. Those fields are
excluded from equality and asserted separately.

Usage: python run_parity.py --out parity-results.json
"""

import argparse
import copy
import hashlib
import json
import os
import re
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "services" / "legacy-billing" / "app"))

import oracledb  # noqa: E402

import oracle_conn  # noqa: E402
import backends.oracle as oracle_backend  # noqa: E402
import reports as reports_module  # noqa: E402
from app import app  # noqa: E402

TARGET_DB = "tp_mongodb_20261208T155825Z"

# Static-seed tenants/invoices shared byte-identically between the frozen
# source and the fixture (verified at fixture assembly).
TENANT_A = "00000000-0000-0000-0000-000000000002"  # suspended, has invoice 60000000-...-1
TENANT_ADMIN = "a0000000-0000-0000-0000-000000000001"  # owns the static customer row
INVOICE_A = "60000000-0000-0000-0000-000000000001"
USAGE_TENANT_LIVE = "1ebff090-9150-f94d-395b-9cbfb0f5bf74"  # heavy usage tenant, frozen source
USAGE_TENANT_FIXTURE = "ff160000-0000-0000-0000-000000000001"  # heavy usage tenant, fixture
USAGE_PERIOD = ("2026-02-01", "2026-02-28")  # all frozen-source usage events are Feb 2026
FIXTURE_USAGE_PERIOD = ("2026-01-01", "2026-12-31")
NS = "demo"  # sha256-pinned conversion batch 85559852, present in the frozen source


def _oracle_connect_factory(spec):
    def connect():
        conn = oracledb.connect(
            user=spec["user"],
            password=spec["password"],
            host=spec["host"],
            port=int(spec["port"]),
            service_name=spec["service"],
        )
        if spec.get("schema"):
            with conn.cursor() as cur:
                cur.execute(f"ALTER SESSION SET CURRENT_SCHEMA = {spec['schema']}")
        return conn

    return connect


class Context:
    """One backend configuration: flips env vars and the oracle connection
    for the duration of a single request (the app reads both per call)."""

    def __init__(self, name, backend, mongo_uri=None, oracle_spec=None):
        self.name = name
        self.backend = backend
        self.mongo_uri = mongo_uri
        self.oracle_spec = oracle_spec
        self.client = app.test_client()

    def get(self, path, tenant=None, admin=None, retries=1):
        saved = (
            os.environ.get("BILLING_BACKEND"),
            os.environ.get("MONGO_LOCAL_URI"),
            oracle_backend.oracle_connect,
            reports_module.connect_oracle,
        )
        os.environ["BILLING_BACKEND"] = self.backend
        if self.mongo_uri is not None:
            os.environ["MONGO_LOCAL_URI"] = self.mongo_uri
        if self.oracle_spec is not None:
            connect = _oracle_connect_factory(self.oracle_spec)
            oracle_backend.oracle_connect = connect
            reports_module.connect_oracle = connect
        headers = {}
        if tenant:
            headers["X-User-ID"] = tenant
            headers["X-User-Email"] = f"{tenant}@example.invalid"
        if admin:
            headers["X-User-Roles"] = "ADMIN,USER"
        try:
            for attempt in range(retries):
                resp = self.client.get(path, headers=headers)
                try:
                    body = json.loads(resp.get_data(as_text=True))
                except ValueError:
                    body = None
                # The demo M0 cluster's TLS handshake flakes intermittently; a
                # 503 estate-unavailable on the mongodb backend is retried.
                if (
                    self.backend == "mongodb"
                    and resp.status_code == 503
                    and isinstance(body, dict)
                    and body.get("error") == "legacy estate unavailable"
                    and attempt + 1 < retries
                ):
                    time.sleep(min(2 + attempt, 8))
                    continue
                return resp.status_code, body
        finally:
            saved_backend, saved_mongo, saved_ora, saved_rep = saved
            if saved_backend is None:
                os.environ.pop("BILLING_BACKEND", None)
            else:
                os.environ["BILLING_BACKEND"] = saved_backend
            if saved_mongo is None:
                os.environ.pop("MONGO_LOCAL_URI", None)
            else:
                os.environ["MONGO_LOCAL_URI"] = saved_mongo
            oracle_backend.oracle_connect = saved_ora
            reports_module.connect_oracle = saved_rep


_TS_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d+))?$")


def normalize_precision(obj):
    """Truncate ISO-8601 timestamps to millisecond precision on both sides.

    MongoDB BSON datetime is millisecond-precision; the oracle backend renders
    Oracle TIMESTAMP microseconds. The migration accepted ms precision as the
    migrated platform's fixed precision (recon passes with tol-2), so parity
    normalizes rather than reports it as drift. Recorded in every cycle's
    evidence as a documented normalization, not an exclusion.
    """
    if isinstance(obj, dict):
        return {k: normalize_precision(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [normalize_precision(v) for v in obj]
    if isinstance(obj, str):
        m = _TS_RE.match(obj)
        if m and m.group(2):
            frac = (m.group(2) + "000")[:3]
            return f"{m.group(1)}.{frac}"
        return obj
    return obj


def canon(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def strip_paths(obj, prefixes):
    """Deep-copy obj with every key path under prefixes removed."""
    cleaned = copy.deepcopy(obj)

    def strip(node, path):
        if isinstance(node, dict):
            for key in list(node):
                full = f"{path}.{key}" if path else key
                if full in prefixes:
                    del node[key]
                else:
                    strip(node[key], full)
        elif isinstance(node, list):
            for item in node:
                strip(item, path)

    strip(cleaned, "")
    return cleaned


def diff_paths(a, b, path="", out=None, cap=25):
    if out is None:
        out = []
    if len(out) >= cap:
        return out
    if type(a) is not type(b):
        out.append({"path": path or "$", "kind": "type", "oracle_type": type(a).__name__, "mongo_type": type(b).__name__})
        return out
    if isinstance(a, dict):
        for key in sorted(set(a) | set(b)):
                full = f"{path}.{key}" if path else key
                if key not in a:
                    out.append({"path": full, "kind": "missing_oracle"})
                elif key not in b:
                    out.append({"path": full, "kind": "missing_mongo"})
                else:
                    diff_paths(a[key], b[key], full, out, cap)
                if len(out) >= cap:
                    break
    elif isinstance(a, list):
        if len(a) != len(b):
            out.append({"path": path or "$", "kind": "length", "oracle_len": len(a), "mongo_len": len(b)})
        for i, (x, y) in enumerate(zip(a, b)):
            diff_paths(x, y, f"{path}[{i}]", out, cap)
            if len(out) >= cap:
                break
    elif a != b:
        out.append({"path": path or "$", "kind": "value"})
    return out


def compare(label, oracle_result, mongo_result, exclude=()):
    o_status, o_body = oracle_result
    m_status, m_body = mongo_result
    if o_body is not None:
        o_body = normalize_precision(o_body)
    if m_body is not None:
        m_body = normalize_precision(m_body)
    record = {
        "kind": label,
        "status": {"oracle": o_status, "mongo": m_status},
        "normalization": "timestamps truncated to millisecond precision (BSON datetime limit; accepted fixed platform precision under tol-2)",
        "payload_sha256": {
            "oracle": hashlib.sha256(canon(o_body).encode()).hexdigest()[:16] if o_body is not None else None,
            "mongo": hashlib.sha256(canon(m_body).encode()).hexdigest()[:16] if m_body is not None else None,
        },
    }
    if o_status != 200 or m_status != 200:
        record["equal"] = False
        record["error"] = {
            "oracle": o_body if o_status != 200 else None,
            "mongo": m_body if m_status != 200 else None,
        }
        return record
    left = strip_paths(o_body, set(exclude))
    right = strip_paths(m_body, set(exclude))
    diffs = diff_paths(left, right)
    record["equal"] = not diffs
    if diffs:
        record["diffs"] = diffs
        record["diff_count_capped"] = len(diffs) >= 25
    return record


# Per-surface request plans. `source`: "frozen" (oracle side = frozen EC2
# source, mongo side = Atlas) or "fixture" (oracle side = fixture oracle
# stand-in, mongo side = Atlas). /usage is special-cased (fixture pair).
def surface_plan(as_of):
    start, end = USAGE_PERIOD
    return [
        {
            "name": "plans",
            "source": "fixture",
            "pkg": "pkg_plans.fn_list_plans",
            "requests": [("GET /api/v1/billing/plans", f"/api/v1/billing/plans", {"tenant": TENANT_A})],
        },
        {
            "name": "customer",
            "source": "frozen",
            "requests": [("GET /api/v1/billing/customer", f"/api/v1/billing/customer", {"tenant": TENANT_ADMIN})],
        },
        {
            "name": "customer_attrs",
            "source": "frozen",
            "extract": lambda body: body.get("attributes") if isinstance(body, dict) else None,
            "requests": [("GET /api/v1/billing/customer attributes", f"/api/v1/billing/customer", {"tenant": TENANT_ADMIN})],
        },
        {
            "name": "month_end_rpt114",
            "source": "frozen",
            "exclude": ["generated_at", "source.engine"],
            "requests": [("GET /api/reports/month-end?ns=demo", f"/api/reports/month-end?ns={NS}", {})],
        },
        {
            "name": "reconciliation",
            "source": "frozen",
            # Legacy estate reports baseline/no-checks by contract; compare the
            # balances exactly and assert the migrated side's self-checks pass.
            "exclude": ["generated_at", "source.engine", "status", "checks"],
            "extra_assertions": {"mongo_status": "pass", "oracle_status": "baseline"},
            "requests": [("GET /api/reports/reconciliation?ns=demo", f"/api/reports/reconciliation?ns={NS}", {})],
        },
        {
            "name": "me",
            "source": "fixture",
            "pkg": "pkg_plans.fn_entitlement",
            "requests": [
                ("GET /api/v1/billing/me (tenant A)", "/api/v1/billing/me", {"tenant": TENANT_A}),
                ("GET /api/v1/billing/me (admin tenant)", "/api/v1/billing/me", {"tenant": TENANT_ADMIN}),
            ],
        },
        {
            "name": "entitlement",
            "source": "fixture",
            "pkg": "pkg_plans.fn_entitlement",
            "requests": [
                ("GET /api/v1/billing/entitlement (tenant A)", "/api/v1/billing/entitlement", {"tenant": TENANT_A}),
                ("GET /api/v1/billing/entitlement (admin tenant)", "/api/v1/billing/entitlement", {"tenant": TENANT_ADMIN}),
            ],
        },
        {
            "name": "invoices",
            "source": "frozen",
            "requests": [("GET /api/v1/billing/invoices", "/api/v1/billing/invoices", {"tenant": TENANT_A})],
        },
        {
            "name": "invoice_lines",
            "source": "fixture",
            "pkg": "pkg_invoicing.fn_invoice_lines",
            "requests": [
                ("GET /api/v1/billing/invoices/<id>/lines", f"/api/v1/billing/invoices/{INVOICE_A}/lines", {"tenant": TENANT_A}),
            ],
        },
        {
            "name": "admin_overdue",
            "source": "fixture",
            "pkg": "pkg_dunning.fn_overdue_accounts",
            "requests": [
                ("GET /api/v1/billing/admin/overdue", f"/api/v1/billing/admin/overdue?as_of={as_of}", {"admin": True}),
            ],
        },
        {
            "name": "admin_dunning",
            "source": "frozen",
            "requests": [
                ("GET /api/v1/billing/admin/dunning", f"/api/v1/billing/admin/dunning?as_of={as_of}", {"admin": True}),
            ],
        },
    ]


def run(out_path):
    frozen_spec = json.loads(os.environ["OW_PARITY_ORACLE_JSON"])
    frozen_spec["schema"] = "OW_BILLING"
    fixture_spec = json.loads(os.environ["FIXTURE_ORACLE_JSON"])
    atlas_uri = os.environ["MONGODB_ATLAS_URI_SCOPED"]
    rehearsal_uri = os.environ["MONGO_REHEARSAL_URI"]
    as_of = date.today().isoformat()

    results = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "as_of": as_of,
        "ns": NS,
        "inputs": {
            "tenant_a": TENANT_A,
            "tenant_admin": TENANT_ADMIN,
            "invoice_a": INVOICE_A,
            "usage_period": list(USAGE_PERIOD),
            "usage_tenant_live": USAGE_TENANT_LIVE,
            "usage_tenant_fixture": USAGE_TENANT_FIXTURE,
        },
        "mongo_targets": {
            "atlas": f"Atlas migration cluster, db {TARGET_DB}",
            "rehearsal": "local rehearsal MongoDB loaded from the migration fixture",
        },
        "oracle_sources": {
            "frozen": "frozen EC2 source, RO principal, CURRENT_SCHEMA=OW_BILLING (read-only)",
            "fixture": "local fixture Oracle (free:23.9.0.0), .migration/fixtures/manifest.json",
        },
        "surfaces": [],
    }

    contexts = {
        "frozen": Context("oracle-frozen", "oracle", oracle_spec=frozen_spec),
        "fixture": Context("oracle-fixture", "oracle", oracle_spec=fixture_spec),
        "atlas": Context("mongo-atlas", "mongodb", mongo_uri=atlas_uri),
        "rehearsal": Context("mongo-rehearsal", "mongodb", mongo_uri=rehearsal_uri),
    }

    for surface in surface_plan(as_of):
        oracle_ctx = contexts[surface["source"]]
        mongo_ctx = contexts["atlas"]
        comparisons = []
        for label, path, kwargs in surface["requests"]:
            o_result = oracle_ctx.get(path, **kwargs)
            m_result = mongo_ctx.get(path, retries=12, **kwargs)
            extract = surface.get("extract")
            if extract:
                o_result = (o_result[0], extract(o_result[1]))
                m_result = (m_result[0], extract(m_result[1]))
            comp = compare(label, o_result, m_result, exclude=surface.get("exclude", ()))
            assertions = surface.get("extra_assertions")
            if assertions and comp["status"]["oracle"] == 200 and comp["status"]["mongo"] == 200:
                comp["assertions"] = []
                for key, want in assertions.items():
                    side, field = key.split("_", 1)
                    body = o_result[1] if side == "oracle" else m_result[1]
                    comp["assertions"].append(
                        {"check": key, "passed": isinstance(body, dict) and body.get(field) == want}
                    )
            comparisons.append(comp)
        attribution = None
        if surface["source"] == "fixture":
            attribution = {
                "oracle_source": "fixture",
                "reason": f"{surface['pkg']} is not executable by the frozen source's RO principal (PLS-00904); fixture oracle stands in per the wave-2/3 precedent",
                "standin_basis": "statically seeded rows verified byte-identical to the frozen source for every table this read path touches",
                "fixture_manifest": ".migration/fixtures/manifest.json",
            }
        verdict = all(c.get("equal") and all(a["passed"] for a in c.get("assertions", [])) for c in comparisons)
        results["surfaces"].append(
            {
                "name": surface["name"],
                "oracle_source": surface["source"],
                "mongo_target": "atlas",
                "attribution": attribution,
                "comparisons": comparisons,
                "verdict": "PASS" if verdict else "FAIL",
            }
        )

    # /usage: pkg_rating -> fixture-pair byte parity + Atlas availability/shape.
    start, end = FIXTURE_USAGE_PERIOD
    usage_path = f"/api/v1/billing/usage?period_start={start}&period_end={end}"
    comp = compare(
        f"GET /api/v1/billing/usage (fixture pair, tenant {USAGE_TENANT_FIXTURE})",
        contexts["fixture"].get(usage_path, tenant=USAGE_TENANT_FIXTURE),
        contexts["rehearsal"].get(usage_path, tenant=USAGE_TENANT_FIXTURE),
    )
    live_start, live_end = USAGE_PERIOD
    live_path = f"/api/v1/billing/usage?period_start={live_start}&period_end={live_end}"
    a_status, a_body = contexts["atlas"].get(live_path, tenant=USAGE_TENANT_LIVE, retries=12)
    atlas_check = {
        "kind": "atlas availability/shape",
        "status": {"mongo": a_status},
        "shape_ok": (
            a_status == 200
            and isinstance(a_body, dict)
            and set(a_body) == {"summary", "rating", "events"}
        ),
        "row_counts": {
            "summary": len(a_body.get("summary", [])) if isinstance(a_body, dict) else None,
            "rating": len(a_body.get("rating", [])) if isinstance(a_body, dict) else None,
            "events": len(a_body.get("events", [])) if isinstance(a_body, dict) else None,
        },
    }
    verdict = comp.get("equal") and atlas_check["shape_ok"]
    results["surfaces"].append(
        {
            "name": "usage",
            "oracle_source": "fixture",
            "mongo_target": "rehearsal+atlas",
            "attribution": {
                "oracle_source": "fixture",
                "reason": "pkg_rating.fn_usage_summary/fn_usage_rating are not executable by the frozen source's RO principal (PLS-00904), and fixture usage_events differ from the frozen source for the static tenants, so a direct fixture stand-in is invalid",
                "method": "byte parity oracle-backend(fixture) vs mongodb-backend(rehearsal) on the same fixture data, plus an availability/shape check of the Atlas endpoint on production data",
                "fixture_manifest": ".migration/fixtures/manifest.json",
            },
            "comparisons": [comp, atlas_check],
            "verdict": "PASS" if verdict else "FAIL",
        }
    )

    results["summary"] = {
        "pass": sum(1 for s in results["surfaces"] if s["verdict"] == "PASS"),
        "fail": sum(1 for s in results["surfaces"] if s["verdict"] == "FAIL"),
        "total": len(results["surfaces"]),
    }
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(results, indent=1) + "\n")
    print(json.dumps(results["summary"]))
    for surface in results["surfaces"]:
        print(f"{surface['verdict']:4} {surface['name']}")
    return 0 if results["summary"]["fail"] == 0 else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    raise SystemExit(run(args.out))
