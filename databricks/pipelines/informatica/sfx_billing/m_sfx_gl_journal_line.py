"""Databricks PySpark + Delta Lake conversion of Informatica mapping m_SFX_GL_JOURNAL_LINE.

Folder:   SFX_BILLING
Workflow: wf_SFX_BILLING_DAILY
Session:  s_m_SFX_GL_JOURNAL_LINE (enabled)

Reads SFX_BILLING.STG_INVOICE_HDR, computes tax/net amounts using $$SALES_TAX_RATE when
TAX_AMOUNT is NULL, filters out NULL/zero TOTAL_AMOUNT rows, routes each postable invoice
into AR debit (1200), deferred revenue credit (2300), and non-zero sales tax credit (2200)
lines via unconnected lookup LKP_GL_ACCOUNT, assigns persistent sequence IDs from
SEQ_GL_JOURNAL_LINE (starting at 8000000000001), executes the session Pre-SQL delete for
invoice-originated lines, and appends into SFX_BILLING.GL_JOURNAL_LINE.
"""

from __future__ import annotations

import json
from decimal import Decimal

from delta import DeltaTable
from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F
from pyspark.sql.types import DateType, DecimalType, LongType, StringType

from databricks.common.runtime import (
    PipelineConfig,
    allocate_sequence_start,
    delta_exists,
    get_spark,
    read_delta,
    seed_gl_accounts,
    write_delta,
)

MAPPING_NAME = "m_SFX_GL_JOURNAL_LINE"
FOLDER = "SFX_BILLING"
WORKFLOW = "wf_SFX_BILLING_DAILY"
SESSION_NAME = "s_m_SFX_GL_JOURNAL_LINE"
SESSION_DISABLED = False

SOURCE_SCHEMA = "sfx_billing"
SOURCE_TABLE = "stg_invoice_hdr"
LOOKUP_SCHEMA = "sfx_billing"
LOOKUP_TABLE = "gl_account"
TARGET_SCHEMA = "sfx_billing"
TARGET_TABLE = "gl_journal_line"

SEQ_NAME = "SEQ_GL_JOURNAL_LINE"
SEQ_INITIAL_VALUE = 8000000000001
SEQ_INCREMENT = 1
DEFAULT_SALES_TAX_RATE = Decimal("0.0825")

TARGET_COLUMNS = [
    "JOURNAL_LINE_ID",
    "INVOICE_ID",
    "CREDIT_NOTE_ID",
    "GL_ACCOUNT_ID",
    "POSTING_DT",
    "CURRENCY_CD",
    "DEBIT_AMOUNT",
    "CREDIT_AMOUNT",
    "DESCRIPTION",
]


def _resolve_sales_tax_rate(config: PipelineConfig) -> Decimal:
    raw = config.param("$$SALES_TAX_RATE")
    if raw is None:
        raw = config.param("SALES_TAX_RATE", str(DEFAULT_SALES_TAX_RATE))
    return Decimal(str(raw))


def _build_gl_account_lookup(gl_account_df: DataFrame) -> DataFrame:
    """LKP_GL_ACCOUNT: lookup GL_ACCOUNT_ID by ACCOUNT_NUMBER (Use First Value)."""
    return (
        gl_account_df.select(
            F.rtrim(F.col("ACCOUNT_NUMBER")).alias("_lkp_acct"),
            F.col("GL_ACCOUNT_ID").cast(LongType()).alias("_lkp_gl_account_id"),
        )
        .withColumn(
            "_rn",
            F.row_number().over(
                Window.partitionBy("_lkp_acct").orderBy(F.monotonically_increasing_id())
            ),
        )
        .filter(F.col("_rn") == 1)
        .drop("_rn")
    )


def _lookup_branch(df: DataFrame, lkp_df: DataFrame, account_number: str) -> DataFrame:
    return (
        df.withColumn("_lkp_key", F.lit(account_number))
        .join(F.broadcast(lkp_df), F.col("_lkp_key") == F.col("_lkp_acct"), how="left")
        .drop("_lkp_key", "_lkp_acct")
    )


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    """Execute m_SFX_GL_JOURNAL_LINE against Delta Lake tables under config.delta_root."""
    sales_tax_rate = _resolve_sales_tax_rate(config)

    if not delta_exists(config, LOOKUP_SCHEMA, LOOKUP_TABLE):
        seed_gl_accounts(spark, config)

    # SQ_STG_INVOICE_HDR
    stg_df = read_delta(spark, config, SOURCE_SCHEMA, SOURCE_TABLE).withColumn(
        "_row_ord", F.monotonically_increasing_id()
    )
    gl_account_df = read_delta(spark, config, LOOKUP_SCHEMA, LOOKUP_TABLE)
    lkp_gl = _build_gl_account_lookup(gl_account_df)

    # EXP_JOURNAL
    v_total = F.col("TOTAL_AMOUNT").cast(DecimalType(14, 2))
    rate_num = F.lit(sales_tax_rate).cast(DecimalType(10, 6))
    rate_den = F.lit(Decimal("1") + sales_tax_rate).cast(DecimalType(10, 6))
    computed_tax = F.round(
        (v_total.cast(DecimalType(16, 2)) * rate_num) / rate_den, 2
    ).cast(DecimalType(14, 2))
    v_tax_amount = F.when(
        F.col("TAX_AMOUNT").isNull(), computed_tax
    ).otherwise(F.col("TAX_AMOUNT").cast(DecimalType(14, 2)))

    exp_journal = stg_df.select(
        F.col("_row_ord"),
        F.col("INVOICE_ID").cast(LongType()).alias("INVOICE_ID"),
        F.col("INVOICE_NUMBER").cast(StringType()).alias("INVOICE_NUMBER"),
        v_total.alias("o_TOTAL_AMOUNT"),
        v_tax_amount.alias("o_TAX_AMOUNT"),
        (v_total - v_tax_amount).cast(DecimalType(14, 2)).alias("o_NET_AMOUNT"),
        F.substring(F.upper(F.trim(F.col("CURRENCY_CD").cast(StringType()))), 1, 3).alias(
            "o_CURRENCY_CD"
        ),
        F.col("INVOICE_DT").cast(DateType()).alias("o_POSTING_DT"),
    )

    # FIL_POSTABLE: NOT ISNULL(o_TOTAL_AMOUNT) AND o_TOTAL_AMOUNT <> 0
    postable_df = exp_journal.filter(
        F.col("o_TOTAL_AMOUNT").isNotNull()
        & (F.col("o_TOTAL_AMOUNT") != F.lit(Decimal("0.00")).cast(DecimalType(14, 2)))
    )

    zero_dec = F.lit(Decimal("0.00")).cast(DecimalType(14, 2))
    null_credit_note = F.lit(None).cast(LongType())
    inv_num_nonnull = F.coalesce(F.col("INVOICE_NUMBER"), F.lit(""))

    # RTR_POSTING -> EXP_AR_DEBIT -> GL_JOURNAL_LINE (TARGETLOADORDER = 1)
    ar_debit = _lookup_branch(postable_df, lkp_gl, "1200").select(
        F.lit(1).alias("_branch_ord"),
        F.col("_row_ord"),
        F.col("INVOICE_ID"),
        null_credit_note.alias("CREDIT_NOTE_ID"),
        F.col("_lkp_gl_account_id").alias("GL_ACCOUNT_ID"),
        F.col("o_POSTING_DT").alias("POSTING_DT"),
        F.col("o_CURRENCY_CD").alias("CURRENCY_CD"),
        F.col("o_TOTAL_AMOUNT").alias("DEBIT_AMOUNT"),
        zero_dec.alias("CREDIT_AMOUNT"),
        F.substring(F.concat(F.lit("Accounts receivable "), inv_num_nonnull), 1, 120).alias(
            "DESCRIPTION"
        ),
    )

    # RTR_POSTING -> EXP_REVENUE_CREDIT -> GL_JOURNAL_LINE1 (TARGETLOADORDER = 2)
    rev_credit = _lookup_branch(postable_df, lkp_gl, "2300").select(
        F.lit(2).alias("_branch_ord"),
        F.col("_row_ord"),
        F.col("INVOICE_ID"),
        null_credit_note.alias("CREDIT_NOTE_ID"),
        F.col("_lkp_gl_account_id").alias("GL_ACCOUNT_ID"),
        F.col("o_POSTING_DT").alias("POSTING_DT"),
        F.col("o_CURRENCY_CD").alias("CURRENCY_CD"),
        zero_dec.alias("DEBIT_AMOUNT"),
        F.col("o_NET_AMOUNT").alias("CREDIT_AMOUNT"),
        F.substring(F.concat(F.lit("Deferred revenue "), inv_num_nonnull), 1, 120).alias(
            "DESCRIPTION"
        ),
    )

    # RTR_POSTING (TAX_CREDIT: o_TAX_AMOUNT <> 0) -> EXP_TAX_CREDIT -> GL_JOURNAL_LINE2 (TARGETLOADORDER = 3)
    tax_postable = postable_df.filter(
        F.col("o_TAX_AMOUNT").isNotNull() & (F.col("o_TAX_AMOUNT") != zero_dec)
    )
    tax_credit = _lookup_branch(tax_postable, lkp_gl, "2200").select(
        F.lit(3).alias("_branch_ord"),
        F.col("_row_ord"),
        F.col("INVOICE_ID"),
        null_credit_note.alias("CREDIT_NOTE_ID"),
        F.col("_lkp_gl_account_id").alias("GL_ACCOUNT_ID"),
        F.col("o_POSTING_DT").alias("POSTING_DT"),
        F.col("o_CURRENCY_CD").alias("CURRENCY_CD"),
        zero_dec.alias("DEBIT_AMOUNT"),
        F.col("o_TAX_AMOUNT").alias("CREDIT_AMOUNT"),
        F.substring(F.concat(F.lit("Sales tax payable "), inv_num_nonnull), 1, 120).alias(
            "DESCRIPTION"
        ),
    )

    combined = ar_debit.unionByName(rev_credit).unionByName(tax_credit).cache()
    try:
        row_count = combined.count()

        # SEQ_GL_JOURNAL_LINE (Start Value=1, Current Value=8000000000001, Increment=1, Reset=NO)
        seq_start = allocate_sequence_start(
            config,
            SEQ_NAME,
            row_count,
            start_value=SEQ_INITIAL_VALUE,
            increment=SEQ_INCREMENT,
        )

        seq_win = Window.orderBy("_branch_ord", "_row_ord")
        out_df = combined.withColumn(
            "JOURNAL_LINE_ID",
            F.lit(seq_start).cast(LongType())
            + (F.row_number().over(seq_win) - F.lit(1)).cast(LongType())
            * F.lit(SEQ_INCREMENT).cast(LongType()),
        ).select(*TARGET_COLUMNS)

        # Pre SQL on GL_JOURNAL_LINE:
        # DELETE FROM SFX_BILLING.GL_JOURNAL_LINE
        #  WHERE CREDIT_NOTE_ID IS NULL
        #    AND INVOICE_ID IN (SELECT CAST(INVOICE_ID AS BIGINT)
        #                         FROM SFX_BILLING.STG_INVOICE_HDR
        #                        WHERE TOTAL_AMOUNT IS NOT NULL AND TOTAL_AMOUNT <> 0)
        if delta_exists(config, TARGET_SCHEMA, TARGET_TABLE):
            delete_keys = (
                stg_df.filter(
                    F.col("TOTAL_AMOUNT").isNotNull()
                    & (F.col("TOTAL_AMOUNT").cast(DecimalType(14, 2)) != zero_dec)
                )
                .select(F.col("INVOICE_ID").cast(LongType()).alias("INVOICE_ID"))
                .distinct()
            )
            dt = DeltaTable.forPath(spark, config.table_path(TARGET_SCHEMA, TARGET_TABLE))
            (
                dt.alias("t")
                .merge(
                    delete_keys.alias("s"),
                    "t.INVOICE_ID = s.INVOICE_ID AND t.CREDIT_NOTE_ID IS NULL",
                )
                .whenMatchedDelete()
                .execute()
            )
            rows_written = write_delta(
                out_df, config, TARGET_SCHEMA, TARGET_TABLE, mode="append"
            )
        else:
            rows_written = write_delta(
                out_df, config, TARGET_SCHEMA, TARGET_TABLE, mode="overwrite"
            )
    finally:
        combined.unpersist()

    return {
        "mapping": MAPPING_NAME,
        "folder": FOLDER,
        "workflow": WORKFLOW,
        "session": SESSION_NAME,
        "session_disabled": SESSION_DISABLED,
        "target_table": f"{TARGET_SCHEMA}.{TARGET_TABLE}",
        "rows_written": rows_written,
        "rejected_rows": 0,
        "sequence_start": seq_start,
        "sequence_next": seq_start + rows_written * SEQ_INCREMENT,
    }


if __name__ == "__main__":
    cfg = PipelineConfig()
    spark_session = get_spark("m_sfx_gl_journal_line")
    try:
        result = run(spark_session, cfg)
        print(json.dumps(result, indent=2))
    finally:
        spark_session.stop()
