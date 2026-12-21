"""Row-for-row parity and behavioral tests for m_SFX_TEAM_MEMBER (SFX_CONTENT)."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from databricks.common.parity import assert_parity, df_to_dicts, read_pg_table
from databricks.common.runtime import PipelineConfig, read_delta
from databricks.pipelines.informatica.sfx_content import m_sfx_team_member

REPO_ROOT = Path(__file__).resolve().parents[3]
INFA_ESTATE = REPO_ROOT / "etl" / "informatica"


def _run_oracle_session():
    from runner.repo import Repository
    from runner.workflow import Integration

    repo = Repository(str(INFA_ESTATE / "repository"))
    params = [str(INFA_ESTATE / "params" / "sfx_d1110_daily.par")]
    return Integration(repo, params).run_session(
        "SFX_CONTENT",
        "wf_SFX_CONTENT_DAILY",
        "s_m_SFX_TEAM_MEMBER",
        run_id=1,
    )


def test_m_sfx_team_member_disabled_in_workflow(infa_oracle):
    """s_m_SFX_TEAM_MEMBER is disabled (ISENABLED=NO) in wf_SFX_CONTENT_DAILY.XML."""
    assert m_sfx_team_member.SESSION_DISABLED is True

    status, _ = infa_oracle["run_workflow"](
        "SFX_CONTENT",
        "wf_SFX_CONTENT_DAILY",
        mappings="m_SFX_TEAM_MEMBER",
    )
    assert status == "SUCCEEDED"
    workflow_rows = read_pg_table(infa_oracle["conn"], "sfx_users", "team_member")
    assert workflow_rows == []


def test_m_sfx_team_member_oracle_parity(spark, infa_oracle, infa_config):
    """Direct session execution of s_m_SFX_TEAM_MEMBER matches PySpark/Delta row-for-row."""
    status, record, _ = _run_oracle_session()
    assert status == "SUCCEEDED"
    assert record["SUCCESSFUL_ROWS"] == 126

    oracle_rows = read_pg_table(infa_oracle["conn"], "sfx_users", "team_member")
    assert len(oracle_rows) == 126

    metrics = m_sfx_team_member.run(spark, infa_config)
    assert metrics["mapping"] == "m_SFX_TEAM_MEMBER"
    assert metrics["target_table"] == "sfx_users.team_member"
    assert metrics["session_disabled"] is True
    assert metrics["rows_written"] == 126
    assert metrics["rejected_rows"] == 0

    target_rows = df_to_dicts(read_delta(spark, infa_config, "sfx_users", "team_member"))
    assert_parity(oracle_rows, target_rows, key_cols=["TEAM_MEMBER_ID"])


def test_m_sfx_team_member_rerun_idempotency_upsert_and_rejects(spark, infa_config, tmp_path):
    """Verify idempotent rerun, Update-else-Insert upsert, $$LOAD_DATE override, trimming/upper, and NULL-PK rejects."""
    first = m_sfx_team_member.run(spark, infa_config)
    second = m_sfx_team_member.run(spark, infa_config)
    assert first["rows_written"] == 126
    assert second["rows_written"] == 126

    baseline = df_to_dicts(read_delta(spark, infa_config, "sfx_users", "team_member"))
    assert len(baseline) == 126

    # Prepare a second landing file for $$LOAD_DATE=20261110 with:
    # - update to existing PK 720001 (padded lowercase ROLE_CD)
    # - insert of new PK 729999 (padded mixed-case ROLE_CD)
    # - reject row with NULL TEAM_MEMBER_ID
    delta_landing = tmp_path / "landing_override"
    feed_dir = delta_landing / "users" / "TEAM_MEMBER"
    feed_dir.mkdir(parents=True, exist_ok=True)
    (feed_dir / "20261110.psv").write_text(
        "\n".join(
            [
                "720001|800|500001|  owner  |2026-11-10",
                "729999|839|500126|  Member |2026-11-10",
                "|800|500002|GUEST|2026-11-10",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    override_cfg = PipelineConfig(
        delta_root=infa_config.delta_root,
        landing_dir=str(delta_landing),
        load_date="20261109",
        params={"$$LOAD_DATE": "20261110"},
    )
    metrics = m_sfx_team_member.run(spark, override_cfg)
    assert metrics["rows_read"] == 3
    assert metrics["rows_written"] == 2
    assert metrics["rejected_rows"] == 1

    after = {
        r["TEAM_MEMBER_ID"]: r
        for r in df_to_dicts(read_delta(spark, override_cfg, "sfx_users", "team_member"))
    }
    assert len(after) == 127
    assert after[720001]["ROLE_CD"] == "OWNER"
    assert after[720001]["JOINED_DT"] == dt.date(2026, 11, 10)
    assert after[729999]["ROLE_CD"] == "MEMBER"
    assert after[729999]["TEAM_ID"] == 839
    assert after[729999]["USER_ID"] == 500126

    reject_df = spark.read.format("delta").load(override_cfg.reject_path("team_member1.bad"))
    assert reject_df.count() == 1
