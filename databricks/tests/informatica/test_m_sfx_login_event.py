"""Parity and behavioral tests for Informatica mapping m_SFX_LOGIN_EVENT."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from databricks.common.parity import assert_parity, df_to_dicts, read_pg_table
from databricks.common.runtime import PipelineConfig, read_delta
from databricks.pipelines.informatica.sfx_content.m_sfx_login_event import (
    SESSION_DISABLED,
    run,
)


def test_m_sfx_login_event_parity_against_oracle(spark, infa_oracle, infa_config):
    assert SESSION_DISABLED is False

    infa_oracle["run_workflow"](
        "SFX_CONTENT",
        "wf_SFX_CONTENT_DAILY",
        mappings="m_SFX_LOGIN_EVENT",
    )
    oracle_rows = read_pg_table(infa_oracle["conn"], "sfx_users", "login_event")

    metrics = run(spark, infa_config)
    target_rows = df_to_dicts(read_delta(spark, infa_config, "sfx_users", "login_event"))

    res = assert_parity(oracle_rows, target_rows, key_cols=["LOGIN_ID"])
    assert res.passed
    assert res.oracle_count == res.target_count > 0
    assert metrics["mapping"] == "m_SFX_LOGIN_EVENT"
    assert metrics["target_table"] == "sfx_users.login_event"
    assert metrics["rows_written"] == res.target_count
    assert metrics["rejected_rows"] == 0
    assert metrics["default_dropped_rows"] > 0
    assert all(r["RESULT_CD"].strip() != "TIMEOUT" for r in target_rows)


def test_m_sfx_login_event_rerun_idempotency_upsert_and_params(spark, infa_config, tmp_path):
    first_metrics = run(spark, infa_config)
    first_rows = df_to_dicts(read_delta(spark, infa_config, "sfx_users", "login_event"))

    # Rerun on identical landing file must be idempotent (Update else Insert on LOGIN_ID).
    rerun_metrics = run(spark, infa_config)
    rerun_rows = df_to_dicts(read_delta(spark, infa_config, "sfx_users", "login_event"))
    assert_parity(first_rows, rerun_rows, key_cols=["LOGIN_ID"])
    assert rerun_metrics["rows_written"] == first_metrics["rows_written"]

    # Incremental batch with $$LOAD_DATE override testing:
    # - update of existing PK (61000001) with whitespace/case normalization
    # - inserts into both SUCCESS and FAILURE router branches
    # - DEFAULT1 drop for TIMEOUT and NULL RESULT_CD
    # - reject handling for NULL LOGIN_ID
    inc_landing = tmp_path / "inc_landing" / "users" / "LOGIN_EVENT"
    inc_landing.mkdir(parents=True, exist_ok=True)
    (inc_landing / "20261110.psv").write_text(
        "\n".join([
            "61000001|500066|2026-11-10 09:00:00| locked |  mobile  ",
            "61009001|500001|2026-11-10 10:15:30|success|web",
            "61009002|500002|2026-11-10 11:20:45| mfa_failed |ios",
            "61009003|500003|2026-11-10 12:00:00|TIMEOUT|api",
            "61009004|500004|2026-11-10 12:05:00||api",
            "|500005|2026-11-10 12:10:00|SUCCESS|web",
        ])
        + "\n",
        encoding="utf-8",
    )

    inc_config = PipelineConfig(
        delta_root=infa_config.delta_root,
        landing_dir=str(tmp_path / "inc_landing"),
        load_date="20261109",
        params={"$$LOAD_DATE": "20261110"},
    )
    inc_metrics = run(spark, inc_config)

    assert inc_metrics["source_rows"] == 6
    assert inc_metrics["success_rows"] == 1
    assert inc_metrics["failure_rows"] == 2
    assert inc_metrics["default_dropped_rows"] == 2
    assert inc_metrics["rejected_rows"] == 1

    final_rows = df_to_dicts(read_delta(spark, inc_config, "sfx_users", "login_event"))
    by_id = {r["LOGIN_ID"]: r for r in final_rows}

    assert len(final_rows) == len(first_rows) + 2
    assert by_id[61000001]["RESULT_CD"] == "LOCKED"
    assert by_id[61000001]["CLIENT_TYPE"] == "MOBILE"
    assert by_id[61000001]["LOGIN_TS"] == dt.datetime(2026, 11, 10, 9, 0, 0)
    assert by_id[61009001]["RESULT_CD"] == "SUCCESS"
    assert by_id[61009001]["CLIENT_TYPE"] == "WEB"
    assert by_id[61009002]["RESULT_CD"] == "MFA_FAILED"
    assert by_id[61009002]["CLIENT_TYPE"] == "IOS"
    assert 61009003 not in by_id
    assert 61009004 not in by_id

    reject_path = Path(inc_config.reject_path("login_event1.bad"))
    assert (reject_path / "_delta_log").is_dir()
    rejects = spark.read.format("delta").load(str(reject_path)).collect()
    assert len(rejects) == 1
    assert rejects[0]["USER_ID"] == 500005
