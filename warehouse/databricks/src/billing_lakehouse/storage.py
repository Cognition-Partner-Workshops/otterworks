"""Delta Lake read/write helpers supporting both local Delta paths and Databricks Unity Catalog."""

from __future__ import annotations

from pathlib import Path

from delta.tables import DeltaTable
from pyspark.sql import DataFrame, SparkSession

from billing_lakehouse.config import LakehouseConfig


def ensure_schemas(spark: SparkSession, cfg: LakehouseConfig) -> None:
    if cfg.use_unity_catalog and cfg.catalog:
        spark.sql(f"CREATE CATALOG IF NOT EXISTS `{cfg.catalog}`")
        for schema in (cfg.bronze_schema, cfg.silver_schema, cfg.gold_schema):
            spark.sql(f"CREATE SCHEMA IF NOT EXISTS `{cfg.catalog}`.`{schema}`")
    else:
        for layer in ("bronze", "silver", "gold"):
            (cfg.lakehouse_dir / layer).mkdir(parents=True, exist_ok=True)


def table_exists(spark: SparkSession, cfg: LakehouseConfig, layer: str, name: str) -> bool:
    if cfg.use_unity_catalog:
        return spark.catalog.tableExists(cfg.fq_table(layer, name))
    path = cfg.table_path(layer, name)
    return Path(path).exists() and DeltaTable.isDeltaTable(spark, path)


def read_delta(spark: SparkSession, cfg: LakehouseConfig, layer: str, name: str) -> DataFrame:
    if cfg.use_unity_catalog:
        return spark.table(cfg.fq_table(layer, name))
    return spark.read.format("delta").load(cfg.table_path(layer, name))


def write_delta(
    df: DataFrame,
    cfg: LakehouseConfig,
    layer: str,
    name: str,
    mode: str = "overwrite",
    overwrite_schema: bool = True,
) -> None:
    writer = df.write.format("delta").mode(mode)
    if mode == "overwrite" and overwrite_schema:
        writer = writer.option("overwriteSchema", "true")
    if cfg.use_unity_catalog:
        writer.saveAsTable(cfg.fq_table(layer, name))
    else:
        writer.save(cfg.table_path(layer, name))


def get_delta_table(spark: SparkSession, cfg: LakehouseConfig, layer: str, name: str) -> DeltaTable:
    if cfg.use_unity_catalog:
        return DeltaTable.forName(spark, cfg.fq_table(layer, name))
    return DeltaTable.forPath(spark, cfg.table_path(layer, name))
