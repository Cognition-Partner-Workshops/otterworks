"""Smoke tests for shared Databricks PySpark + Delta Lake runtime and parity helpers."""

from __future__ import annotations

from databricks.common.parity import assert_parity, df_to_dicts
from databricks.common.runtime import (
    PipelineConfig,
    allocate_sequence_start,
    merge_delta,
    read_delta,
    read_spark_landing,
    write_delta,
)


def test_delta_write_merge_and_sequence(spark, tmp_path):
    cfg = PipelineConfig(delta_root=str(tmp_path / "delta"))
    df1 = spark.createDataFrame([(1, "alpha"), (2, "beta")], ["ID", "NAME"])
    write_delta(df1, cfg, "sfx_test", "sample")

    df2 = spark.createDataFrame([(2, "beta2"), (3, "gamma")], ["ID", "NAME"])
    merge_delta(spark, df2, cfg, "sfx_test", "sample", key_cols=["ID"])

    actual = df_to_dicts(read_delta(spark, cfg, "sfx_test", "sample"))
    expected = [{"ID": 1, "NAME": "alpha"}, {"ID": 2, "NAME": "beta2"}, {"ID": 3, "NAME": "gamma"}]
    assert_parity(expected, actual, key_cols=["ID"])

    s1 = allocate_sequence_start(cfg, "SEQ_DEMO", 5, start_value=100)
    s2 = allocate_sequence_start(cfg, "SEQ_DEMO", 3, start_value=100)
    assert (s1, s2) == (100, 105)


def test_spark_fixture_landing_readable(spark, spark_fixture_dir, tmp_path):
    cfg = PipelineConfig(delta_root=str(tmp_path / "delta"), landing_dir=str(spark_fixture_dir))
    plans = read_spark_landing(spark, cfg, "PLAN_CATALOG")
    assert plans.count() == 12
