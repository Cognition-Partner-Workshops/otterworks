#!/usr/bin/env python3
"""Synthetic fixture generator for the Oracle -> MongoDB Atlas migration.

Builds the fixture seed script + manifest under .migration/fixtures/ from the
committed contracts on the run branch:

  - .migration/census.json          (DDL census: tables, columns, static seed_rows)
  - .migration/data_profile.json    (live measured fan-out / row counts / shapes)
  - .migration/access_patterns.json (confirmed hot/warm/cold workload shape)
  - the mapping spec (--spec; .migration/mapping_spec.json by default) for
    spec_version

Sizing comes from the LIVE data profile (origin "live"), not estimates:

  - Core billing mirrors the live profile exactly, which the committed static
    seed already does (rating_periods/results, invoices+lines, credit notes,
    dunning, notifications): zero synthetic rows there.
  - Tenants/subscriptions/usage events scale to live counts (70 tenants,
    1 subscription each, usage fan-out p50/p99/max 13/25/25), plus ONE outlier
    parent tenant at OUTLIER_USAGE_EVENTS (10x live max) — the s2.4 step
    requires one outlier parent even though the live distribution has none.
  - Horror tables (CUSTOMER_MASTER, INVOICE_HEADER/LINE, ENTITY_ATTR_VALUE)
    carry all the volume, scaled to HORROR_SCALE of live rows while preserving
    shape statistics: exactly 8 lines per header, CUST_ID always resolving,
    TENANT_ID never resolving (0% in live), ~0.025% orphan INVOICE_IDs on
    lines, EAV max 4 attrs/entity over 8 distinct attributes, CSV columns at
    live element counts.
  - History/audit tables are EMPTY in the live profile; the fixture keeps small
    token populations (documented deviation) so the history_copy load path and
    NULL handling are testable at all.

Deterministic: fixed RNG seed, fixed generation order. Same inputs -> byte-
identical seed script (the manifest's produced_at timestamp excepted).
Rebuild at a new signed spec version = one re-run:

    python3 .migration/fixtures/generate_fixture.py --spec .migration/mapping_spec.json

Outputs:
  .migration/fixtures/oracle/90_synthetic_seed.sql  (INSERTs; sorts after the
      schema's 01-04 scripts, so a fixture DDL dir = schema dir + this file +
      00_fixture_meta_compat.sql)
  .migration/fixtures/manifest.json                 (wave-preflight fixture
      manifest contract: source/method/masked_columns/produced_at/produced_by/
      row_counts/spec_version, plus pinned input hashes)

Seed script usage (local rehearsal estate, plugin skills/schema-modeling):
    mkdir -p /tmp/fixture-ddl && cp services/legacy-billing/db/oracle/schema/*.sql /tmp/fixture-ddl/
    cp .migration/fixtures/oracle/00_fixture_meta_compat.sql .migration/fixtures/oracle/90_synthetic_seed.sql /tmp/fixture-ddl/
    cd <plugin checkout> && ORACLE_FIXTURE_PWD=<local-only pwd> ORACLE_DDL_DIR=/tmp/fixture-ddl \
      docker compose -f skills/schema-modeling/docker-compose.local.yml --profile oracle up -d
Fixture is ready when mmp_fixture_meta.scripts_failed = 0.

Self-check: generation always validates PK uniqueness, FK integrity per the
designed link semantics (core FKs resolve; horror CUST_ID resolves, horror
TENANT_ID never does, a bounded count of orphan INVOICE_IDs on lines), unique
constraints, trigger rules (usage units > 0, known kind codes), and census
type limits, and fails loudly rather than emitting a broken fixture.
"""

import argparse
import hashlib
import json
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

RNG_SEED = 20261208
REPO_ROOT = Path(__file__).resolve().parents[2]
MIGRATION = REPO_ROOT / ".migration"
OUT_DIR = MIGRATION / "fixtures"
SEED_PATH = OUT_DIR / "oracle" / "90_synthetic_seed.sql"
MANIFEST_PATH = OUT_DIR / "manifest.json"

# ---------------------------------------------------------------------------
# Sizing model (all derived from the live data profile; see build()).
# ---------------------------------------------------------------------------
HORROR_SCALE = 0.10             # fraction of live horror-table rows kept
NUM_SYNTH_TENANTS = 60          # + 10 static = 70, the live tenant count
OUTLIER_TENANT_INDEX = 0        # first synthetic tenant is the outlier parent
OUTLIER_USAGE_EVENTS = 250      # 10x live max (25); required single outlier parent
USAGE_P50_TARGET = 13           # live fanout TENANTS->USAGE_EVENTS p50
USAGE_P99_CAP = 25              # live fanout max == p99 == 25
LINES_PER_HEADER = 8            # live INVOICE_LINE per INVOICE_HEADER ratio
ORPHAN_LINE_RATE = 0.00025      # live unresolved INVOICE_LINE.INVOICE_ID rate
SUBSCRIPTIONS_HIST_ROWS = 10    # deviation: live is 0; token rows for testability
CUSTOMER_MASTER_HIST_ROWS = 5   # deviation: live is 0
AUDIT_LOG_ROWS = 20             # deviation: live is 0

# Static seed ids (committed 03_seed_static.sql / 04_upgrade_static.sql).
# Synthetic ids never collide: they use the 'ff' high byte; static ids use
# 0x0..0xa high bytes, and static EAV ids are numeric 99000000000001..8.
STATIC_TENANT_IDS = (
    [f"00000000-0000-0000-0000-00000000000{i}" for i in range(1, 10)]
    + ["a0000000-0000-0000-0000-000000000001"]
)
STATIC_PLAN_IDS = [f"10000000-0000-0000-0000-00000000000{i}" for i in range(1, 4)]

# Actual rows the schema scripts (01-04 + compat shim) produce, measured
# against the rehearsed fixture database (2026-12-08). census.seed_rows is
# empty since the census moved to live_catalog mode. Re-verify if the schema
# scripts change.
STATIC_SEED_ROWS = {
    "CODES": 32, "TENANTS": 10, "PLANS": 3, "SUBSCRIPTIONS": 10,
    "USAGE_EVENTS": 13, "RATING_PERIODS": 3, "RATING_RESULTS": 3,
    "INVOICES": 4, "INVOICE_LINES": 4, "CREDIT_NOTES": 5,
    "DUNNING_ATTEMPTS": 1, "NOTIFICATIONS": 1, "CUSTOMER_MASTER": 1,
    "ENTITY_ATTR_VALUE": 4, "FIXTURE_META": 1,  # 04_upgrade MERGE marker row
}

FIRST = ["Acme", "Brindle", "Cobalt", "Drift", "Ember", "Fable", "Gannet",
         "Harbor", "Incline", "Juniper", "Kestrel", "Lumen", "Marrow", "Nimbus",
         "Opal", "Pinnacle", "Quarry", "Ridgeline", "Summit", "Tidal"]
SECOND = ["Analytics", "Logistics", "Media", "Health", "Retail", "Energy",
          "Foods", "Travel", "Finance", "Robotics", "Games", "Cloud",
          "Systems", "Labs", "Works", "Group"]
STATES = ["IL", "CA", "NY", "TX", "WA", "CO", "MA", "OR"]
MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP",
          "OCT", "NOV", "DEC"]
EAV_ATTRS = [
    ("PORTAL_THEME", ["dark", "light"], "STR"),
    ("LEGACY_TIER", ["priority", "standard"], "STR"),
    ("TAX_REGION_OVERRIDE", ["US-IL", "US-CA"], "STR"),
    ("SUPPORT_SEATS", None, "NUM"),
    ("RENEWAL_DT", None, "DATE"),
    ("BILLING_CONTACT", ["ops", "finance"], "STR"),
    ("DATA_RESIDENCY", ["us", "eu"], "STR"),
    ("ESCALATION_TIER", None, "NUM"),
]
PROMO_CODES = ["WELCOME10", "LOYALTY5", "MIGRATE25", "REFERENCE15"]


def oracleDateString(dt):
    """'DD-MON-YY' — the stringly-typed date format the horror tables use."""
    return "%02d-%s-%02d" % (dt.day, MONTHS[dt.month - 1], dt.year % 100)


class Fixture:
    def __init__(self, census, spec):
        self.rng = random.Random(RNG_SEED)
        self.census = census
        self.spec = spec
        self.rows = {}          # table -> list of dicts (column -> python value)
        self.seq = {}           # table -> int, for synthetic id generation
        self.colmeta = {}       # table -> {column: census column meta}
        for table, meta in census["tables"].items():
            self.colmeta[table] = {c["name"]: c for c in meta["columns"]}
            self.rows[table] = []

    def newId(self, tableIdx, table):
        self.seq[table] = self.seq.get(table, 0) + 1
        return "ff%02d0000-0000-0000-0000-%012d" % (tableIdx, self.seq[table])

    def ghostTenantId(self, n):
        """A tenant id that intentionally never resolves (live horror-table shape)."""
        return "ffee0000-0000-0000-0000-%012d" % n

    def add(self, table, row):
        self.rows[table].append(row)
        return row


def liveFanout(profile, parent, child):
    for s in profile["stats"]:
        if s["query_id"] == "fanout" and s["subject"].get("parent") == parent \
                and s["subject"].get("child") == child:
            return s["values"]
    return None


def liveRows(profile, table):
    for s in profile["stats"]:
        if s["query_id"] == "row_bytes" and s["subject"].get("table") == table:
            return s["values"].get("rows_seen")
    return None


def build(fx, profile):
    rng = fx.rng
    base = datetime(2025, 12, 1)  # fixture time anchor, aligned with static seed

    measured = {
        "tenants": liveRows(profile, "TENANTS"),
        "usage_fanout": liveFanout(profile, "TENANTS", "USAGE_EVENTS"),
        "invoice_lines_fanout": liveFanout(profile, "INVOICES", "INVOICE_LINES"),
        "credit_notes_fanout": liveFanout(profile, "TENANTS", "CREDIT_NOTES"),
        "customer_master_rows": liveRows(profile, "CUSTOMER_MASTER"),
        "invoice_header_rows": liveRows(profile, "INVOICE_HEADER"),
        "invoice_line_rows": liveRows(profile, "INVOICE_LINE"),
        "eav_rows": liveRows(profile, "ENTITY_ATTR_VALUE"),
    }

    # --- tenants: scale to the live count ----------------------------------
    tenants = []
    usedNames = {"Tenant One", "Tenant Two", "Tenant Three", "Tenant Four",
                 "Tenant Five", "Tenant Six", "Tenant Seven", "Tenant Eight",
                 "Tenant Nine", "OtterWorks Admin"}
    i = 0
    while len(tenants) < NUM_SYNTH_TENANTS:
        name = "%s %s" % (FIRST[i % len(FIRST)], SECOND[(i // len(FIRST)) % len(SECOND)]
                          if i >= len(FIRST) else SECOND[i % len(SECOND)])
        i += 1
        if name in usedNames:
            continue
        usedNames.add(name)
        tid = fx.newId(0x10, "TENANTS")
        tenants.append(tid)
        fx.add("TENANTS", {
            "ID": tid, "NAME": name,
            "TAX_EXEMPT_YN": "Y" if rng.random() < 0.04 else "N",
            "STATUS_CD": 10 if rng.random() < 0.9 else 20,
        })
    allTenants = STATIC_TENANT_IDS + tenants
    outlierTenant = tenants[OUTLIER_TENANT_INDEX]

    # --- subscriptions: exactly one per tenant, nearly all active (live) ----
    synthSubs = []
    for n, tid in enumerate(tenants):
        status = 20 if n == len(tenants) - 1 else 10  # 1 suspended, mirroring 69:1
        sid = fx.newId(0x11, "SUBSCRIPTIONS")
        starts = base + timedelta(days=rng.randint(0, 45))
        fx.add("SUBSCRIPTIONS", {
            "ID": sid, "TENANT_ID": tid, "PLAN_ID": rng.choice(STATIC_PLAN_IDS),
            "STARTS_ON": starts.date(), "ENDS_ON": None, "STATUS_CD": status,
            "SUSPENDED_ON": (starts + timedelta(days=rng.randint(30, 120))).date()
            if status == 20 else None,
        })
        synthSubs.append(sid)

    # --- usage events: fan-out p50/p99/max 13/25/25 plus the outlier parent --
    for tid in allTenants:
        if tid == outlierTenant:
            nEvents = OUTLIER_USAGE_EVENTS
        else:
            nEvents = max(1, min(USAGE_P99_CAP,
                                 USAGE_P50_TARGET + rng.randint(-5, 5)))
            if rng.random() < 0.08:
                nEvents = rng.randint(19, USAGE_P99_CAP)
        for _ in range(nEvents):
            fx.add("USAGE_EVENTS", {
                "ID": fx.newId(0x19, "USAGE_EVENTS"), "TENANT_ID": tid,
                "OCCURRED_AT": base + timedelta(
                    days=rng.randint(0, 120), seconds=rng.randint(0, 86399),
                    microseconds=rng.choice([0, rng.randint(1, 999999)])),
                "UNITS": rng.randint(1, 5000),
                # live mix 505 api / 162 compute / 150 storage
                "KIND_CD": rng.choice([1, 1, 1, 1, 1, 2, 2, 3, 3, 3]),
            })

    # --- core billing facts: live counts equal the static seed --------------
    # rating_periods/results, invoices+lines, credit notes, dunning and
    # notifications all match the committed static seed one-for-one in the
    # live profile (3/3/4/4/5/1/1); zero synthetic rows there by design.

    # --- audit log: empty in live; token rows for NULL-handling tests --------
    for i in range(AUDIT_LOG_ROWS):
        fx.add("BILLING_AUDIT_LOG", {
            "LOG_ID": 100000 + i,
            "LOGGED_AT": (base + timedelta(minutes=rng.randint(0, 170000))).date(),
            "MODULE": None if rng.random() < 0.10 else rng.choice(
                ["pkg_rating", "pkg_plans", "job_month_end", "api"]),
            "MESSAGE": None if rng.random() < 0.15 else
                "synthetic audit message %d" % i,
        })

    # --- subscriptions_hist: empty in live; token trigger-style copies --------
    allSubs = fx.rows["SUBSCRIPTIONS"]
    for i in range(SUBSCRIPTIONS_HIST_ROWS):
        src = rng.choice(allSubs)
        fx.add("SUBSCRIPTIONS_HIST", {
            "HIST_ID": 500000 + i,
            "HIST_DT": oracleDateString(base + timedelta(days=rng.randint(0, 120)))
                       + " %02d:%02d:%02d" % (rng.randint(0, 23), rng.randint(0, 59),
                                              rng.randint(0, 59)),
            "HIST_OP": rng.choice(["UPD", "UPD", "DEL"]),
            "ID": src["ID"], "TENANT_ID": src["TENANT_ID"],
            "PLAN_ID": src["PLAN_ID"], "STARTS_ON": src["STARTS_ON"],
            "ENDS_ON": src["ENDS_ON"], "STATUS_CD": rng.choice([10, 20, 30]),
            "SUSPENDED_ON": src["SUSPENDED_ON"],
        })

    # --- customer_master: 10% of live 25,001 rows ----------------------------
    # Live shape: TENANT_ID essentially never resolves (1/25001), CSV columns
    # RELATED_ACCT_IDS (max 4) / PROMO_CODES_CSV (max 2) populated.
    nCustomers = round(measured["customer_master_rows"] * HORROR_SCALE)
    customers = []
    seqNo = 700000
    resolvingTenant = tenants[-1]  # the one customer whose tenant_id resolves
    for n in range(nCustomers):
        seqNo += 1
        cid = fx.newId(0x20, "CUSTOMER_MASTER")
        customers.append(cid)
        company = "%s %s" % (rng.choice(FIRST), rng.choice(SECOND))
        signup = base + timedelta(days=rng.randint(0, 400) - 200)
        related = rng.sample(customers[:-1], k=min(len(customers) - 1,
                                                   rng.randint(1, 4))) \
            if len(customers) > 1 else []
        promos = rng.sample(PROMO_CODES, k=rng.randint(0, 2))
        fx.add("CUSTOMER_MASTER", {
            "CUST_ID": cid, "CUST_SEQ_NO": seqNo,
            "TENANT_ID": resolvingTenant if n == 0 else fx.ghostTenantId(n),
            "CUST_NO": "C%07d" % seqNo, "CUST_NAME": company,
            "CUST_NAME_UPPER": company.upper(),
            "LEGAL_NAME": company + " LLC",
            "DBA_NAME": company if rng.random() < 0.2 else None,
            "ADDR_LINE_1": "%d %s Street" % (rng.randint(1, 9999), rng.choice(FIRST)),
            "CITY": rng.choice(["Springfield", "Portland", "Austin", "Denver"]),
            "STATE_CD": rng.choice(STATES),
            "ZIP": "%05d" % rng.randint(10000, 99999),
            "COUNTRY_CD": "US",
            "PHONE1": "217-555-%04d" % rng.randint(0, 9999),
            "PHONE1_TYPE_CD": 1,  # live: exactly one distinct value
            "EMAIL_1": "contact%06d@example.com" % seqNo,
            "SIGNUP_DT": oracleDateString(signup),
            "LAST_ACTIVITY_DT": oracleDateString(
                signup + timedelta(days=rng.randint(1, 200))),
            "STATUS_CD": 1, "SUB_STATUS_CD": 1,
            "CUST_TYPE_CD": rng.choice([1, 2]), "SEGMENT_CD": rng.choice([1, 2, 3]),
            "REGION_CD": rng.choice([1, 2, 3, 4]),
            "TAX_EXEMPT_YN": "Y" if rng.random() < 0.043 else "N",
            "CREDIT_HOLD_YN": "Y" if rng.random() < 0.03 else "N",
            "DUNNING_EXEMPT_YN": "N",
            "VIP_YN": "Y" if rng.random() < 0.05 else "N",
            "CUR_BAL_AMT": round(rng.uniform(0, 5000), 2),
            "PAST_DUE_AMT": round(rng.uniform(0, 500), 2),
            "YTD_BILLED_AMT": round(rng.uniform(100, 20000), 2),
            "LTD_BILLED_AMT": round(rng.uniform(1000, 90000), 2),
            "YTD_PAID_AMT": round(rng.uniform(100, 20000), 2),
            "CREDIT_LIMIT_AMT": round(rng.choice([2500, 5000, 10000]), 2),
            "RELATED_ACCT_IDS": ",".join(related) if related else None,
            "PROMO_CODES_CSV": ",".join(promos) if promos else None,
            "CONVERSION_BATCH_NO": None,
            "CREATED_BY": "FIXTURE",
            "CREATED_DT": signup.date(),
            "UPDATED_BY": "FIXTURE",
            "UPDATED_DT": (signup + timedelta(days=rng.randint(1, 200))).date(),
        })

    # --- customer_master_hist: empty in live; token copies --------------------
    for i in range(CUSTOMER_MASTER_HIST_ROWS):
        src = rng.choice(fx.rows["CUSTOMER_MASTER"])
        row = {"HIST_ID": 600000 + i,
               "HIST_DT": oracleDateString(base + timedelta(days=rng.randint(0, 120)))
                          + " %02d:%02d:%02d" % (rng.randint(0, 23), rng.randint(0, 59),
                                                 rng.randint(0, 59)),
               "HIST_OP": rng.choice(["UPD", "DEL"])}
        for k, v in src.items():
            row[k] = v
        fx.add("CUSTOMER_MASTER_HIST", row)

    # --- entity_attr_value: 10% of live 8,337; max 4 attrs/entity, 8 attrs ---
    nEav = round(measured["eav_rows"] * HORROR_SCALE)
    eavId = 99010000000000
    entityAttrs = {}
    eavTargets = [("CUSTOMER", c) for c in customers[::3]] + [
        ("TENANT", t) for t in tenants[::4]]
    produced = 0
    for etype, eid in eavTargets:
        if produced >= nEav:
            break
        nAttrs = min(4, max(1, round(rng.triangular(1, 4, 2))))
        entityAttrs[eid] = nAttrs
        for _ in range(nAttrs):
            aname, strVals, atype = rng.choice(EAV_ATTRS)
            if atype == "STR":
                val = rng.choice(strVals)
            elif atype == "NUM":
                val = str(rng.randint(1, 50))
            else:
                val = oracleDateString(base + timedelta(days=rng.randint(30, 400)))
            if rng.random() < 0.05:
                val = None  # nullable attr_value
            eavId += rng.randint(1, 7)
            fx.add("ENTITY_ATTR_VALUE", {
                "EAV_ID": eavId, "ENTITY_TYPE": etype, "ENTITY_ID": eid,
                "ATTR_NAME": aname, "ATTR_VALUE": val, "ATTR_TYPE": atype,
                "CREATED_DT": oracleDateString(
                    base + timedelta(days=rng.randint(0, 120))),
            })
            produced += 1

    # --- invoice_header / invoice_line: 10% of live, exactly 8 lines/header ---
    nHeaders = round(measured["invoice_header_rows"] * HORROR_SCALE)
    nOrphanLines = max(1, round(nHeaders * LINES_PER_HEADER * ORPHAN_LINE_RATE))
    orphanLineIds = set()
    totalLines = nHeaders * LINES_PER_HEADER
    while len(orphanLineIds) < nOrphanLines:
        orphanLineIds.add(rng.randrange(totalLines))
    lineSeq = 0
    for i in range(nHeaders):
        hid = fx.newId(0x21, "INVOICE_HEADER")
        invNo = "INV-2026-%05d" % (10000 + i)
        cust = rng.choice(customers)
        custRow = next(r for r in fx.rows["CUSTOMER_MASTER"] if r["CUST_ID"] == cust)
        invDt = base + timedelta(days=rng.randint(0, 120))
        fx.add("INVOICE_HEADER", {
            "INVOICE_ID": hid, "INVOICE_NO": invNo,
            "CUST_ID": cust,
            "TENANT_ID": fx.ghostTenantId(1000000 + i),  # never resolves (live: 0%)
            "INVOICE_DT": oracleDateString(invDt),
            "DUE_DT": oracleDateString(invDt + timedelta(days=30)),
            "STATUS_CD": rng.choice([10, 20, 30, 40]),
            "TOTAL_AMT": round(rng.uniform(50, 8000), 2),
            "BATCH_NO": rng.randint(1, 12),
        })
        for ln in range(1, LINES_PER_HEADER + 1):
            qty = round(rng.uniform(1, 100), 3)
            price = round(rng.uniform(0.5, 500), 4)
            orphan = lineSeq in orphanLineIds
            lineSeq += 1
            fx.add("INVOICE_LINE", {
                "LINE_ID": fx.newId(0x22, "INVOICE_LINE"),
                "INVOICE_NO": invNo,
                "INVOICE_ID": fx.newId(0x23, "ORPHAN") if orphan else hid,
                "CUST_ID": cust, "CUST_NO": custRow["CUST_NO"],
                "CUST_NAME": custRow["CUST_NAME"],
                "TENANT_ID": fx.ghostTenantId(2000000 + i),
                "LINE_NO": ln, "LINE_TYPE_CD": rng.choice([1, 2, 3]),
                "ITEM_DESC": "synthetic item %d" % ln,
                "QTY": qty, "UNIT_PRICE": price,
                "AMOUNT": round(qty * price, 2),
                "TAX_AMT": round(qty * price * 0.07, 2),
                "INVOICE_DT": oracleDateString(invDt),
                "SERVICE_PERIOD": "%02d/%02d" % (rng.randint(1, 12), 26),
                "POSTED_YN": rng.choice(["Y", "Y", "N"]),
                "GL_ACCT_CSV": ",".join("GL%04d" % rng.randint(1000, 9999)
                                        for _ in range(rng.randint(1, 3))),
                "BATCH_NO": rng.randint(1, 12),
                "SRC_SYSTEM": rng.choice(["SAP", "SFDC", "MANUAL"]),
            })

    return outlierTenant, measured


# ---------------------------------------------------------------------------
# SQL rendering
# ---------------------------------------------------------------------------
def sqlLiteral(v, meta):
    if v is None:
        return "NULL"
    t = meta["type"]
    if t == "NUMBER":
        if isinstance(v, float):
            s = ("%.10f" % v).rstrip("0").rstrip(".")
            return s
        return str(v)
    if t == "DATE":
        return "DATE '%s'" % v.isoformat()
    if t in ("TIMESTAMP",):
        return "TIMESTAMP '%s'" % v.strftime("%Y-%m-%d %H:%M:%S.%f")
    # CHAR/VARCHAR2
    return "'%s'" % str(v).replace("'", "''")


# Emit order: parents before children. census.tables is alphabetical, which
# breaks FK ordering (SUBSCRIPTIONS sorts before TENANTS).
TABLE_ORDER = [
    "FIXTURE_META", "CODES", "TENANTS", "PLANS", "SUBSCRIPTIONS", "RATING_PERIODS",
    "RATING_RESULTS", "INVOICES", "INVOICE_LINES", "CREDIT_NOTES",
    "DUNNING_ATTEMPTS", "NOTIFICATIONS", "USAGE_EVENTS", "BILLING_AUDIT_LOG",
    "SUBSCRIPTIONS_HIST", "CUSTOMER_MASTER", "CUSTOMER_MASTER_HIST",
    "ENTITY_ATTR_VALUE", "INVOICE_HEADER", "INVOICE_LINE",
]


def renderSql(fx):
    lines = [
        "-- GENERATED by .migration/fixtures/generate_fixture.py (RNG seed %d)." % RNG_SEED,
        "-- Synthetic fixture for the Oracle fixture container, sized from the live",
        "-- data profile; regenerating with the same committed inputs reproduces this",
        "-- file byte-for-byte. Do not edit.",
        "-- Runs after the schema's 01-04 scripts in the fixture DDL dir (name order).",
        "WHENEVER SQLERROR EXIT SQL.SQLCODE",
        "",
    ]
    assert set(TABLE_ORDER) == set(fx.rows), "TABLE_ORDER missing tables"
    for table in TABLE_ORDER:
        rows = fx.rows[table]
        if not rows:
            continue
        lines.append("-- %s: %d synthetic rows" % (table, len(rows)))
        meta = fx.colmeta[table]
        for row in rows:
            cols = list(row.keys())
            vals = [sqlLiteral(row[c], meta[c]) for c in cols]
            lines.append("INSERT INTO %s (%s) VALUES (%s);"
                         % (table.lower(), ", ".join(c.lower() for c in cols),
                            ", ".join(vals)))
        lines.append("")
    lines.append("COMMIT;")
    lines.append("EXIT;")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Self-check: fail loudly instead of shipping a broken fixture
# ---------------------------------------------------------------------------
def validate(fx, census):
    errors = []

    # precision/length limits from the census
    for table, rows in fx.rows.items():
        meta = fx.colmeta[table]
        for row in rows:
            for col, val in row.items():
                m = meta[col]
                if val is None:
                    if not m["nullable"]:
                        errors.append("%s.%s NULL but NOT NULL" % (table, col))
                    continue
                if m["type"] in ("VARCHAR2", "CHAR") and len(str(val)) > m["length"]:
                    errors.append("%s.%s len %d > %d" % (table, col, len(str(val)),
                                                         m["length"]))
                if m["type"] == "NUMBER" and m["precision"]:
                    if isinstance(val, float):
                        s = ("%.10f" % val).rstrip("0").rstrip(".")
                    else:
                        s = str(val)
                    s = s.replace("-", "").replace(".", "")
                    if len(s) > m["precision"]:
                        errors.append("%s.%s precision %d > %d"
                                      % (table, col, len(s), m["precision"]))

    # PK uniqueness
    for table, meta in census["tables"].items():
        pk = meta["primary_key"]
        if not pk:
            continue
        seen = set()
        for row in fx.rows[table]:
            key = tuple(row[c] for c in pk)
            if key in seen:
                errors.append("%s duplicate pk %s" % (table, key))
            seen.add(key)

    # synthetic ids never collide with static seed ids
    staticIds = set(STATIC_TENANT_IDS) | set(STATIC_PLAN_IDS)
    for table in fx.rows:
        for row in fx.rows[table]:
            for col, val in row.items():
                if isinstance(val, str) and val in staticIds and col.endswith("_ID") \
                        and col != "TENANT_ID" and col != "PLAN_ID":
                    errors.append("%s.%s collides with static id %s" % (table, col, val))

    staticTenantSet = set(STATIC_TENANT_IDS)
    staticPlanSet = set(STATIC_PLAN_IDS)
    synth = {t: fx.rows[t] for t in fx.rows}
    ids = {}
    for table, keycol in [("TENANTS", "ID"), ("PLANS", "ID"),
                          ("SUBSCRIPTIONS", "ID"), ("CUSTOMER_MASTER", "CUST_ID")]:
        ids[table] = {r[keycol] for r in synth[table]}
    ids["TENANTS"] |= staticTenantSet
    ids["PLANS"] |= staticPlanSet
    ghostPrefix = "ffee0000-"

    # core FK integrity (children resolve to real parents)
    fks = [
        ("SUBSCRIPTIONS", "TENANT_ID", "TENANTS"), ("SUBSCRIPTIONS", "PLAN_ID", "PLANS"),
        ("USAGE_EVENTS", "TENANT_ID", "TENANTS"),
    ]
    for table, col, parent in fks:
        for row in synth[table]:
            v = row[col]
            if v is not None and v not in ids[parent]:
                errors.append("%s.%s=%s missing parent in %s" % (table, col, v, parent))

    # horror-table link semantics, by design (mirrors the live profile):
    # CUST_ID always resolves; TENANT_ID never resolves except the one
    # documented customer; a bounded count of orphan INVOICE_IDs on lines.
    custIds = ids["CUSTOMER_MASTER"]
    hdrIds = {r["INVOICE_ID"] for r in synth["INVOICE_HEADER"]}
    resolvingCustomer = synth["CUSTOMER_MASTER"][0]["CUST_ID"]
    orphans = 0
    for row in synth["INVOICE_HEADER"] + synth["INVOICE_LINE"]:
        if row["CUST_ID"] not in custIds:
            errors.append("horror row with unresolved CUST_ID %s" % row["CUST_ID"])
        t = row.get("TENANT_ID")
        if t is not None and not t.startswith(ghostPrefix) and t not in ids["TENANTS"]:
            errors.append("unexpected TENANT_ID %s" % t)
    for row in synth["CUSTOMER_MASTER"]:
        t = row["TENANT_ID"]
        if t is not None and not t.startswith(ghostPrefix) and t not in ids["TENANTS"]:
            errors.append("customer TENANT_ID neither ghost nor real: %s" % t)
    for row in synth["INVOICE_LINE"]:
        if row["INVOICE_ID"] not in hdrIds:
            orphans += 1
    if orphans == 0 or orphans > len(synth["INVOICE_LINE"]) * 0.001:
        errors.append("orphan INVOICE_ID count %d outside designed rate" % orphans)

    # EAV entity references resolve
    tenantIds = ids["TENANTS"]
    for row in synth["ENTITY_ATTR_VALUE"]:
        tgt = custIds if row["ENTITY_TYPE"] == "CUSTOMER" else tenantIds
        if row["ENTITY_ID"] not in tgt:
            errors.append("EAV %s %s unresolved" % (row["ENTITY_TYPE"], row["ENTITY_ID"]))

    # trigger rules the fixture must not trip
    for row in synth["USAGE_EVENTS"]:
        if row["UNITS"] <= 0 or row["KIND_CD"] not in (1, 2, 3):
            errors.append("USAGE_EVENTS violates trigger rule: %s" % row)

    # unique constraints beyond the PK
    def uniqueCheck(table, cols):
        seen = set()
        for row in synth[table]:
            key = tuple(row[c] for c in cols)
            if key in seen:
                errors.append("%s duplicate unique %s" % (table, key))
            seen.add(key)
    uniqueCheck("TENANTS", ["NAME"])

    if errors:
        raise SystemExit("fixture self-check failed:\n" + "\n".join(errors[:50]))


def sha256Of(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--spec", default=str(MIGRATION / "mapping_spec.json"),
                        help="mapping spec the fixture is built from "
                             "(its version lands in the manifest)")
    args = parser.parse_args()

    census = json.loads((MIGRATION / "census.json").read_text())
    spec = json.loads(Path(args.spec).read_text())
    profile = json.loads((MIGRATION / "data_profile.json").read_text())
    ap = json.loads((MIGRATION / "access_patterns.json").read_text())

    if profile.get("origin") != "live":
        raise SystemExit("data_profile.json is not a live profile "
                         "(origin=%r); refuse to size the fixture" % profile.get("origin"))

    confirmed = [p for p in ap["patterns"] if p.get("confirmed")]
    freq = {}
    for p in confirmed:
        freq[p["frequency"]] = freq.get(p["frequency"], 0) + 1

    fx = Fixture(census, spec)
    outlierTenant, measured = build(fx, profile)
    validate(fx, census)

    SEED_PATH.parent.mkdir(parents=True, exist_ok=True)
    SEED_PATH.write_text(renderSql(fx))

    censusSeedRows = census.get("seed_rows") or {}
    seedRows = {
        table: STATIC_SEED_ROWS.get(table, 0) for table in census["tables"]
    }
    rowCounts = {}
    synthCounts = {}
    for table in census["tables"]:
        synthCounts[table] = len(fx.rows[table])
        rowCounts[table] = seedRows.get(table, 0) + synthCounts[table]

    fanout = sorted(
        sum(1 for r in fx.rows["USAGE_EVENTS"] if r["TENANT_ID"] == t)
        for t in STATIC_TENANT_IDS + [r["ID"] for r in fx.rows["TENANTS"]]
    )
    n = len(fanout)
    manifest = {
        "source": "oracle OW_BILLING — fully synthetic, sized from the live data profile (.migration/data_profile.json, as_of %s); no real source rows" % profile.get("as_of"),
        "method": "synthetic",
        "masked_columns": [],
        "produced_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "produced_by": ".migration/fixtures/generate_fixture.py (tp-run/mongodb-20261208T155825Z)",
        "row_counts": rowCounts,
        "spec_version": spec["version"],
        "pinned_inputs": {
            "spec_sha256": sha256Of(args.spec),
            "spec_path": str(Path(args.spec).relative_to(REPO_ROOT))
                if Path(args.spec).is_absolute() else args.spec,
            "census_sha256": sha256Of(MIGRATION / "census.json"),
            "data_profile_sha256": sha256Of(MIGRATION / "data_profile.json"),
            "data_profile_as_of": profile.get("as_of"),
        },
        "rng_seed": RNG_SEED,
        "artifacts": {
            "seed_script": ".migration/fixtures/oracle/90_synthetic_seed.sql",
            "compat_shim": ".migration/fixtures/oracle/00_fixture_meta_compat.sql",
            "generator": ".migration/fixtures/generate_fixture.py",
        },
        "sizing": {
            "measured_live": measured,
            "horror_scale": HORROR_SCALE,
            "synthetic_rows": synthCounts,
            "static_seed_rows": seedRows,
            "census_seed_rows_raw": censusSeedRows,
            "static_seed_rows_note": "static seed rows measured against the rehearsed fixture DB (census.seed_rows is empty since the census moved to live_catalog mode); includes the fixture_meta marker row 04_upgrade_static.sql MERGEs and 04_upgrade's three guarded usage-event inserts that do land",
            "usage_events_per_tenant": {
                "p50": fanout[n // 2], "p99": fanout[int(n * 0.99) - 1],
                "max": fanout[-1],
            },
            "deviations_from_live": [
                "outlier parent tenant %s with %d usage events (live max is 25; the s2.4 step requires one outlier parent)" % (outlierTenant, OUTLIER_USAGE_EVENTS),
                "history/audit tables are empty in live; fixture keeps token rows (%d subscriptions_hist, %d customer_master_hist, %d audit) so the history_copy load path and NULL handling are testable" % (SUBSCRIPTIONS_HIST_ROWS, CUSTOMER_MASTER_HIST_ROWS, AUDIT_LOG_ROWS),
            ],
            "access_patterns_confirmed": freq,
        },
        "outlier_parent": {
            "tenant_id": outlierTenant,
            "usage_events": OUTLIER_USAGE_EVENTS,
            "why": "s2.4 requires one outlier parent; live fan-out max is 25, so 10x keeps embed/document-size decisions honest without fiction",
        },
        "usage": "fixture DDL dir = services/legacy-billing/db/oracle/schema/*.sql + oracle/00_fixture_meta_compat.sql + oracle/90_synthetic_seed.sql; mount as ORACLE_DDL_DIR for the plugin's docker-compose.local.yml oracle profile; ready when mmp_fixture_meta.scripts_failed = 0",
        "rebuild": "re-run `python3 .migration/fixtures/generate_fixture.py --spec .migration/mapping_spec.json` at the next signed spec version; sizing derives from .migration/data_profile.json",
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n")

    total = sum(synthCounts.values())
    print("wrote %s (%d synthetic rows across %d tables)"
          % (SEED_PATH, total, len(synthCounts)))
    print("wrote %s (spec_version=%s, spec_sha256=%s)"
          % (MANIFEST_PATH, spec["version"], sha256Of(args.spec)[:12]))
    print("outlier tenant %s: %d usage events" % (outlierTenant, OUTLIER_USAGE_EVENTS))
    print("usage fan-out p50/p99/max: %d/%d/%d"
          % (fanout[n // 2], fanout[int(n * 0.99) - 1], fanout[-1]))
    print("measured live: %s" % json.dumps(measured))


if __name__ == "__main__":
    sys.exit(main())
