#!/usr/bin/env python3
"""Provisional synthetic fixture generator for the Oracle -> MongoDB Atlas migration.

Builds the fixture seed script + manifest under .migration/fixtures/ from the
committed contracts on the run branch:

  - .migration/census.json          (DDL census: tables, columns, static seed_rows)
  - .migration/mapping_spec.json    (spec_version the fixture is built from)
  - .migration/access_patterns.json (confirmed hot/warm/cold workload shape)

The live data profile is blocked on Oracle ingress, so fan-out sizes are
PROVISIONAL: derived from census seed_rows cardinalities scaled up so the
confirmed hot/warm access patterns are exercised, plus one outlier parent
(a tenant with OUTLIER_USAGE_EVENTS usage events) to keep the embed_unbounded
decision honest. Once the live profile lands and the spec is signed at a new
spec_version, rebuild = re-run this script:

    python3 .migration/fixtures/generate_fixture.py

Deterministic: fixed RNG seed, fixed generation order. Same inputs -> byte-
identical seed script (the manifest's produced_at timestamp excepted).

Outputs:
  .migration/fixtures/oracle/90_synthetic_seed.sql  (INSERTs; sorts after the
      schema's 01-04 scripts, so a fixture DDL dir = schema dir + this file)
  .migration/fixtures/manifest.json                 (wave-preflight fixture
      manifest contract: source/method/masked_columns/produced_at/produced_by/
      row_counts/spec_version)

Seed script usage (local rehearsal estate, plugin skills/schema-modeling):
    mkdir -p /tmp/fixture-ddl && cp services/legacy-billing/db/oracle/schema/*.sql /tmp/fixture-ddl/
    cp .migration/fixtures/oracle/00_fixture_meta_compat.sql .migration/fixtures/oracle/90_synthetic_seed.sql /tmp/fixture-ddl/
    cd <plugin checkout> && ORACLE_FIXTURE_PWD=<local-only pwd> ORACLE_DDL_DIR=/tmp/fixture-ddl \
      docker compose -f skills/schema-modeling/docker-compose.local.yml --profile oracle up -d
Fixture is ready when mmp_fixture_meta.scripts_failed = 0.

Self-check: generation always validates PK uniqueness, FK integrity (against
static + synthetic rows), unique constraints, trigger rules (usage units > 0,
known kind codes), and VARCHAR2/NUMBER length/precision limits from the census,
and fails loudly rather than emitting a broken fixture.
"""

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
# Provisional sizing model.
#
# Census seed_rows are the only measured cardinalities available while the live
# data profile is blocked; they are the baseline the synthetic rows complement.
# Fan-out targets scale the static shape up so confirmed hot/warm patterns have
# data to chew on, with one outlier parent for the embed_unbounded questions.
# Revisit every constant here when the live profile lands.
# ---------------------------------------------------------------------------
NUM_SYNTH_TENANTS = 12          # static seed has 11 tenants
OUTLIER_TENANT_INDEX = 0        # first synthetic tenant is the outlier parent
OUTLIER_USAGE_EVENTS = 2500     # fan-out max; p50 target ~40, heavy tenants 150-250
NUM_HEAVY_TENANTS = 2           # p99-ish tenants, non-outlier
USAGE_MIN, USAGE_MAX = 20, 60   # normal per-tenant usage event count
HEAVY_MIN, HEAVY_MAX = 150, 250
SUBS_PER_TENANT = (1, 3)
PERIODS_PER_TENANT = 3          # monthly rating periods 2025-12 .. 2026-02
INVOICE_LINES_PER_INVOICE = (1, 6)
OUTLIER_INVOICE_LINES = 150     # biggest invoice of the outlier tenant
CREDIT_NOTES_PER_TENANT = (0, 2)
DUNNING_PER_OVERDUE_INVOICE = (1, 3)
NOTIFICATIONS_PER_TENANT = (1, 4)
AUDIT_LOG_ROWS = 250
SUBSCRIPTIONS_HIST_ROWS = 30
CUSTOMERS_PER_TENANT = 4
CUSTOMER_MASTER_HIST_ROWS = 15
EAV_ATTRS_PER_CUSTOMER = (2, 3)
INVOICE_HEADER_ROWS = 40        # horror tables are cold-only in the scan
INVOICE_LINES_PER_HEADER = (2, 5)

# Static seed ids (committed 03_seed_static.sql / 04_upgrade_static.sql).
# Synthetic ids never collide: they use the 'ff' high byte; static ids use
# 0x0..0xa high bytes, and static EAV ids are numeric 99000000000001..8.
STATIC_TENANT_IDS = (
    [f"00000000-0000-0000-0000-00000000000{i}" for i in range(1, 10)]
    + ["a0000000-0000-0000-0000-000000000001"]
)
STATIC_PLAN_IDS = [f"10000000-0000-0000-0000-00000000000{i}" for i in range(1, 4)]

# Actual static seed row counts. census.seed_rows counts INSERT statements
# statically, which double-counts 04_upgrade_static.sql: every insert there is
# a NOT EXISTS-guarded re-insert of a row 03_seed_static.sql already inserts,
# so it never lands. The deltas below are those guards; the adjusted numbers
# were measured against the rehearsed fixture database (2026-12-08). Re-verify
# if the schema scripts change (census_inputs sha in mapping_spec.json).
STATIC_SEED_GUARDED_DUPS = {
    "TENANTS": 1, "SUBSCRIPTIONS": 1, "USAGE_EVENTS": 3, "INVOICES": 1,
    "INVOICE_LINES": 2, "CUSTOMER_MASTER": 1, "ENTITY_ATTR_VALUE": 4,
}

STATUS = {
    "tenant": [10, 10, 10, 20],          # mostly active, some suspended
    "sub": [10, 10, 10, 20, 30],         # active / suspended / cancelled
    "invoice": [20, 30, 30, 40, 10],     # issued/paid/overdue/draft
    "dunning": [10, 20, 20, 30],
    "usage_kind": [1, 1, 1, 2, 2, 3],    # api-heavy, per hot read shape
    "notif_kind": [1, 2, 3],
}

FIRST = ["Acme", "Brindle", "Cobalt", "Drift", "Ember", "Fable", "Gannet",
         "Harbor", "Incline", "Juniper", "Kestrel", "Lumen", "Marrow", "Nimbus"]
SECOND = ["Analytics", "Logistics", "Media", "Health", "Retail", "Energy",
          "Foods", "Travel", "Finance", "Robotics", "Games", "Cloud"]
STATES = ["IL", "CA", "NY", "TX", "WA", "CO", "MA", "OR"]
MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP",
          "OCT", "NOV", "DEC"]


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

    def add(self, table, row):
        self.rows[table].append(row)
        return row


def build(fx):
    rng = fx.rng
    base = datetime(2025, 12, 1)  # fixture time anchor, aligned with static seed

    # --- tenants -----------------------------------------------------------
    tenants = []
    for i in range(NUM_SYNTH_TENANTS):
        name = "%s %s" % (FIRST[i % len(FIRST)], SECOND[i % len(SECOND)])
        tid = fx.newId(0x10, "TENANTS")
        tenants.append(tid)
        fx.add("TENANTS", {
            "ID": tid, "NAME": name,
            "TAX_EXEMPT_YN": "Y" if rng.random() < 0.15 else "N",
            "STATUS_CD": rng.choice(STATUS["tenant"]),
        })
    allTenants = STATIC_TENANT_IDS + tenants
    outlierTenant = tenants[OUTLIER_TENANT_INDEX]
    heavyTenants = set(rng.sample([t for t in tenants if t != outlierTenant],
                                  NUM_HEAVY_TENANTS))

    # --- per-tenant fan-out --------------------------------------------------
    subsByTenant, periodsByTenant = {}, {}
    invoicesByTenant = {}
    for tid in allTenants:
        # subscriptions
        nSubs = rng.randint(*SUBS_PER_TENANT)
        subs = []
        for _ in range(nSubs):
            sid = fx.newId(0x11, "SUBSCRIPTIONS")
            status = rng.choice(STATUS["sub"])
            starts = base + timedelta(days=rng.randint(0, 45))
            ends, suspended = None, None
            if status == 30:
                ends = starts + timedelta(days=rng.randint(60, 300))
            elif status == 20:
                suspended = starts + timedelta(days=rng.randint(30, 120))
            fx.add("SUBSCRIPTIONS", {
                "ID": sid, "TENANT_ID": tid, "PLAN_ID": rng.choice(STATIC_PLAN_IDS),
                "STARTS_ON": starts.date(), "ENDS_ON": ends.date() if ends else None,
                "STATUS_CD": status,
                "SUSPENDED_ON": suspended.date() if suspended else None,
            })
            subs.append(sid)
        subsByTenant[tid] = subs

        # rating periods: three consecutive monthly periods, unique per tenant.
        # Static seed already owns 2025-11/2025-12/2026-01 for tenant 1, so
        # synthetic periods start 2026-03 to respect UNIQUE(tenant_id, period_start).
        periods = []
        for m in range(PERIODS_PER_TENANT):
            pid = fx.newId(0x12, "RATING_PERIODS")
            pstart = datetime(2026, 3 + m, 1)
            pend = datetime(2026, 3 + m, 28)
            fx.add("RATING_PERIODS", {
                "ID": pid, "TENANT_ID": tid,
                "PERIOD_START": pstart.date(), "PERIOD_END": pend.date(),
            })
            periods.append((pid, pend))
        periodsByTenant[tid] = [pid for pid, _ in periods]

        # rating results: one per (period, subscription), mirroring static shape
        for pid, pend in periods:
            for sid in subs:
                used = rng.randint(0, 2500)
                quota = rng.choice([100, 500, 2000])
                rollover = rng.randint(0, 100)
                billable = max(0, used - quota - rollover)
                fx.add("RATING_RESULTS", {
                    "ID": fx.newId(0x13, "RATING_RESULTS"),
                    "PERIOD_ID": pid, "SUBSCRIPTION_ID": sid,
                    "USED_UNITS": used, "QUOTA_UNITS": quota,
                    "ROLLOVER_UNITS": rollover, "BILLABLE_UNITS": billable,
                    "OVERAGE_AMOUNT": round(billable * rng.choice([0.02, 0.035, 0.055]), 2),
                    "CREATED_AT": pend + timedelta(hours=rng.randint(0, 23),
                                                   microseconds=rng.randint(0, 999999)),
                })

        # invoices: one per period, statuses mixed
        invs = []
        for pid, _ in periods:
            iid = fx.newId(0x14, "INVOICES")
            subtotal = round(rng.uniform(20, 2500), 2)
            tax = round(subtotal * rng.uniform(0.0, 0.09), 2)
            fx.add("INVOICES", {
                "ID": iid, "TENANT_ID": tid, "PERIOD_ID": pid,
                "ISSUED_AT": datetime(2026, 1, 1) + timedelta(
                    days=rng.randint(0, 90), seconds=rng.randint(0, 86399),
                    microseconds=rng.choice([0, rng.randint(1, 999999)])),
                "SUBTOTAL": subtotal, "TAX": tax,
                "TOTAL": round(subtotal + tax, 2),
                "STATUS_CD": rng.choice(STATUS["invoice"]),
            })
            invs.append(iid)
        invoicesByTenant[tid] = invs

        # invoice lines (embed: invoices.lines)
        for j, iid in enumerate(invs):
            if tid == outlierTenant and j == len(invs) - 1:
                nLines = OUTLIER_INVOICE_LINES
            else:
                nLines = rng.randint(*INVOICE_LINES_PER_INVOICE)
            for ln in range(1, nLines + 1):
                ltype = rng.choice(["plan", "usage", "credit", "fee"])
                fx.add("INVOICE_LINES", {
                    "ID": fx.newId(0x15, "INVOICE_LINES"),
                    "INVOICE_ID": iid, "LINE_NO": ln, "LINE_TYPE": ltype,
                    "DESCRIPTION": "%s charge L%04d" % (ltype, ln),
                    "AMOUNT": round(rng.uniform(1, 900), 2),
                })

        # credit notes (embed: tenants.creditNotes)
        for _ in range(rng.randint(*CREDIT_NOTES_PER_TENANT)):
            amt = round(rng.uniform(5, 500), 2)
            remaining = round(amt * rng.choice([1.0, 1.0, 0.5, 0.0]), 2)
            fx.add("CREDIT_NOTES", {
                "ID": fx.newId(0x16, "CREDIT_NOTES"), "TENANT_ID": tid,
                "ISSUED_ON": (base + timedelta(days=rng.randint(0, 100))).date(),
                "AMOUNT": amt, "REMAINING_AMOUNT": remaining,
            })

        # dunning attempts only on overdue invoices (embed: invoices.dunningAttempts)
        for iid in invs:
            inv = [r for r in fx.rows["INVOICES"] if r["ID"] == iid][0]
            if inv["STATUS_CD"] != 40:
                continue
            for attempt in range(1, rng.randint(*DUNNING_PER_OVERDUE_INVOICE) + 1):
                fx.add("DUNNING_ATTEMPTS", {
                    "ID": fx.newId(0x17, "DUNNING_ATTEMPTS"),
                    "TENANT_ID": tid, "INVOICE_ID": iid, "ATTEMPT_NO": attempt,
                    "SCHEDULED_FOR": (datetime(2026, 2, 10)
                                      + timedelta(days=rng.randint(0, 40))).date(),
                    "STATUS_CD": rng.choice(STATUS["dunning"]),
                })

        # notifications, unique (tenant, kind, sent_at)
        sentAt = datetime(2026, 1, 5)
        for k in range(rng.randint(*NOTIFICATIONS_PER_TENANT)):
            sentAt += timedelta(hours=rng.randint(1, 96))
            fx.add("NOTIFICATIONS", {
                "ID": fx.newId(0x18, "NOTIFICATIONS"), "TENANT_ID": tid,
                "KIND_CD": STATUS["notif_kind"][k % len(STATUS["notif_kind"])],
                "SENT_AT": sentAt,
            })

        # usage events (embed: tenants.usageEvents) — fan-out core
        if tid == outlierTenant:
            nEvents = OUTLIER_USAGE_EVENTS
        elif tid in heavyTenants:
            nEvents = rng.randint(HEAVY_MIN, HEAVY_MAX)
        elif tid in tenants:
            nEvents = rng.randint(USAGE_MIN, USAGE_MAX)
        else:
            nEvents = rng.randint(USAGE_MIN, USAGE_MAX)  # static tenants get normal volume
        for _ in range(nEvents):
            fx.add("USAGE_EVENTS", {
                "ID": fx.newId(0x19, "USAGE_EVENTS"), "TENANT_ID": tid,
                "OCCURRED_AT": base + timedelta(
                    days=rng.randint(0, 120), seconds=rng.randint(0, 86399),
                    microseconds=rng.choice([0, rng.randint(1, 999999)])),
                "UNITS": rng.randint(1, 5000),
                "KIND_CD": rng.choice(STATUS["usage_kind"]),
            })

    # --- audit log: sequence identity, nullable module/message --------------
    for i in range(AUDIT_LOG_ROWS):
        fx.add("BILLING_AUDIT_LOG", {
            "LOG_ID": 100000 + i,
            "LOGGED_AT": (base + timedelta(minutes=rng.randint(0, 170000))).date(),
            "MODULE": None if rng.random() < 0.10 else rng.choice(
                ["pkg_rating", "pkg_plans", "job_month_end", "api"]),
            "MESSAGE": None if rng.random() < 0.15 else
                "synthetic audit message %d" % i,
        })

    # --- subscriptions_hist: trigger-style full-row copies -------------------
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
            "ENDS_ON": src["ENDS_ON"], "STATUS_CD": rng.choice(STATUS["sub"]),
            "SUSPENDED_ON": src["SUSPENDED_ON"],
        })

    # --- customer_master: wide horror table, core subset populated -----------
    customers = []
    seqNo = 700000
    for tid in allTenants:
        for _ in range(CUSTOMERS_PER_TENANT):
            seqNo += 1
            cid = fx.newId(0x20, "CUSTOMER_MASTER")
            customers.append(cid)
            company = "%s %s" % (rng.choice(FIRST), rng.choice(SECOND))
            signup = base + timedelta(days=rng.randint(0, 400) - 200)
            fx.add("CUSTOMER_MASTER", {
                "CUST_ID": cid, "CUST_SEQ_NO": seqNo, "TENANT_ID": tid,
                "CUST_NO": "C%07d" % seqNo, "CUST_NAME": company,
                "LEGAL_NAME": company + " LLC",
                "ADDR_LINE_1": "%d %s Street" % (rng.randint(1, 9999), rng.choice(FIRST)),
                "CITY": rng.choice(["Springfield", "Portland", "Austin", "Denver"]),
                "STATE_CD": rng.choice(STATES),
                "ZIP": "%05d" % rng.randint(10000, 99999),
                "COUNTRY_CD": "US",
                "PHONE1": "217-555-%04d" % rng.randint(0, 9999),
                "PHONE1_TYPE_CD": rng.choice([1, 2]),
                "EMAIL_1": "contact%06d@example.com" % seqNo,
                "SIGNUP_DT": oracleDateString(signup),
                "LAST_ACTIVITY_DT": oracleDateString(
                    signup + timedelta(days=rng.randint(1, 200))),
                "STATUS_CD": 1, "SUB_STATUS_CD": 1,
                "CUST_TYPE_CD": rng.choice([1, 2]), "SEGMENT_CD": rng.choice([1, 2, 3]),
                "REGION_CD": rng.choice([1, 2, 3, 4]),
                "TAX_EXEMPT_YN": "Y" if rng.random() < 0.1 else "N",
                "CREDIT_HOLD_YN": "Y" if rng.random() < 0.05 else "N",
                "DUNNING_EXEMPT_YN": "N",
                "VIP_YN": "Y" if rng.random() < 0.05 else "N",
                "CUR_BAL_AMT": round(rng.uniform(0, 5000), 2),
                "PAST_DUE_AMT": round(rng.uniform(0, 500), 2),
                "YTD_BILLED_AMT": round(rng.uniform(100, 20000), 2),
                "LTD_BILLED_AMT": round(rng.uniform(1000, 90000), 2),
                "YTD_PAID_AMT": round(rng.uniform(100, 20000), 2),
                "CREDIT_LIMIT_AMT": round(rng.choice([2500, 5000, 10000]), 2),
                "CONVERSION_BATCH_NO": None,
                "CREATED_BY": "FIXTURE",
                "CREATED_DT": signup.date(),
                "UPDATED_BY": "FIXTURE",
                "UPDATED_DT": (signup + timedelta(days=rng.randint(1, 200))).date(),
            })

    # --- customer_master_hist ------------------------------------------------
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

    # --- entity_attr_value: EAV over customers and tenants -------------------
    eavId = 99010000000000
    attrPool = [
        ("PORTAL_THEME", ["dark", "light"], "STR"),
        ("LEGACY_TIER", ["priority", "standard"], "STR"),
        ("TAX_REGION_OVERRIDE", ["US-IL", "US-CA"], "STR"),
        ("SUPPORT_SEATS", None, "NUM"),
        ("RENEWAL_DT", None, "DATE"),
    ]
    eavTargets = [("CUSTOMER", c) for c in customers] + [
        ("TENANT", t) for t in tenants]
    for etype, eid in eavTargets:
        for _ in range(rng.randint(*EAV_ATTRS_PER_CUSTOMER)):
            aname, strVals, atype = rng.choice(attrPool)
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

    # --- invoice_header / invoice_line: cold parallel horror tables ----------
    for i in range(INVOICE_HEADER_ROWS):
        hid = fx.newId(0x21, "INVOICE_HEADER")
        invNo = "INV-2026-%05d" % (10000 + i)
        cust = rng.choice(customers)
        custRow = [r for r in fx.rows["CUSTOMER_MASTER"] if r["CUST_ID"] == cust][0]
        tid = custRow["TENANT_ID"]
        invDt = base + timedelta(days=rng.randint(0, 120))
        total = round(rng.uniform(50, 8000), 2)
        fx.add("INVOICE_HEADER", {
            "INVOICE_ID": hid, "INVOICE_NO": invNo,
            "CUST_ID": cust if rng.random() > 0.08 else None,   # some unattributed
            "TENANT_ID": tid if rng.random() > 0.08 else None,
            "INVOICE_DT": oracleDateString(invDt),
            "DUE_DT": oracleDateString(invDt + timedelta(days=30)),
            "STATUS_CD": rng.choice(STATUS["invoice"]),
            "TOTAL_AMT": total, "BATCH_NO": rng.randint(1, 12),
        })
        for ln in range(1, rng.randint(*INVOICE_LINES_PER_HEADER) + 1):
            qty = round(rng.uniform(1, 100), 3)
            price = round(rng.uniform(0.5, 500), 4)
            fx.add("INVOICE_LINE", {
                "LINE_ID": fx.newId(0x22, "INVOICE_LINE"),
                "INVOICE_NO": invNo, "INVOICE_ID": hid,
                "CUST_ID": cust, "CUST_NO": custRow["CUST_NO"],
                "CUST_NAME": custRow["CUST_NAME"], "TENANT_ID": tid,
                "LINE_NO": ln, "LINE_TYPE_CD": rng.choice([1, 2, 3]),
                "ITEM_DESC": "synthetic item %d" % ln,
                "QTY": qty, "UNIT_PRICE": price,
                "AMOUNT": round(qty * price, 2),
                "TAX_AMT": round(qty * price * 0.07, 2),
                "INVOICE_DT": oracleDateString(invDt),
                "SERVICE_PERIOD": "%02d/%02d" % (rng.randint(1, 12), 26),
                "POSTED_YN": rng.choice(["Y", "Y", "N"]),
                "GL_ACCTcsv": None,  # placeholder dropped below
                "BATCH_NO": rng.randint(1, 12),
                "SRC_SYSTEM": rng.choice(["SAP", "SFDC", "MANUAL"]),
            })
    # fix placeholder key name
    for r in fx.rows["INVOICE_LINE"]:
        r["GL_ACCT_CSV"] = r.pop("GL_ACCTcsv")

    return outlierTenant, heavyTenants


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


def renderSql(fx):
    lines = [
        "-- GENERATED by .migration/fixtures/generate_fixture.py (RNG seed %d)." % RNG_SEED,
        "-- Provisional synthetic fixture for the Oracle fixture container; regenerating",
        "-- with the same committed inputs reproduces this file byte-for-byte. Do not edit.",
        "-- Runs after the schema's 01-04 scripts in the fixture DDL dir (name order).",
        "WHENEVER SQLERROR EXIT SQL.SQLCODE",
        "",
    ]
    for table in fx.rows:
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
    seedRows = census["seed_rows"]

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

    # FK integrity (child FK -> existing parent id; parents may be static rows)
    staticTenantSet = set(STATIC_TENANT_IDS)
    staticPlanSet = set(STATIC_PLAN_IDS)
    synth = {t: fx.rows[t] for t in fx.rows}
    ids = {}
    for table, keycol in [("TENANTS", "ID"), ("PLANS", "ID"),
                          ("SUBSCRIPTIONS", "ID"), ("RATING_PERIODS", "ID"),
                          ("INVOICES", "ID"), ("CUSTOMER_MASTER", "CUST_ID")]:
        ids[table] = {r[keycol] for r in synth[table]}
    ids["TENANTS"] |= staticTenantSet
    ids["PLANS"] |= staticPlanSet

    fks = [
        ("SUBSCRIPTIONS", "TENANT_ID", "TENANTS"), ("SUBSCRIPTIONS", "PLAN_ID", "PLANS"),
        ("USAGE_EVENTS", "TENANT_ID", "TENANTS"),
        ("RATING_PERIODS", "TENANT_ID", "TENANTS"),
        ("RATING_RESULTS", "PERIOD_ID", "RATING_PERIODS"),
        ("RATING_RESULTS", "SUBSCRIPTION_ID", "SUBSCRIPTIONS"),
        ("INVOICES", "TENANT_ID", "TENANTS"), ("INVOICES", "PERIOD_ID", "RATING_PERIODS"),
        ("INVOICE_LINES", "INVOICE_ID", "INVOICES"),
        ("CREDIT_NOTES", "TENANT_ID", "TENANTS"),
        ("DUNNING_ATTEMPTS", "TENANT_ID", "TENANTS"),
        ("DUNNING_ATTEMPTS", "INVOICE_ID", "INVOICES"),
        ("NOTIFICATIONS", "TENANT_ID", "TENANTS"),
        ("CUSTOMER_MASTER", "TENANT_ID", "TENANTS"),
    ]
    for table, col, parent in fks:
        for row in synth[table]:
            v = row[col]
            if v is not None and v not in ids[parent]:
                errors.append("%s.%s=%s missing parent in %s" % (table, col, v, parent))

    # EAV entity references resolve
    custIds = ids["CUSTOMER_MASTER"]
    tenantIds = ids["TENANTS"]
    for row in synth["ENTITY_ATTR_VALUE"]:
        tgt = custIds if row["ENTITY_TYPE"] == "CUSTOMER" else tenantIds
        if row["ENTITY_ID"] not in tgt:
            errors.append("EAV %s %s unresolved" % (row["ENTITY_TYPE"], row["ENTITY_ID"]))

    # invoice_line rows join a generated header
    hdrNos = {r["INVOICE_NO"] for r in synth["INVOICE_HEADER"]}
    for row in synth["INVOICE_LINE"]:
        if row["INVOICE_NO"] not in hdrNos:
            errors.append("INVOICE_LINE invoice_no %s unresolved" % row["INVOICE_NO"])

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
    uniqueCheck("RATING_PERIODS", ["TENANT_ID", "PERIOD_START"])
    uniqueCheck("INVOICE_LINES", ["INVOICE_ID", "LINE_NO"])
    uniqueCheck("DUNNING_ATTEMPTS", ["INVOICE_ID", "ATTEMPT_NO"])
    uniqueCheck("NOTIFICATIONS", ["TENANT_ID", "KIND_CD", "SENT_AT"])
    uniqueCheck("TENANTS", ["NAME"])

    if errors:
        raise SystemExit("fixture self-check failed:\n" + "\n".join(errors[:50]))


def main():
    census = json.loads((MIGRATION / "census.json").read_text())
    spec = json.loads((MIGRATION / "mapping_spec.json").read_text())
    ap = json.loads((MIGRATION / "access_patterns.json").read_text())

    confirmed = [p for p in ap["patterns"] if p.get("confirmed")]
    freq = {}
    for p in confirmed:
        freq[p["frequency"]] = freq.get(p["frequency"], 0) + 1

    fx = Fixture(census, spec)
    outlierTenant, heavyTenants = build(fx)
    validate(fx, census)

    SEED_PATH.parent.mkdir(parents=True, exist_ok=True)
    SEED_PATH.write_text(renderSql(fx))

    censusSeedRows = census["seed_rows"]
    seedRows = {
        table: censusSeedRows.get(table, 0) - STATIC_SEED_GUARDED_DUPS.get(table, 0)
        for table in census["tables"]
    }
    rowCounts = {}
    synthCounts = {}
    for table in census["tables"]:
        synthCounts[table] = len(fx.rows[table])
        rowCounts[table] = seedRows.get(table, 0) + synthCounts[table]

    fanout = sorted(
        sum(1 for r in fx.rows["USAGE_EVENTS"] if r["TENANT_ID"] == t)
        for t in STATIC_TENANT_IDS +
        [r["ID"] for r in fx.rows["TENANTS"]]
    )
    n = len(fanout)
    manifest = {
        "source": "oracle OW_BILLING — fully synthetic, sized from the offline DDL census (.migration/census.json); no live source rows",
        "method": "synthetic",
        "masked_columns": [],
        "produced_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "produced_by": ".migration/fixtures/generate_fixture.py (tp-run/mongodb-20261208T155825Z)",
        "row_counts": rowCounts,
        "spec_version": spec["version"],
        "provisional": True,
        "provisional_reason": "live data profile blocked on Oracle ingress; fan-out sized from census seed_rows cardinalities and confirmed access patterns, not measured data",
        "rng_seed": RNG_SEED,
        "artifacts": {
            "seed_script": ".migration/fixtures/oracle/90_synthetic_seed.sql",
            "compat_shim": ".migration/fixtures/oracle/00_fixture_meta_compat.sql",
            "generator": ".migration/fixtures/generate_fixture.py",
        },
        "sizing": {
            "synthetic_rows": synthCounts,
            "static_seed_rows": seedRows,
            "census_seed_rows_raw": censusSeedRows,
            "static_seed_rows_note": "census seed_rows counts INSERT statements including 04_upgrade_static.sql's NOT EXISTS-guarded duplicates (never inserted); static_seed_rows subtracts them and matches the rehearsed fixture DB",
            "usage_events_per_tenant": {
                "p50": fanout[n // 2], "p99": fanout[int(n * 0.99) - 1],
                "max": fanout[-1],
            },
            "access_patterns_confirmed": freq,
        },
        "outlier_parent": {
            "tenant_id": outlierTenant,
            "usage_events": OUTLIER_USAGE_EVENTS,
            "invoice_lines_on_largest_invoice": OUTLIER_INVOICE_LINES,
            "why": "exercises the embed_unbounded open questions (tenants.usageEvents, invoices.lines) and 16MB document-size checks",
        },
        "usage": "fixture DDL dir = services/legacy-billing/db/oracle/schema/*.sql + oracle/00_fixture_meta_compat.sql + oracle/90_synthetic_seed.sql; mount as ORACLE_DDL_DIR for the plugin's docker-compose.local.yml oracle profile; ready when mmp_fixture_meta.scripts_failed = 0",
        "rebuild": "re-run `python3 .migration/fixtures/generate_fixture.py` once the live profile lands / the spec is signed at a new version; sizing constants are marked at the top of the generator",
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n")

    total = sum(synthCounts.values())
    print("wrote %s (%d synthetic rows across %d tables)"
          % (SEED_PATH, total, len(synthCounts)))
    print("wrote %s (spec_version=%s)" % (MANIFEST_PATH, spec["version"]))
    print("outlier tenant %s: %d usage events" % (outlierTenant, OUTLIER_USAGE_EVENTS))
    print("usage fan-out p50/p99/max: %d/%d/%d"
          % (fanout[n // 2], fanout[int(n * 0.99) - 1], fanout[-1]))


if __name__ == "__main__":
    sys.exit(main())
