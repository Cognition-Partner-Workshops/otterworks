"""Explicit Spark schemas for the 12 OtterWorks billing landing feeds."""

from __future__ import annotations

from pyspark.sql.types import (
    DateType,
    DecimalType,
    IntegerType,
    LongType,
    StringType,
    StructField,
    StructType,
)

BILLING_SCHEMAS: dict[str, StructType] = {
    "CUSTOMER_ACCOUNT": StructType([
        StructField("customer_id", LongType(), False),
        StructField("owner_user_id", LongType(), True),
        StructField("account_name", StringType(), True),
        StructField("status_cd", StringType(), True),
        StructField("currency_cd", StringType(), True),
        StructField("created_dt", DateType(), True),
        StructField("account_number", StringType(), True),
        StructField("country_cd", StringType(), True),
        StructField("region_cd", StringType(), True),
    ]),
    "PLAN_CATALOG": StructType([
        StructField("plan_id", LongType(), False),
        StructField("plan_code", StringType(), True),
        StructField("plan_name", StringType(), True),
        StructField("monthly_fee", DecimalType(14, 2), True),
        StructField("currency_cd", StringType(), True),
    ]),
    "SUBSCRIPTION": StructType([
        StructField("subscription_id", LongType(), False),
        StructField("customer_id", LongType(), True),
        StructField("plan_code", StringType(), True),
        StructField("start_dt", DateType(), True),
        StructField("end_dt", DateType(), True),
        StructField("status_cd", StringType(), True),
    ]),
    "INVOICE_HDR": StructType([
        StructField("invoice_id", LongType(), False),
        StructField("customer_id", LongType(), True),
        StructField("subscription_id", LongType(), True),
        StructField("invoice_dt", DateType(), True),
        StructField("bill_dt", DateType(), True),
        StructField("period_start_dt", DateType(), True),
        StructField("currency_cd", StringType(), True),
        StructField("total_amount", DecimalType(14, 2), True),
        StructField("invoice_number", StringType(), True),
        StructField("tax_rate_id", LongType(), True),
        StructField("subtotal_amount", DecimalType(14, 2), True),
        StructField("tax_amount", DecimalType(14, 2), True),
        StructField("invoice_period", StringType(), True),
        StructField("period_key", IntegerType(), True),
        StructField("prior_period_end_dt", DateType(), True),
        StructField("invoice_month", IntegerType(), True),
        StructField("period_closed_cd", StringType(), True),
        StructField("currency_control_total", DecimalType(14, 2), True),
    ]),
    "INVOICE_LINE": StructType([
        StructField("invoice_line_id", LongType(), False),
        StructField("invoice_id", LongType(), True),
        StructField("line_no", IntegerType(), True),
        StructField("description", StringType(), True),
        StructField("quantity", IntegerType(), True),
        StructField("unit_price", DecimalType(14, 2), True),
        StructField("line_amount", DecimalType(14, 2), True),
    ]),
    "PAYMENT": StructType([
        StructField("payment_id", LongType(), False),
        StructField("invoice_id", LongType(), True),
        StructField("customer_id", LongType(), True),
        StructField("payment_dt", DateType(), True),
        StructField("amount", DecimalType(14, 2), True),
        StructField("method_cd", StringType(), True),
        StructField("payment_reference", StringType(), True),
    ]),
    "CREDIT_NOTE": StructType([
        StructField("credit_note_id", LongType(), False),
        StructField("invoice_id", LongType(), True),
        StructField("customer_id", LongType(), True),
        StructField("credit_dt", DateType(), True),
        StructField("amount", DecimalType(14, 2), True),
        StructField("reason_cd", StringType(), True),
        StructField("credit_number", StringType(), True),
        StructField("reason_text", StringType(), True),
    ]),
    "TAX_RATE": StructType([
        StructField("tax_rate_id", LongType(), False),
        StructField("country_cd", StringType(), True),
        StructField("region_cd", StringType(), True),
        StructField("rate", DecimalType(7, 4), True),
        StructField("effective_dt", DateType(), True),
    ]),
    "USAGE_DAILY": StructType([
        StructField("usage_id", LongType(), False),
        StructField("customer_id", LongType(), True),
        StructField("subscription_id", LongType(), True),
        StructField("usage_dt", DateType(), True),
        StructField("units", LongType(), True),
        StructField("usage_type", StringType(), True),
    ]),
    "BILLING_ADJ": StructType([
        StructField("adjustment_id", LongType(), False),
        StructField("customer_id", LongType(), True),
        StructField("invoice_id", LongType(), True),
        StructField("adjustment_dt", DateType(), True),
        StructField("amount", DecimalType(14, 2), True),
        StructField("reason_cd", StringType(), True),
    ]),
    "GL_ACCOUNT": StructType([
        StructField("gl_account_id", LongType(), False),
        StructField("account_number", StringType(), True),
        StructField("account_name", StringType(), True),
        StructField("account_type", StringType(), True),
        StructField("normal_balance", StringType(), True),
    ]),
    "GL_JOURNAL_LINE": StructType([
        StructField("journal_line_id", LongType(), False),
        StructField("invoice_id", LongType(), True),
        StructField("credit_note_id", LongType(), True),
        StructField("gl_account_id", LongType(), True),
        StructField("posting_dt", DateType(), True),
        StructField("currency_cd", StringType(), True),
        StructField("debit_amount", DecimalType(14, 2), True),
        StructField("credit_amount", DecimalType(14, 2), True),
        StructField("description", StringType(), True),
    ]),
}

DOCUMENTS_STORAGE_USAGE_SCHEMA = StructType([
    StructField("storage_usage_id", LongType(), False),
    StructField("customer_id", LongType(), True),
    StructField("owner_user_id", LongType(), True),
    StructField("usage_dt", DateType(), True),
    StructField("bytes_used", LongType(), True),
    StructField("object_count", IntegerType(), True),
])

ACCOUNT_HIST_SCHEMA = StructType([
    StructField("customer_id", LongType(), False),
    StructField("valid_from_dt", DateType(), False),
    StructField("valid_to_dt", DateType(), False),
    StructField("status_cd", StringType(), True),
    StructField("currency_cd", StringType(), True),
])

ACCOUNT_HIST_BATCH_SCHEMA = StructType([
    StructField("business_dt", DateType(), False),
])
