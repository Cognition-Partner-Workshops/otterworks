"""Parity and behavioral tests for Informatica mapping m_SFX_DOCUMENT."""

from __future__ import annotations

import datetime as dt

from pyspark.sql.types import DateType, LongType, StringType, StructField, StructType

from databricks.common.parity import assert_parity, df_to_dicts, read_pg_table
from databricks.common.runtime import read_delta, write_delta
from databricks.pipelines.informatica.sfx_content import m_sfx_document

STG_DOCUMENT_SCHEMA = StructType([
    StructField("DOCUMENT_ID", LongType(), True),
    StructField("FOLDER_ID", LongType(), True),
    StructField("OWNER_USER_ID", LongType(), True),
    StructField("CUSTOMER_ID", LongType(), True),
    StructField("DOCUMENT_NAME", StringType(), True),
    StructField("CREATED_DT", DateType(), True),
    StructField("STATUS_CD", StringType(), True),
    StructField("FILE_TYPE", StringType(), True),
])

APP_USER_SCHEMA = StructType([
    StructField("USER_ID", LongType(), False),
    StructField("DISPLAY_NAME", StringType(), True),
    StructField("EMAIL", StringType(), True),
    StructField("STATUS_CD", StringType(), True),
    StructField("CREATED_DT", DateType(), True),
])


def _seed_delta_from_pg(spark, config, conn, schema: str, table: str, struct: StructType) -> int:
    rows = read_pg_table(conn, schema, table)
    cols = [f.name for f in struct.fields]
    tuples = [tuple(r.get(c) for c in cols) for r in rows]
    df = spark.createDataFrame(tuples, schema=struct)
    return write_delta(df, config, schema, table, mode="overwrite")


def test_m_sfx_document_parity_against_oracle(spark, infa_oracle, infa_config):
    """Exact row-for-row, column-for-column parity against PowerCenter emulator oracle."""
    infa_oracle["run_workflow"]("SFX_CONTENT", "wf_SFX_CONTENT_DAILY")

    # Seed upstream relational Delta tables from the oracle PostgreSQL tables
    _seed_delta_from_pg(
        spark, infa_config, infa_oracle["conn"], "sfx_users", "app_user", APP_USER_SCHEMA
    )
    stg_count = _seed_delta_from_pg(
        spark, infa_config, infa_oracle["conn"], "sfx_documents", "stg_document", STG_DOCUMENT_SCHEMA
    )
    assert stg_count > 0

    metrics = m_sfx_document.run(spark, infa_config)

    oracle_rows = read_pg_table(infa_oracle["conn"], "sfx_documents", "document")
    target_rows = df_to_dicts(read_delta(spark, infa_config, "sfx_documents", "document"))

    assert len(oracle_rows) > 0
    assert metrics["mapping"] == "m_SFX_DOCUMENT"
    assert metrics["session_disabled"] is False
    assert metrics["rows_inserted"] == len(oracle_rows)
    assert metrics["rows_updated"] == 0
    assert metrics["rejected_rows"] == 0
    assert_parity(oracle_rows, target_rows, key_cols=["DOCUMENT_ID"])


def test_m_sfx_document_rerun_idempotency_and_upsert(spark, infa_oracle, infa_config):
    """Verify rerun idempotency, DD_UPDATE vs DD_INSERT, and unknown-owner filtering."""
    infa_oracle["run_workflow"]("SFX_CONTENT", "wf_SFX_CONTENT_DAILY")

    _seed_delta_from_pg(
        spark, infa_config, infa_oracle["conn"], "sfx_users", "app_user", APP_USER_SCHEMA
    )
    _seed_delta_from_pg(
        spark, infa_config, infa_oracle["conn"], "sfx_documents", "stg_document", STG_DOCUMENT_SCHEMA
    )

    first = m_sfx_document.run(spark, infa_config)
    oracle_rows = read_pg_table(infa_oracle["conn"], "sfx_documents", "document")
    assert first["rows_inserted"] == len(oracle_rows)

    # Re-run on identical STG_DOCUMENT: all rows should update in place, zero inserts
    second = m_sfx_document.run(spark, infa_config)
    assert second["rows_inserted"] == 0
    assert second["rows_updated"] == len(oracle_rows)
    target_after_rerun = df_to_dicts(read_delta(spark, infa_config, "sfx_documents", "document"))
    assert_parity(oracle_rows, target_after_rerun, key_cols=["DOCUMENT_ID"])

    # Prepare an incremental staging batch:
    # 1) Update an existing document (known owner) -> DD_UPDATE
    # 2) Insert a brand-new document (known owner) -> DD_INSERT
    # 3) Row with unknown OWNER_USER_ID -> filtered out by FIL_KNOWN_OWNER
    # 4) Row with NULL OWNER_USER_ID -> filtered out by FIL_KNOWN_OWNER
    sample = oracle_rows[0]
    existing_doc_id = sample["DOCUMENT_ID"]
    known_owner_id = sample["OWNER_USER_ID"]
    new_doc_id = max(r["DOCUMENT_ID"] for r in oracle_rows) + 1000

    delta_batch = [
        (
            existing_doc_id,
            sample["FOLDER_ID"],
            known_owner_id,
            sample["CUSTOMER_ID"],
            "Updated document title",
            dt.date(2026, 11, 9),
            "ARCHIVED",
            "PDF",
        ),
        (
            new_doc_id,
            sample["FOLDER_ID"],
            known_owner_id,
            sample["CUSTOMER_ID"],
            "Brand new document",
            dt.date(2026, 11, 9),
            "ACTIVE",
            "DOCX",
        ),
        (
            new_doc_id + 1,
            sample["FOLDER_ID"],
            999999999,
            sample["CUSTOMER_ID"],
            "Orphan owner document",
            dt.date(2026, 11, 9),
            "ACTIVE",
            "MD",
        ),
        (
            new_doc_id + 2,
            sample["FOLDER_ID"],
            None,
            sample["CUSTOMER_ID"],
            "Null owner document",
            dt.date(2026, 11, 9),
            "ACTIVE",
            "MD",
        ),
    ]
    write_delta(
        spark.createDataFrame(delta_batch, schema=STG_DOCUMENT_SCHEMA),
        infa_config,
        "sfx_documents",
        "stg_document",
        mode="overwrite",
    )

    third = m_sfx_document.run(spark, infa_config)
    assert third["rows_read"] == 4
    assert third["rows_filtered_out"] == 2
    assert third["rows_inserted"] == 1
    assert third["rows_updated"] == 1
    assert third["rejected_rows"] == 0

    final_rows = {
        r["DOCUMENT_ID"]: r
        for r in df_to_dicts(read_delta(spark, infa_config, "sfx_documents", "document"))
    }
    # Truncate is NO, so all prior rows persist plus 1 new row
    assert len(final_rows) == len(oracle_rows) + 1
    assert final_rows[existing_doc_id]["DOCUMENT_NAME"] == "Updated document title"
    assert final_rows[existing_doc_id]["STATUS_CD"].rstrip() == "ARCHIVED"
    assert final_rows[new_doc_id]["DOCUMENT_NAME"] == "Brand new document"
    assert (new_doc_id + 1) not in final_rows
    assert (new_doc_id + 2) not in final_rows


def test_m_sfx_document_null_owner_status_filtered_out(spark, infa_config):
    """If APP_USER has a matching USER_ID with NULL STATUS_CD, FIL_KNOWN_OWNER drops the row."""
    users = [
        (101, "Active User", "active@example.com", "ACTIVE", dt.date(2025, 1, 1)),
        (102, "Null Status User", "null@example.com", None, dt.date(2025, 1, 1)),
    ]
    write_delta(
        spark.createDataFrame(users, schema=APP_USER_SCHEMA),
        infa_config,
        "sfx_users",
        "app_user",
        mode="overwrite",
    )
    docs = [
        (1, 10, 101, 500, "Valid doc", dt.date(2026, 1, 1), "ACTIVE", "PDF"),
        (2, 10, 102, 500, "Owner has null status", dt.date(2026, 1, 1), "ACTIVE", "PDF"),
    ]
    write_delta(
        spark.createDataFrame(docs, schema=STG_DOCUMENT_SCHEMA),
        infa_config,
        "sfx_documents",
        "stg_document",
        mode="overwrite",
    )

    metrics = m_sfx_document.run(spark, infa_config)
    assert metrics["rows_read"] == 2
    assert metrics["rows_filtered_out"] == 1
    assert metrics["rows_inserted"] == 1

    actual = df_to_dicts(read_delta(spark, infa_config, "sfx_documents", "document"))
    assert [r["DOCUMENT_ID"] for r in actual] == [1]
