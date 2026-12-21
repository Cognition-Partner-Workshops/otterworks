"""Parity tests for the `users` batch of legacy Spark jobs converted to PySpark + Delta Lake."""

from __future__ import annotations

import csv
import datetime as dt
import math
import runpy
import sys
from collections import defaultdict
from pathlib import Path

from databricks.common.parity import assert_parity, df_to_dicts
from databricks.common.runtime import PipelineConfig, read_delta
from databricks.pipelines.spark.users import (
    team_graph_components,
    user_pref_json_flatten,
    users_active_daily,
    users_login_useragent_parse,
    users_risk_score,
    users_team_rollup,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
LEGACY_PY_DIR = REPO_ROOT / "etl" / "spark" / "jobs" / "py"


def _run_legacy_python_job(spark, spark_fixture_dir: Path, lake_dir: Path, job_name: str, monkeypatch):
    """Execute a legacy Python Spark job unmodified against spark_fixture_dir into a temp Parquet lake."""
    if str(LEGACY_PY_DIR) not in sys.path:
        sys.path.insert(0, str(LEGACY_PY_DIR))

    import common.runtime as legacy_runtime  # noqa: E402

    monkeypatch.setenv("LANDING_DIR", str(spark_fixture_dir))
    monkeypatch.setenv("LAKE_DIR", str(lake_dir))
    monkeypatch.setattr(legacy_runtime, "session", lambda _name: spark)
    monkeypatch.setattr(
        legacy_runtime,
        "save",
        lambda frame, area, name, jdbc_table=None, mode="overwrite": frame.write.mode(mode).parquet(
            str(lake_dir / area / name)
        ),
    )
    monkeypatch.setattr(spark, "stop", lambda: None)

    runpy.run_path(str(LEGACY_PY_DIR / f"{job_name}.py"), run_name="__main__")
    return spark.read.parquet(str(lake_dir / "users" / job_name))


def _make_config(tmp_path: Path, spark_fixture_dir: Path) -> PipelineConfig:
    return PipelineConfig(
        delta_root=str(tmp_path / "delta"),
        landing_dir=str(spark_fixture_dir),
    )


def test_users_active_daily_parity(spark, spark_fixture_dir, tmp_path, monkeypatch):
    legacy_df = _run_legacy_python_job(spark, spark_fixture_dir, tmp_path / "legacy_lake", "users_active_daily", monkeypatch)
    cfg = _make_config(tmp_path, spark_fixture_dir)

    meta = users_active_daily.run(spark, cfg)
    assert meta["job"] == "users_active_daily"
    assert meta["domain"] == "users"
    assert meta["target_schema"] == "sfx_spark_users"
    assert meta["target_table"] == "users_active_daily"
    assert meta["rows_written"] > 0

    delta_df = read_delta(spark, cfg, "sfx_spark_users", "users_active_daily")
    assert delta_df.count() == meta["rows_written"]
    assert_parity(df_to_dicts(legacy_df), df_to_dicts(delta_df), key_cols=["ACTIVITY_DATE"])


def test_users_team_rollup_parity(spark, spark_fixture_dir, tmp_path, monkeypatch):
    legacy_df = _run_legacy_python_job(spark, spark_fixture_dir, tmp_path / "legacy_lake", "users_team_rollup", monkeypatch)
    cfg = _make_config(tmp_path, spark_fixture_dir)

    meta = users_team_rollup.run(spark, cfg)
    assert meta["job"] == "users_team_rollup"
    assert meta["domain"] == "users"
    assert meta["target_schema"] == "sfx_spark_users"
    assert meta["target_table"] == "users_team_rollup"
    assert meta["rows_written"] > 0

    delta_df = read_delta(spark, cfg, "sfx_spark_users", "users_team_rollup")
    assert delta_df.count() == meta["rows_written"]
    assert_parity(df_to_dicts(legacy_df), df_to_dicts(delta_df), key_cols=["TEAM_ID"])


def test_users_login_useragent_parse_parity(spark, spark_fixture_dir, tmp_path, monkeypatch):
    legacy_df = _run_legacy_python_job(
        spark, spark_fixture_dir, tmp_path / "legacy_lake", "users_login_useragent_parse", monkeypatch
    )
    cfg = _make_config(tmp_path, spark_fixture_dir)

    meta = users_login_useragent_parse.run(spark, cfg)
    assert meta["job"] == "users_login_useragent_parse"
    assert meta["domain"] == "users"
    assert meta["target_schema"] == "sfx_spark_users"
    assert meta["target_table"] == "users_login_useragent_parse"
    assert meta["rows_written"] == 2000

    delta_df = read_delta(spark, cfg, "sfx_spark_users", "users_login_useragent_parse")
    assert delta_df.count() == meta["rows_written"]
    assert_parity(df_to_dicts(legacy_df), df_to_dicts(delta_df), key_cols=["LOGIN_EVENT_ID"])


def test_user_pref_json_flatten_parity(spark, spark_fixture_dir, tmp_path, monkeypatch):
    legacy_df = _run_legacy_python_job(
        spark, spark_fixture_dir, tmp_path / "legacy_lake", "user_pref_json_flatten", monkeypatch
    )
    cfg = _make_config(tmp_path, spark_fixture_dir)

    meta = user_pref_json_flatten.run(spark, cfg)
    assert meta["job"] == "user_pref_json_flatten"
    assert meta["domain"] == "users"
    assert meta["target_schema"] == "sfx_spark_users"
    assert meta["target_table"] == "user_pref_json_flatten"
    assert meta["rows_written"] == 2000

    delta_df = read_delta(spark, cfg, "sfx_spark_users", "user_pref_json_flatten")
    assert delta_df.count() == meta["rows_written"]
    assert_parity(df_to_dicts(legacy_df), df_to_dicts(delta_df), key_cols=["USER_PREF_ID"])


def test_users_risk_score_scala_parity(spark, spark_fixture_dir, tmp_path):
    """Verify exact row-for-row parity against independent Python reference of UsersRiskScore.scala."""
    cfg = _make_config(tmp_path, spark_fixture_dir)

    meta = users_risk_score.run(spark, cfg)
    assert meta["job"] == "users_risk_score"
    assert meta["domain"] == "users"
    assert meta["target_schema"] == "sfx_spark_users"
    assert meta["target_table"] == "users_risk_score"
    assert meta["rows_written"] == 2000

    delta_df = read_delta(spark, cfg, "sfx_spark_users", "users_risk_score")
    assert dict(delta_df.dtypes)["RISK_SCORE"] == "double"

    expected_rows = []
    for psv_path in sorted((spark_fixture_dir / "users" / "USER_ACTIVITY_DAILY").glob("*.psv")):
        with psv_path.open(encoding="utf-8") as fh:
            for row in csv.DictReader(fh, delimiter="|"):
                logins = int(row["LOGIN_COUNT"])
                actions = int(row["ACTION_COUNT"])
                risk_score = 1.0 / (1.0 + math.exp(-(-2.1 + logins * 0.0004 - actions * 0.0001)))
                expected_rows.append(
                    {
                        "USER_ACTIVITY_ID": int(row["USER_ACTIVITY_ID"]),
                        "USER_ID": int(row["USER_ID"]),
                        "ACTIVITY_DATE": dt.date.fromisoformat(row["ACTIVITY_DATE"]),
                        "LOGIN_COUNT": logins,
                        "ACTION_COUNT": actions,
                        "RISK_SCORE": risk_score,
                    }
                )

    actual_rows = df_to_dicts(delta_df)
    assert len(actual_rows) == len(expected_rows) == 2000
    assert_parity(expected_rows, actual_rows, key_cols=["USER_ACTIVITY_ID"], float_tol=1e-6)


def _reference_connected_components(team_ids: set[int], memberships: list[tuple[int, int]]) -> list[dict[str, int]]:
    """Independent union-find reference matching TeamGraphComponents.scala semantics."""
    nodes = set(team_ids)
    by_user: dict[int, list[int]] = defaultdict(list)
    for team_id, user_id in memberships:
        nodes.add(team_id)
        by_user[user_id].append(team_id)

    parent = {n: n for n in nodes}

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            lo, hi = (ra, rb) if ra < rb else (rb, ra)
            parent[hi] = lo

    for teams in by_user.values():
        first = teams[0]
        for other in teams[1:]:
            union(first, other)

    return [{"TEAM_ID": n, "COMPONENT_ID": find(n)} for n in sorted(nodes)]


def test_team_graph_components_scala_parity(spark, spark_fixture_dir, tmp_path):
    """Verify exact row-for-row parity against independent union-find reference of TeamGraphComponents.scala."""
    cfg = _make_config(tmp_path, spark_fixture_dir)

    meta = team_graph_components.run(spark, cfg)
    assert meta["job"] == "team_graph_components"
    assert meta["domain"] == "users"
    assert meta["target_schema"] == "sfx_spark_users"
    assert meta["target_table"] == "team_graph_components"
    assert meta["rows_written"] > 0

    delta_df = read_delta(spark, cfg, "sfx_spark_users", "team_graph_components")
    assert dict(delta_df.dtypes) == {"TEAM_ID": "bigint", "COMPONENT_ID": "bigint"}

    team_ids: set[int] = set()
    for psv_path in sorted((spark_fixture_dir / "users" / "TEAM").glob("*.psv")):
        with psv_path.open(encoding="utf-8") as fh:
            for row in csv.DictReader(fh, delimiter="|"):
                team_ids.add(int(row["TEAM_ID"]))

    memberships: list[tuple[int, int]] = []
    for psv_path in sorted((spark_fixture_dir / "users" / "TEAM_MEMBER").glob("*.psv")):
        with psv_path.open(encoding="utf-8") as fh:
            for row in csv.DictReader(fh, delimiter="|"):
                memberships.append((int(row["TEAM_ID"]), int(row["USER_ID"])))

    expected_rows = _reference_connected_components(team_ids, memberships)
    actual_rows = df_to_dicts(delta_df)
    assert len(actual_rows) == len(expected_rows)
    assert_parity(expected_rows, actual_rows, key_cols=["TEAM_ID"])


def test_team_graph_components_multihop(spark):
    """Verify multi-hop iterative label propagation converges to the minimum TEAM_ID per component."""
    teams_df = spark.createDataFrame([(10,), (20,), (30,), (5,), (99,)], ["TEAM_ID"])
    members_df = spark.createDataFrame(
        [
            (10, 1001),
            (20, 1001),
            (20, 1002),
            (30, 1002),
            (30, 1003),
            (5, 1003),
            (50, 2001),
            (60, 2001),
        ],
        ["TEAM_ID", "USER_ID"],
    )
    actual = df_to_dicts(team_graph_components.compute_components(teams_df, members_df))
    expected = _reference_connected_components(
        {10, 20, 30, 5, 99},
        [(10, 1001), (20, 1001), (20, 1002), (30, 1002), (30, 1003), (5, 1003), (50, 2001), (60, 2001)],
    )
    assert_parity(expected, actual, key_cols=["TEAM_ID"])
