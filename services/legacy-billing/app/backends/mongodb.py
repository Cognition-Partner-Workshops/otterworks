"""MongoDB backend for the migrated slices of the billing estate.

Wave 1 migrates the plans reference data only: list_plans runs the same
filter/tier-mapping/ordering as pkg_plans.fn_list_plans
(db/oracle/packages/02_pkg_plans.sql) against the plans collection.

Wave 2 batch w2-b01 migrates the codes/entityAttrValue/invoiceHeader/
customerMaster/invoiceLine collections and with them the legacy month-end
finance report (RPT-114: invoice_header + invoice_line + codes), the
reconciliation rollup (customer_master) and the storefront /customer read
(customer_master + entity_attr_value). Endpoints whose tables land in later
waves (tenants, subscriptions, usage, invoices, dunning) stay gated on Oracle.

Wave 3 batch w3-b01 migrates the subscriptions/usageEvents/ratingPeriods/
creditNotes collections and with them the entitlement read (pkg_plans
fn_entitlement: tenants + subscriptions + plans, all now migrated) behind
/api/v1/billing/me, /api/v1/billing/entitlement and the storefront
/plans/<tenant_id>/entitlement. The subscription documents carry frozen
extended_reference copies of their plan's code/fee/units/tier, so the read
is lookup-free. /usage stays Oracle-gated: pkg_rating.fn_usage_rating reads
rating_results (wave 4); the invoice and dunning endpoints need wave-4
invoices. Write paths (plan-change, usage ingest, rating finalize) stay on
the source until cutover.

Wave 4 batch w4-b01 migrates the ratingResults and invoices collections —
the last unmigrated tables — and with them the remaining Oracle-gated
reads: /usage (pkg_rating.fn_usage_summary + fn_usage_rating, whose
compute_rating is ported here with Oracle NULL-propagating arithmetic),
/invoices, /invoices/<id>/lines (invoice lines now ride inside the invoice
document's lines array), /admin/overdue (pkg_dunning.fn_overdue_accounts)
and /admin/dunning (the dunningAttempts embed scanned like the table).
Write paths (plan-change, usage ingest, rating finalize, invoice issue,
dunning schedule/suspend) still stay on the source until cutover.

Connection: MONGO_LOCAL_URI env var (the run's target URI secret name; tests
and tours point it at the local rehearsal MongoDB, harness runs at the
migration cluster). The database is the run's committed target database.
"""

import calendar
import os
from datetime import date, datetime, time, timedelta
from decimal import Decimal

import pymongo

NAME = "mongodb"

TARGET_DB = "tp_mongodb_20261208T155825Z"

_TIER_DECODE = {
    "$switch": {
        "branches": [
            {"case": {"$eq": ["$tierCd", 1]}, "then": "starter"},
            {"case": {"$eq": ["$tierCd", 2]}, "then": "growth"},
            {"case": {"$eq": ["$tierCd", 3]}, "then": "scale"},
        ],
        "default": "UNKNOWN",
    }
}

# NVL(active_yn,'N')='Y' -> active is true; ORDER BY monthly_fee, code. Keys are
# lowercased to match the row dicts the oracle backend's rows() produces.
LIST_PLANS_PIPELINE = [
    {"$match": {"active": True}},
    {
        "$project": {
            "_id": 0,
            "plan_id": "$_id",
            "code": 1,
            "tier": _TIER_DECODE,
            "monthly_fee": "$monthlyFee",
            "included_units": "$includedUnits",
            "overage_rate": "$overageRate",
        }
    },
    {"$sort": {"monthly_fee": 1, "code": 1}},
]

# Oracle legacy wire rendering. The oracle backend fetches every NUMBER as a
# Decimal (oracle_conn sets fetch_decimals=True) and stringifies it, CHAR(1)
# flags stay "Y"/"N" text, text dates stay exactly as stored
# ("22-MAR-26", uppercase month), real DATEs render as ISO, and CSV columns
# stay comma-joined text. The MongoDB document holds canonical BSON types
# (bool, decimal128, arrays, real dates) per the mapping spec, so serving the
# unchanged storefront/report payloads means rendering each field back to its
# legacy wire form. Kinds: string (verbatim), long/decimal (stringified),
# bool (Y/N), array (CSV), date (ISO), date_txt (DD-MON-YY uppercase).
#
# source column (lowercase) -> (document field, kind), from
# .migration/mapping_spec.json collection customerMaster.
_CM_FIELDS = {
    "cust_seq_no": ("custSeqNo", "long"),
    "tenant_id": ("tenantId", "string"),
    "cust_no": ("custNo", "string"),
    "cust_name": ("custName", "string"),
    "cust_name_upper": ("custNameUpper", "string"),
    "legal_name": ("legalName", "string"),
    "dba_name": ("dbaName", "string"),
    "addr_line_1": ("addrLine1", "string"),
    "addr_line_2": ("addrLine2", "string"),
    "addr_line_3": ("addrLine3", "string"),
    "addr_line_4": ("addrLine4", "string"),
    "addr_line_5": ("addrLine5", "string"),
    "addr_line_6": ("addrLine6", "string"),
    "city": ("city", "string"),
    "state_cd": ("stateCd", "string"),
    "zip": ("zip", "string"),
    "zip4": ("zip4", "string"),
    "country_cd": ("countryCd", "string"),
    "mail_addr_line_1": ("mailAddrLine1", "string"),
    "mail_addr_line_2": ("mailAddrLine2", "string"),
    "mail_addr_line_3": ("mailAddrLine3", "string"),
    "mail_addr_line_4": ("mailAddrLine4", "string"),
    "mail_addr_line_5": ("mailAddrLine5", "string"),
    "mail_addr_line_6": ("mailAddrLine6", "string"),
    "mail_city": ("mailCity", "string"),
    "mail_state_cd": ("mailStateCd", "string"),
    "mail_zip": ("mailZip", "string"),
    "phone1": ("phone1", "string"),
    "phone2": ("phone2", "string"),
    "phone3": ("phone3", "string"),
    "phone4": ("phone4", "string"),
    "phone1_type_cd": ("phone1TypeCd", "long"),
    "phone2_type_cd": ("phone2TypeCd", "long"),
    "phone3_type_cd": ("phone3TypeCd", "long"),
    "phone4_type_cd": ("phone4TypeCd", "long"),
    "fax": ("fax", "string"),
    "email_1": ("email1", "string"),
    "email_2": ("email2", "string"),
    "email_3": ("email3", "string"),
    # signup_dt renders from signupDtRaw, the verbatim raw copy the loader
    # keeps next to the parsed date: 39 legacy rows do not conform to
    # DD-MON-YY and the wire must show their text unchanged.
    "signup_dt": ("signupDtRaw", "string"),
    "last_activity_dt": ("lastActivityDt", "date_txt"),
    "last_invoice_dt": ("lastInvoiceDt", "date_txt"),
    "last_payment_dt": ("lastPaymentDt", "date_txt"),
    "terminate_dt": ("terminateDt", "date_txt"),
    "status_cd": ("statusCd", "long"),
    "sub_status_cd": ("subStatusCd", "long"),
    "cust_type_cd": ("custTypeCd", "long"),
    "segment_cd": ("segmentCd", "long"),
    "region_cd": ("regionCd", "long"),
    "territory_cd": ("territoryCd", "long"),
    "channel_cd": ("channelCd", "long"),
    "rate_class_cd": ("rateClassCd", "long"),
    "tax_exempt_yn": ("taxExempt", "bool"),
    "credit_hold_yn": ("creditHold", "bool"),
    "dunning_exempt_yn": ("dunningExempt", "bool"),
    "vip_yn": ("vip", "bool"),
    "cur_bal_amt": ("curBalAmt", "decimal"),
    "past_due_amt": ("pastDueAmt", "decimal"),
    "ytd_billed_amt": ("ytdBilledAmt", "decimal"),
    "ltd_billed_amt": ("ltdBilledAmt", "decimal"),
    "ytd_paid_amt": ("ytdPaidAmt", "decimal"),
    "credit_limit_amt": ("creditLimitAmt", "decimal"),
    "related_acct_ids": ("relatedAcctIds", "array"),
    "child_acct_ids": ("childAcctIds", "array"),
    "promo_codes_csv": ("promoCodes", "array"),
    "contact_notes": ("contactNotes", "string"),
    "legacy_sys_key": ("legacySysKey", "string"),
    "mainframe_acct_no": ("mainframeAcctNo", "string"),
    "conversion_batch_no": ("conversionBatchNo", "long"),
    "flag_01": ("flag01", "string"),
    "flag_02": ("flag02", "string"),
    "flag_03": ("flag03", "string"),
    "flag_04": ("flag04", "string"),
    "flag_05": ("flag05", "string"),
    "flag_06": ("flag06", "string"),
    "flag_07": ("flag07", "string"),
    "flag_08": ("flag08", "string"),
    "flag_09": ("flag09", "string"),
    "flag_10": ("flag10", "string"),
    "flag_11": ("flag11", "string"),
    "flag_12": ("flag12", "string"),
    "flag_13": ("flag13", "string"),
    "flag_14": ("flag14", "string"),
    "flag_15": ("flag15", "string"),
    "flag_16": ("flag16", "string"),
    "flag_17": ("flag17", "string"),
    "flag_18": ("flag18", "string"),
    "flag_19": ("flag19", "string"),
    "flag_20": ("flag20", "string"),
    "udf_01": ("udf01", "string"),
    "udf_02": ("udf02", "string"),
    "udf_03": ("udf03", "string"),
    "udf_04": ("udf04", "string"),
    "udf_05": ("udf05", "string"),
    "udf_06": ("udf06", "string"),
    "udf_07": ("udf07", "string"),
    "udf_08": ("udf08", "string"),
    "udf_09": ("udf09", "string"),
    "udf_10": ("udf10", "string"),
    "udf_11": ("udf11", "string"),
    "udf_12": ("udf12", "string"),
    "udf_13": ("udf13", "string"),
    "udf_14": ("udf14", "string"),
    "udf_15": ("udf15", "string"),
    "udf_16": ("udf16", "string"),
    "udf_17": ("udf17", "string"),
    "udf_18": ("udf18", "string"),
    "udf_19": ("udf19", "string"),
    "udf_20": ("udf20", "string"),
    "udf_21": ("udf21", "string"),
    "udf_22": ("udf22", "string"),
    "udf_23": ("udf23", "string"),
    "udf_24": ("udf24", "string"),
    "udf_25": ("udf25", "string"),
    "udf_26": ("udf26", "string"),
    "udf_27": ("udf27", "string"),
    "udf_28": ("udf28", "string"),
    "udf_29": ("udf29", "string"),
    "udf_30": ("udf30", "string"),
    "udf_31": ("udf31", "string"),
    "udf_32": ("udf32", "string"),
    "udf_33": ("udf33", "string"),
    "udf_34": ("udf34", "string"),
    "udf_35": ("udf35", "string"),
    "udf_36": ("udf36", "string"),
    "udf_37": ("udf37", "string"),
    "udf_38": ("udf38", "string"),
    "udf_39": ("udf39", "string"),
    "udf_40": ("udf40", "string"),
    "udf_amt_01": ("udfAmt01", "decimal"),
    "udf_amt_02": ("udfAmt02", "decimal"),
    "udf_amt_03": ("udfAmt03", "decimal"),
    "udf_amt_04": ("udfAmt04", "decimal"),
    "udf_amt_05": ("udfAmt05", "decimal"),
    "udf_amt_06": ("udfAmt06", "decimal"),
    "udf_amt_07": ("udfAmt07", "decimal"),
    "udf_amt_08": ("udfAmt08", "decimal"),
    "udf_amt_09": ("udfAmt09", "decimal"),
    "udf_amt_10": ("udfAmt10", "decimal"),
    "udf_dt_01": ("udfDt01", "string"),
    "udf_dt_02": ("udfDt02", "string"),
    "udf_dt_03": ("udfDt03", "string"),
    "udf_dt_04": ("udfDt04", "string"),
    "udf_dt_05": ("udfDt05", "string"),
    "udf_dt_06": ("udfDt06", "string"),
    "udf_dt_07": ("udfDt07", "string"),
    "udf_dt_08": ("udfDt08", "string"),
    "udf_dt_09": ("udfDt09", "string"),
    "udf_dt_10": ("udfDt10", "string"),
    "created_by": ("createdBy", "string"),
    "created_dt": ("createdDt", "date"),
    "updated_by": ("updatedBy", "string"),
    "updated_dt": ("updatedDt", "date"),
    "row_version_no": ("rowVersionNo", "long"),
}

# entityAttrValue: source column (lowercase) -> (document field, kind).
_EAV_FIELDS = {
    "entity_type": ("entityType", "string"),
    "entity_id": ("entityId", "string"),
    "attr_name": ("attrName", "string"),
    "attr_value": ("attrValue", "string"),
    "attr_type": ("attrType", "string"),
    "created_dt": ("createdDt", "date_txt"),
}

# RPT-114 line-type decode: DECODE(line_type_cd, 1 CHARGE, 2 CREDIT,
# 3 ADJUSTMENT, 9 MISC, else UNKNOWN(<cd>)).
_LINE_TYPE_DECODE = {
    "$switch": {
        "branches": [
            {"case": {"$eq": ["$lineTypeCd", 1]}, "then": "CHARGE"},
            {"case": {"$eq": ["$lineTypeCd", 2]}, "then": "CREDIT"},
            {"case": {"$eq": ["$lineTypeCd", 3]}, "then": "ADJUSTMENT"},
            {"case": {"$eq": ["$lineTypeCd", 9]}, "then": "MISC"},
        ],
        "default": {
            "$concat": [
                "UNKNOWN(",
                {"$ifNull": [{"$toString": "$lineTypeCd"}, ""]},
                ")",
            ]
        },
    }
}


def _status_desc_expr(status_cd_expr):
    # NVL(st.code_desc, 'UNKNOWN(' || TO_CHAR(h.status_cd) || ')'); Oracle
    # string concatenation treats NULL as empty, so UNKNOWN() when status_cd
    # is NULL.
    return {
        "$ifNull": [
            {"$first": "$st.codeDesc"},
            {
                "$concat": [
                    "UNKNOWN(",
                    {"$ifNull": [{"$toString": status_cd_expr}, ""]},
                    ")",
                ]
            },
        ]
    }


def _codes_lookup(status_cd_expr):
    # Outer join st.code_type (+)='INV_STATUS' AND st.code_val (+)=h.status_cd.
    return {
        "$lookup": {
            "from": "codes",
            "let": {"cd": status_cd_expr},
            "pipeline": [
                {
                    "$match": {
                        "codeType": "INV_STATUS",
                        "$expr": {"$eq": ["$codeVal", "$$cd"]},
                    }
                }
            ],
            "as": "st",
        }
    }


def _month_end_status_pipeline(batch_no):
    return [
        {"$match": {"batchNo": batch_no}},
        _codes_lookup("$statusCd"),
        {
            "$project": {
                "status_desc": _status_desc_expr("$statusCd"),
                "totalAmt": 1,
            }
        },
        {
            "$group": {
                "_id": "$status_desc",
                "invoice_count": {"$sum": 1},
                "header_total": {"$sum": "$totalAmt"},
                # Oracle SUM(x) is NULL when every x is NULL; MongoDB $sum
                # returns int 0. Count non-nulls and blank the total below.
                "header_total_n": {
                    "$sum": {"$cond": [{"$ne": ["$totalAmt", None]}, 1, 0]}
                },
            }
        },
        {
            "$project": {
                "_id": 0,
                "status_desc": "$_id",
                "invoice_count": 1,
                "header_total": {
                    "$cond": [{"$gt": ["$header_total_n", 0]}, "$header_total", None]
                },
            }
        },
        {"$sort": {"status_desc": 1}},
    ]


def _month_end_line_pipeline(batch_no):
    return [
        {"$lookup": {
            "from": "invoiceHeader",
            "localField": "invoiceId",
            "foreignField": "_id",
            "as": "h",
        }},
        # Inner join: lines whose invoice does not exist fall out, exactly as
        # finance always ran it.
        {"$unwind": "$h"},
        {"$match": {"h.batchNo": batch_no}},
        _codes_lookup("$h.statusCd"),
        {
            "$project": {
                "status_desc": _status_desc_expr("$h.statusCd"),
                "line_type": _LINE_TYPE_DECODE,
                "amount": 1,
                "taxAmt": 1,
                "inv": "$h._id",
            }
        },
        {
            "$group": {
                "_id": {"status_desc": "$status_desc", "line_type": "$line_type"},
                "line_count": {"$sum": 1},
                "line_amount": {"$sum": "$amount"},
                "line_tax": {"$sum": "$taxAmt"},
                # Oracle SUM(x) is NULL when every x is NULL; MongoDB $sum
                # returns int 0. Count non-nulls and blank the sums below.
                "amount_n": {"$sum": {"$cond": [{"$ne": ["$amount", None]}, 1, 0]}},
                "tax_n": {"$sum": {"$cond": [{"$ne": ["$taxAmt", None]}, 1, 0]}},
                "invs": {"$addToSet": "$inv"},
            }
        },
        {
            "$project": {
                "status_desc": "$_id.status_desc",
                "line_type": "$_id.line_type",
                "line_count": 1,
                "line_amount": {"$cond": [{"$gt": ["$amount_n", 0]}, "$line_amount", None]},
                "line_tax": {"$cond": [{"$gt": ["$tax_n", 0]}, "$line_tax", None]},
                "invoices_touched": {"$size": "$invs"},
            }
        },
        {"$sort": {"status_desc": 1, "line_type": 1}},
    ]


def _balances_pipeline(batch_no):
    return [
        {"$match": {"conversionBatchNo": batch_no}},
        {
            "$group": {
                "_id": None,
                "customer_count": {"$sum": 1},
                "cur": {"$sum": "$curBalAmt"},
                "due": {"$sum": "$pastDueAmt"},
                # Oracle SUM(x) is NULL when every x is NULL; MongoDB $sum
                # returns int 0. Count non-nulls and blank the totals below.
                "cur_n": {"$sum": {"$cond": [{"$ne": ["$curBalAmt", None]}, 1, 0]}},
                "due_n": {"$sum": {"$cond": [{"$ne": ["$pastDueAmt", None]}, 1, 0]}},
            }
        },
        {
            "$project": {
                "customer_count": 1,
                "cur": {"$cond": [{"$gt": ["$cur_n", 0]}, "$cur", None]},
                "due": {"$cond": [{"$gt": ["$due_n", 0]}, "$due", None]},
            }
        },
    ]


def _json_value(value):
    # Parity with the oracle backend: oracle_conn sets fetch_decimals=True, so
    # every NUMBER arrives as Decimal and oracle._json_value stringifies it —
    # included_units too. Mirror that exactly or the /plans payload changes.
    if hasattr(value, "to_decimal"):  # BSON Decimal128
        return str(value.to_decimal())
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    return value


def _wire_value(value, kind):
    # Render one canonical BSON value as the oracle backend's wire form; None
    # stays None on both sides.
    if value is None:
        return None
    if kind == "long":
        return str(value)
    if kind == "decimal":
        return str(value.to_decimal())
    if kind == "bool":
        return "Y" if value else "N"
    if kind == "array":
        return ",".join(str(item) for item in value)
    if kind == "date":
        if value.time() == time.min:
            return value.date().isoformat()
        return value.isoformat()
    if kind == "date_txt":
        return value.strftime("%d-%b-%y").upper()
    return value  # string


def _fmt_amount(value):
    # TO_CHAR(SUM(x), 'FM999999999999990.00'): exactly two decimals, no
    # padding. Oracle rounds half away from zero at the format's scale.
    if value is None:
        return None
    dec = value.to_decimal() if hasattr(value, "to_decimal") else Decimal(str(value))
    return str(dec.quantize(Decimal("0.01"), rounding="ROUND_HALF_UP"))


def _collection(name):
    client = pymongo.MongoClient(os.environ["MONGO_LOCAL_URI"])
    return client[TARGET_DB][name]


def health():
    _collection("plans").database.client.admin.command("ping")


def list_plans():
    return [
        {key: _json_value(value) for key, value in row.items()}
        for row in _collection("plans").aggregate(LIST_PLANS_PIPELINE)
    ]


def month_end_status_rows(batch_no):
    """RPT-114 status rollup rows as (status, invoice_count, header_total_amt)
    tuples, the same positional shape the oracle SQL hands shape_status_rows."""
    rows = _collection("invoiceHeader").aggregate(_month_end_status_pipeline(batch_no))
    return [
        # Oracle wire: COUNT arrives as Decimal and Flask renders it as a
        # string, so counts are strings here too.
        (row["status_desc"], str(row["invoice_count"]), _fmt_amount(row["header_total"]))
        for row in rows
    ]


def month_end_line_rows(batch_no):
    """RPT-114 line rollup rows as (status, line_type, line_count, line_amount,
    line_tax, invoices_touched) tuples for shape_line_rows."""
    rows = _collection("invoiceLine").aggregate(_month_end_line_pipeline(batch_no))
    return [
        (
            row["status_desc"],
            row["line_type"],
            str(row["line_count"]),
            _fmt_amount(row["line_amount"]),
            _fmt_amount(row["line_tax"]),
            str(row["invoices_touched"]),
        )
        for row in rows
    ]


def reconciliation(batch_no):
    """Balances tuple (customer_count, current_balance_total, past_due_total)
    plus the migrated-mode reconciliation checks. Each check recomputes the
    rollup through an independent scan of the collection and compares it with
    the aggregation pipeline's answer to the cent/row."""
    customers = _collection("customerMaster")
    grouped = list(customers.aggregate(_balances_pipeline(batch_no)))
    if grouped:
        row = grouped[0]
        pipe_count = row["customer_count"]
        pipe_cur = row["cur"]
    else:
        pipe_count = 0
        pipe_cur = None
    scan_count = customers.count_documents({"conversionBatchNo": batch_no})
    scan_cur = Decimal("0")
    saw_amount = False
    for doc in customers.find({"conversionBatchNo": batch_no}, projection={"curBalAmt": 1}):
        if doc.get("curBalAmt") is not None:
            scan_cur += doc["curBalAmt"].to_decimal()
            saw_amount = True
    if pipe_cur is None:
        pipe_cur_dec = None
    elif hasattr(pipe_cur, "to_decimal"):
        pipe_cur_dec = pipe_cur.to_decimal()
    else:
        pipe_cur_dec = Decimal(str(pipe_cur))
    # Oracle SUM over an all-null (or empty) set is NULL, not zero.
    scan_cur_or_none = scan_cur if saw_amount else None
    checks = [
        {
            "name": "customers-count",
            "status": "pass" if scan_count == pipe_count else "fail",
            "expected": pipe_count,
            "actual": scan_count,
        },
        {
            "name": "customers-checksum",
            "status": "pass" if scan_cur_or_none == pipe_cur_dec else "fail",
            "expected": str(pipe_cur_dec) if pipe_cur_dec is not None else None,
            "actual": str(scan_cur_or_none) if scan_cur_or_none is not None else None,
        },
    ]
    balances = (
        str(pipe_count),
        _fmt_amount(pipe_cur),
        _fmt_amount(row["due"]) if grouped else None,
    )
    return balances, checks


def customer_first(tenant_id):
    """The first customer_master row for the tenant (ORDER BY cust_seq_no,
    FETCH FIRST 1 ROWS ONLY) rendered in the oracle wire form."""
    doc = _collection("customerMaster").find_one(
        {"tenantId": tenant_id}, sort=[("custSeqNo", 1)]
    )
    if doc is None:
        return None
    body = {
        column: _wire_value(doc.get(field), kind)
        for column, (field, kind) in _CM_FIELDS.items()
    }
    body["cust_id"] = doc["_id"]
    return body


def customer_attributes(cust_id):
    """entity_attr_value rows for the customer (entity_type CUSTOMER, ORDER BY
    eav_id) rendered in the oracle wire form."""
    docs = _collection("entityAttrValue").find(
        {"entityType": "CUSTOMER", "entityId": cust_id}, sort=[("_id", 1)]
    )
    return [
        {
            "eav_id": str(doc["_id"]),
            **{
                column: _wire_value(doc.get(field), kind)
                for column, (field, kind) in _EAV_FIELDS.items()
            },
        }
        for doc in docs
    ]


# pkg_plans.fn_entitlement decodes (db/oracle/packages/02_pkg_plans.sql):
# DECODE(tier_cd, 1 starter, 2 growth, 3 scale, else UNKNOWN) and
# DECODE(status_cd, 10 active, 20 suspended, 30 cancelled, else UNKNOWN).
_TIER_LABELS = {1: "starter", 2: "growth", 3: "scale"}
_SUB_STATUS_LABELS = {10: "active", 20: "suspended", 30: "cancelled"}


def entitlement(tenant_id, on):
    """pkg_plans.fn_entitlement parity: the latest subscription covering `on`
    (starts_on <= on, ends_on null or >= on, ORDER BY starts_on DESC,
    ROWNUM <= 1), with plan fields served from the document's frozen
    extended_reference copies — the same values the outer join
    p.id (+) = s.plan_id yields, NULL when no plan matches. Rendered in the
    oracle wire form (numbers stringified, dates ISO)."""
    on_date = date.fromisoformat(str(on))
    on_dt = datetime(on_date.year, on_date.month, on_date.day)
    docs = list(
        _collection("subscriptions").find(
            {
                "tenantId": tenant_id,
                "startsOn": {"$lte": on_dt},
                "$or": [{"endsOn": None}, {"endsOn": {"$gte": on_dt}}],
            },
            sort=[("startsOn", -1)],
            limit=1,
        )
    )
    rows = []
    for doc in docs:
        plans_copy = doc.get("plans") or {}
        starts_on = doc.get("startsOn")
        # GREATEST(starts_on, p_on); Oracle GREATEST is NULL when an operand is.
        effective = None if starts_on is None else max(starts_on, on_dt)
        rows.append(
            {
                "tenant_id": doc.get("tenantId"),
                "plan_code": plans_copy.get("code"),
                "tier": _TIER_LABELS.get(plans_copy.get("tierCd"), "UNKNOWN"),
                "monthly_fee": _wire_value(plans_copy.get("monthlyFee"), "decimal"),
                "included_units": _wire_value(plans_copy.get("includedUnits"), "long"),
                "subscription_status": _SUB_STATUS_LABELS.get(doc.get("statusCd"), "UNKNOWN"),
                # Oracle DATEs are midnight, so the wire form is the bare date.
                "effective_on": effective.date().isoformat() if effective is not None else None,
            }
        )
    return rows


def tenant_overview(tenant_id):
    """The /me tenant block: the tenants row with its TENANT_STATUS code
    decode (LEFT JOIN codes) rendered in the oracle wire form, or None when
    the tenant is unknown."""
    doc = _collection("tenants").find_one({"_id": tenant_id})
    if doc is None:
        return None
    status = None
    if doc.get("statusCd") is not None:
        code = _collection("codes").find_one(
            {"codeType": "TENANT_STATUS", "codeVal": doc["statusCd"]}
        )
        if code is not None:
            status = code.get("codeDesc")
    return {
        "tenant_id": doc["_id"],
        "name": doc.get("name"),
        "status": status,
        "tax_exempt": _wire_value(doc.get("taxExempt"), "bool"),
    }


# --- Wave 4: /usage, invoices and dunning reads (pkg_rating / pkg_invoicing /
# pkg_dunning parity). Oracle NUMBER arithmetic propagates NULL: any op with a
# NULL operand is NULL; NVL collapses it. The helpers below keep that shape.


def _as_date(value):
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()
    return date.fromisoformat(str(value))


def _midnight(value):
    d = _as_date(value)
    return datetime(d.year, d.month, d.day)


def _add_months(d, months):
    # Oracle ADD_MONTHS: same day-of-month months later/earlier; when the
    # source day is the month's last, or the target month is shorter, the
    # result is the target month's last day.
    total = (d.year * 12 + (d.month - 1)) + months
    year, month = total // 12, total % 12 + 1
    last = calendar.monthrange(year, month)[1]
    if d.day >= calendar.monthrange(d.year, d.month)[1] or d.day > last:
        day = last
    else:
        day = d.day
    return date(year, month, day)


def _num(value):
    # BSON numeric -> python numeric, keeping Decimal for Decimal128.
    if hasattr(value, "to_decimal"):
        return value.to_decimal()
    return value


def _oracle_round(value, scale=0):
    # Oracle ROUND(x[,n]) rounds half away from zero. The stored NUMBER keeps
    # no padded zeros: ROUND(12.3, 2) is the same value as 12.3, and the wire
    # form is str of that, so trailing fractional zeros are stripped after the
    # quantize.
    if value is None:
        return None
    rounded = value.quantize(Decimal(1).scaleb(-scale), rounding="ROUND_HALF_UP")
    return _strip_zeros(rounded)


def _strip_zeros(value):
    # str() of an Oracle-fetched Decimal has no insignificant trailing zeros.
    if not isinstance(value, Decimal):
        return value
    exponent = value.as_tuple().exponent
    while exponent < 0 and value == value.quantize(Decimal(1).scaleb(exponent + 1)):
        value = value.quantize(Decimal(1).scaleb(exponent + 1))
        exponent = value.as_tuple().exponent
    return value


def _wire_num(value):
    # NUMBER columns arrive over the oracle wire as str(Decimal) — long fields
    # included — because oracle_conn sets fetch_decimals=True.
    if value is None:
        return None
    return str(_strip_zeros(_num(value)))


def _wire_dt(value):
    if value is None:
        return None
    if value.time() == time.min:
        return value.date().isoformat()
    return value.isoformat()


def _code_desc(code_type, code_val):
    if code_val is None:
        return None
    code = _collection("codes").find_one({"codeType": code_type, "codeVal": code_val})
    return code.get("codeDesc") if code is not None else None


_USAGE_KIND_LABELS = {1: "api", 2: "storage", 3: "compute"}


def usage_summary(tenant_id, start, end):
    """pkg_rating.fn_usage_summary parity: event count and summed units per
    decoded kind over the period (TO_CHAR date-granularity inclusive both
    ends), ordered by kind."""
    start_dt = _midnight(start)
    end_exclusive = _midnight(_as_date(end) + timedelta(days=1))
    groups = {}
    for event in _collection("usageEvents").find(
        {"tenantId": tenant_id, "occurredAt": {"$gte": start_dt, "$lt": end_exclusive}},
        projection={"units": 1, "kindCd": 1},
    ):
        kind = _USAGE_KIND_LABELS.get(event.get("kindCd"), "UNKNOWN")
        group = groups.setdefault(kind, [0, 0])
        group[0] += 1
        units = event.get("units")
        if units is not None:
            group[1] += units
    # NVL(SUM(units), 0): the MongoDB scan already yields 0 for an all-null
    # group; Oracle COUNT(*) arrives as a stringified Decimal on the wire.
    return [
        {"kind": kind, "event_count": str(count), "units": str(units)}
        for kind, (count, units) in sorted(groups.items())
    ]


def usage_events_page(tenant_id, start, end):
    """The /usage events block: newest 50 usage events in the period with the
    USAGE_KIND decode (inner join: events whose kind_cd has no codes row drop
    out), ORDER BY occurred_at DESC, id DESC."""
    start_dt = _midnight(start)
    end_exclusive = _midnight(_as_date(end) + timedelta(days=1))
    kinds = {
        doc["codeVal"]: doc.get("codeDesc")
        for doc in _collection("codes").find({"codeType": "USAGE_KIND"})
    }
    cursor = (
        _collection("usageEvents")
        .find(
            {"tenantId": tenant_id, "occurredAt": {"$gte": start_dt, "$lt": end_exclusive}},
            projection={"occurredAt": 1, "units": 1, "kindCd": 1},
        )
        .sort([("occurredAt", -1), ("_id", -1)])
        .limit(50)
    )
    rows = []
    for doc in cursor:
        kind = kinds.get(doc.get("kindCd"))
        if kind is None:
            continue  # inner join
        rows.append(
            {
                "id": doc["_id"],
                "occurred_at": _wire_dt(doc.get("occurredAt")),
                "units": _wire_num(doc.get("units")),
                "kind": kind,
            }
        )
    return rows


def usage_rating(tenant_id, start, end):
    """pkg_rating.fn_usage_rating parity: compute_rating ported field for
    field, with Oracle NULL-propagating arithmetic. Rollover credit joins
    rating_results to rating_periods exactly like the source (inner join —
    a result whose period is missing contributes nothing)."""
    start_d = _as_date(start)
    end_d = _as_date(end)
    start_dt = _midnight(start_d)
    end_dt = _midnight(end_d)

    subs = list(
        _collection("subscriptions")
        .find(
            {
                "tenantId": tenant_id,
                "startsOn": {"$lte": end_dt},
                "$or": [{"endsOn": None}, {"endsOn": {"$gte": start_dt}}],
            },
            projection={"planId": 1, "statusCd": 1, "suspendedOn": 1},
        )
        .sort([("startsOn", -1)])
        .limit(1)
    )
    sub = subs[0] if subs else None
    plan = (
        _collection("plans").find_one(
            {"_id": sub.get("planId")}, projection={"includedUnits": 1, "overageRate": 1}
        )
        if sub is not None and sub.get("planId") is not None
        else None
    )
    included = _num(plan.get("includedUnits")) if plan is not None else None
    rate = _num(plan.get("overageRate")) if plan is not None else None

    end_exclusive = _midnight(end_d + timedelta(days=1))
    used = 0
    for event in _collection("usageEvents").find(
        {"tenantId": tenant_id, "occurredAt": {"$gte": start_dt, "$lt": end_exclusive}},
        projection={"units": 1},
    ):
        if event.get("units") is not None:
            used += event["units"]

    cutoff_dt = _midnight(_add_months(start_d, -3))
    period_ids = {
        doc["_id"]
        for doc in _collection("ratingPeriods").find(
            {"tenantId": tenant_id, "periodStart": {"$gte": cutoff_dt, "$lt": start_dt}},
            projection={"_id": 1},
        )
    }
    prior = 0
    for result in _collection("ratingResults").find(
        {"periodId": {"$in": list(period_ids)}},
        projection={"rolloverUnits": 1},
    ):
        if result.get("rolloverUnits") is not None:
            prior += result["rolloverUnits"]

    # LEAST/NVL with Oracle NULL propagation (see compute_rating's own comment:
    # operands collapse so a period with no covering plan rates the same).
    if included is not None:
        prior = min(2 * included, prior)
    quota = included
    rollover = min(prior, included * 2) if included is not None else prior
    diff = None if included is None or rollover is None else used - rollover - included
    billable = max(diff if diff is not None else 0, 0)
    first_tier = min(billable, 101)
    second_tier = max(billable - 101, 0)
    if rate is None:
        overage = None
    else:
        overage = _oracle_round(
            Decimal(first_tier) * rate + Decimal(second_tier) * rate * Decimal("1.5"), 2
        )

    if (
        sub is not None
        and sub.get("statusCd") == 20
        and sub.get("suspendedOn") is not None
        and start_dt <= sub["suspendedOn"] <= end_dt
    ):
        suspended_d = sub["suspendedOn"].date()
        factor_num = Decimal((end_d - suspended_d).days + 1)
        factor_den = Decimal((end_d - start_d).days + 1)
        # Multiply before dividing: dividing first rounds the factor at 28
        # significant digits and can pull an exact .5 below the half-way mark
        # (14 units suspended on day 28 of 28: 14*(1/28) -> 0.4999.. -> 0
        # instead of 1). Oracle NUMBER arithmetic does not lose that digit.
        billable = int(_oracle_round(Decimal(billable) * factor_num / factor_den, 0))
        overage = (
            _oracle_round(overage * factor_num / factor_den, 2)
            if overage is not None
            else None
        )

    return [
        {
            "tenant_id": tenant_id,
            "period_start": start_d.isoformat(),
            "period_end": end_d.isoformat(),
            "used_units": str(used),
            "quota_units": _wire_num(quota),
            "rollover_units": str(rollover) if rollover is not None else None,
            "billable_units": str(billable) if billable is not None else None,
            "first_tier_units": str(first_tier) if first_tier is not None else None,
            "second_tier_units": str(second_tier) if second_tier is not None else None,
            "overage_amount": _wire_num(overage),
        }
    ]


def list_invoices(tenant_id):
    """The /invoices read: invoices joined to their rating period (inner join)
    with the INV_STATUS decode (left join), ORDER BY issued_at DESC, id DESC.
    Period start/end come from the document's frozen extended_reference copies
    only when the ratingPeriods document still exists."""
    periods = {
        doc["_id"]: doc
        for doc in _collection("ratingPeriods").find(
            {}, projection={"periodStart": 1, "periodEnd": 1}
        )
    }
    rows = []
    for doc in _collection("invoices").find({"tenantId": tenant_id}):
        period = periods.get(doc.get("periodId"))
        if period is None:
            continue  # inner join
        rows.append(
            {
                "invoice_id": doc["_id"],
                "period_start": _wire_dt(period.get("periodStart")),
                "period_end": _wire_dt(period.get("periodEnd")),
                "subtotal": _wire_num(doc.get("subtotal")),
                "tax": _wire_num(doc.get("tax")),
                "total": _wire_num(doc.get("total")),
                "status": _code_desc("INV_STATUS", doc.get("statusCd")),
                "_sort_issued": doc.get("issuedAt"),
            }
        )
    rows.sort(
        key=lambda row: (
            row["_sort_issued"] if row["_sort_issued"] is not None else datetime.min,
            row["invoice_id"],
        ),
        reverse=True,
    )
    for row in rows:
        del row["_sort_issued"]
    return rows


def invoice_owned(invoice_id, tenant_id):
    # SELECT 1 FROM invoices WHERE id = :1 AND tenant_id = :2
    return (
        _collection("invoices").count_documents(
            {"_id": invoice_id, "tenantId": tenant_id}, limit=1
        )
        > 0
    )


def invoice_lines(invoice_id):
    """pkg_invoicing.fn_invoice_lines parity: the invoice's lines ordered by
    line_no. Lines ride inside the invoice document's lines array now."""
    doc = _collection("invoices").find_one(
        {"_id": invoice_id}, projection={"lines": 1}
    )
    if doc is None:
        return []
    lines = sorted(doc.get("lines") or [], key=lambda line: line.get("lineNo") or 0)
    return [
        {
            "line_no": _wire_num(line.get("lineNo")),
            "line_type": line.get("lineType"),
            "description": line.get("description"),
            "amount": _wire_num(line.get("amount")),
        }
        for line in lines
    ]


def overdue(as_of):
    """pkg_dunning.fn_overdue_accounts parity: status 40 invoices issued
    strictly before as_of, tenant status DECODE(10 active, 20 suspended, else
    UNKNOWN) on the outer join, days_overdue in whole days, ORDER BY issued_at,
    id."""
    cutoff = _midnight(as_of)
    tenants = {
        doc["_id"]: doc.get("statusCd")
        for doc in _collection("tenants").find({}, projection={"statusCd": 1})
    }
    rows = []
    for doc in _collection("invoices").find({"statusCd": 40, "issuedAt": {"$lt": cutoff}}):
        issued_d = doc["issuedAt"].date()
        rows.append(
            {
                "tenant_id": doc.get("tenantId"),
                "invoice_id": doc["_id"],
                "total": _wire_num(doc.get("total")),
                "days_overdue": str((_as_date(as_of) - issued_d).days),
                "tenant_status": {10: "active", 20: "suspended"}.get(
                    tenants.get(doc.get("tenantId")), "UNKNOWN"
                ),
                "_sort_issued": doc["issuedAt"],
            }
        )
    rows.sort(key=lambda row: (row["_sort_issued"], row["invoice_id"]))
    for row in rows:
        del row["_sort_issued"]
    return rows


def dunning_attempts(as_of):
    """The /admin/dunning scan: every dunning attempt scheduled on or before
    as_of with the DUN_STATUS decode (left join), ORDER BY scheduled_for DESC,
    id DESC, first 200. Attempts ride inside the invoice documents'
    dunningAttempts arrays, so this unwinds them."""
    as_of_dt = _midnight(as_of)
    pipeline = [
        {"$unwind": "$dunningAttempts"},
        {"$match": {"dunningAttempts.scheduledFor": {"$lte": as_of_dt}}},
        {
            "$lookup": {
                "from": "codes",
                "let": {"cd": "$dunningAttempts.statusCd"},
                "pipeline": [
                    {
                        "$match": {
                            "codeType": "DUN_STATUS",
                            "$expr": {"$eq": ["$codeVal", "$$cd"]},
                        }
                    }
                ],
                "as": "st",
            }
        },
        {
            "$project": {
                "_id": 0,
                "id": "$dunningAttempts.id",
                "tenant_id": "$dunningAttempts.tenantId",
                "invoice_id": "$_id",
                "attempt_no": "$dunningAttempts.attemptNo",
                "scheduled_for": "$dunningAttempts.scheduledFor",
                "status": {"$ifNull": [{"$first": "$st.codeDesc"}, None]},
            }
        },
        {"$sort": {"scheduled_for": -1, "id": -1}},
        {"$limit": 200},
    ]
    rows = []
    for doc in _collection("invoices").aggregate(pipeline):
        rows.append(
            {
                "id": doc.get("id"),
                "tenant_id": doc.get("tenant_id"),
                "invoice_id": doc.get("invoice_id"),
                "attempt_no": _wire_num(doc.get("attempt_no")),
                "scheduled_for": _wire_dt(doc.get("scheduled_for")),
                "status": doc.get("status"),
            }
        )
    return rows
