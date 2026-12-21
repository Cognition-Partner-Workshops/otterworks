"""Shared PySpark + Delta Lake runtime for local verification and Databricks Asset Bundle execution."""

from __future__ import annotations

import json
import os
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Sequence

from delta import DeltaTable
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql.types import (
    DateType,
    DecimalType,
    LongType,
    StringType,
    StructField,
    StructType,
    TimestampType,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
DATABRICKS_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MAVEN_BASE = "https://maven-central.storage-download.googleapis.com/maven2"
DELTA_ARTIFACTS = (
    "io/delta/delta-spark_2.12/3.2.1/delta-spark_2.12-3.2.1.jar",
    "io/delta/delta-storage/3.2.1/delta-storage-3.2.1.jar",
)

SPARK_TABLES = {
    "billing": {
        "CUSTOMER_ACCOUNT": "CUSTOMER_ID:BIGINT OWNER_USER_ID:BIGINT ACCOUNT_NUMBER:TEXT ACCOUNT_NAME:TEXT CURRENCY_CODE:TEXT COUNTRY:TEXT STATUS:TEXT CREATED_AT:TIMESTAMP",
        "PLAN_CATALOG": "PLAN_ID:BIGINT PLAN_NAME:TEXT MONTHLY_PRICE:DECIMAL(18,2)",
        "SUBSCRIPTION": "SUBSCRIPTION_ID:BIGINT CUSTOMER_ID:BIGINT PLAN_ID:BIGINT START_DATE:DATE END_DATE:DATE STATUS:TEXT",
        "INVOICE_HDR": "INVOICE_ID:BIGINT CUSTOMER_ID:BIGINT INVOICE_NUMBER:TEXT INVOICE_DATE:DATE DUE_DATE:DATE CURRENCY_CODE:TEXT TOTAL_AMOUNT:DECIMAL(18,2) STATUS:TEXT",
        "INVOICE_LINE": "INVOICE_LINE_ID:BIGINT INVOICE_ID:BIGINT PLAN_ID:BIGINT QUANTITY:BIGINT UNIT_PRICE:DECIMAL(18,2) AMOUNT:DECIMAL(18,2)",
        "PAYMENT": "PAYMENT_ID:BIGINT INVOICE_ID:BIGINT CUSTOMER_ID:BIGINT PAYMENT_DATE:DATE AMOUNT:DECIMAL(18,2) STATUS:TEXT",
        "CREDIT_NOTE": "CREDIT_NOTE_ID:BIGINT INVOICE_ID:BIGINT CUSTOMER_ID:BIGINT GL_ACCOUNT_ID:BIGINT POSTING_DATE:DATE CURRENCY_CODE:TEXT AMOUNT:DECIMAL(18,2) REASON:TEXT",
        "TAX_RATE": "TAX_RATE_ID:BIGINT REGION:TEXT RATE:DECIMAL(18,4)",
        "USAGE_DAILY": "USAGE_ID:BIGINT CUSTOMER_ID:BIGINT USAGE_DATE:DATE UNITS:BIGINT AMOUNT:DECIMAL(18,2)",
        "BILLING_ADJ": "BILLING_ADJ_ID:BIGINT CUSTOMER_ID:BIGINT INVOICE_ID:BIGINT AMOUNT:DECIMAL(18,2) REASON:TEXT",
        "GL_ACCOUNT": "GL_ACCOUNT_ID:BIGINT ACCOUNT_CODE:TEXT ACCOUNT_NAME:TEXT ACCOUNT_TYPE:TEXT",
        "GL_JOURNAL_LINE": "GL_JOURNAL_LINE_ID:BIGINT JOURNAL_ID:BIGINT LINE_NO:BIGINT GL_ACCOUNT_ID:BIGINT DEBIT_AMT:DECIMAL(18,2) CREDIT_AMT:DECIMAL(18,2) CURRENCY_CODE:TEXT POSTING_DATE:DATE SOURCE:TEXT CUSTOMER_ID:BIGINT INVOICE_ID:BIGINT",
    },
    "documents": {
        "FOLDER": "FOLDER_ID:BIGINT OWNER_USER_ID:BIGINT PARENT_FOLDER_ID:BIGINT FOLDER_NAME:TEXT",
        "DOCUMENT": "DOCUMENT_ID:BIGINT OWNER_USER_ID:BIGINT FOLDER_ID:BIGINT TITLE:TEXT CREATED_AT:TIMESTAMP STATUS:TEXT",
        "DOC_VERSION": "DOC_VERSION_ID:BIGINT DOCUMENT_ID:BIGINT VERSION_NUMBER:BIGINT BODY:TEXT CREATED_AT:TIMESTAMP",
        "DOC_SHARE": "DOC_SHARE_ID:BIGINT DOCUMENT_ID:BIGINT OWNER_USER_ID:BIGINT SHARED_WITH_USER_ID:BIGINT PERMISSION:TEXT",
        "DOC_TAG": "DOC_TAG_ID:BIGINT DOCUMENT_ID:BIGINT TAG:TEXT",
        "FILE_OBJECT": "FILE_OBJECT_ID:BIGINT DOCUMENT_ID:BIGINT SIZE_BYTES:BIGINT CHECKSUM:TEXT STORAGE_KEY:TEXT",
        "DOC_COMMENT": "DOC_COMMENT_ID:BIGINT DOCUMENT_ID:BIGINT USER_ID:BIGINT BODY:TEXT CREATED_AT:TIMESTAMP",
        "COLLAB_SESSION": "COLLAB_SESSION_ID:BIGINT DOCUMENT_ID:BIGINT USER_ID:BIGINT SESSION_ID:TEXT EVENT_AT:TIMESTAMP",
        "STORAGE_USAGE_DAILY": "STORAGE_USAGE_ID:BIGINT OWNER_USER_ID:BIGINT USAGE_DATE:DATE SIZE_BYTES:BIGINT DOCUMENT_COUNT:BIGINT",
        "SEARCH_INDEX_LOG": "SEARCH_INDEX_LOG_ID:BIGINT DOCUMENT_ID:BIGINT EVENT_AT:TIMESTAMP RAW_LINE:TEXT STATUS:TEXT",
    },
    "users": {
        "APP_USER": "USER_ID:BIGINT EMAIL:TEXT DISPLAY_NAME:TEXT CREATED_AT:TIMESTAMP STATUS:TEXT",
        "USER_PROFILE": "USER_PROFILE_ID:BIGINT USER_ID:BIGINT DEPARTMENT:TEXT COUNTRY:TEXT",
        "TEAM": "TEAM_ID:BIGINT OWNER_USER_ID:BIGINT TEAM_NAME:TEXT",
        "TEAM_MEMBER": "TEAM_MEMBER_ID:BIGINT TEAM_ID:BIGINT USER_ID:BIGINT ROLE:TEXT",
        "ROLE_GRANT": "ROLE_GRANT_ID:BIGINT USER_ID:BIGINT ROLE:TEXT GRANTED_AT:TIMESTAMP",
        "SSO_IDENTITY": "SSO_IDENTITY_ID:BIGINT USER_ID:BIGINT PROVIDER:TEXT EXTERNAL_ID:TEXT",
        "LOGIN_EVENT": "LOGIN_EVENT_ID:BIGINT USER_ID:BIGINT EVENT_AT:TIMESTAMP IP_ADDRESS:TEXT USER_AGENT:TEXT RAW_LINE:TEXT",
        "USER_ACTIVITY_DAILY": "USER_ACTIVITY_ID:BIGINT USER_ID:BIGINT ACTIVITY_DATE:DATE LOGIN_COUNT:BIGINT ACTION_COUNT:BIGINT",
        "USER_PREF": "USER_PREF_ID:BIGINT USER_ID:BIGINT PREF_JSON:TEXT",
        "USER_STATUS_HIST": "USER_STATUS_HIST_ID:BIGINT USER_ID:BIGINT STATUS:TEXT CHANGED_AT:TIMESTAMP",
    },
    "audit": {
        "AUDIT_EVENT": "AUDIT_EVENT_ID:BIGINT ACTOR_USER_ID:BIGINT DOCUMENT_ID:BIGINT EVENT_TYPE:TEXT EVENT_AT:TIMESTAMP DETAILS:TEXT",
        "AUDIT_EVENT_ARCHIVE": "AUDIT_EVENT_ARCHIVE_ID:BIGINT ACTOR_USER_ID:BIGINT DOCUMENT_ID:BIGINT EVENT_TYPE:TEXT EVENT_AT:TIMESTAMP DETAILS:TEXT",
        "ACCESS_REVIEW": "ACCESS_REVIEW_ID:BIGINT USER_ID:BIGINT DOCUMENT_ID:BIGINT REVIEW_DATE:DATE STATUS:TEXT",
        "RETENTION_POLICY": "RETENTION_POLICY_ID:BIGINT POLICY_NAME:TEXT RETENTION_DAYS:BIGINT",
        "DATA_EXPORT_REQ": "DATA_EXPORT_REQ_ID:BIGINT USER_ID:BIGINT REQUESTED_AT:TIMESTAMP STATUS:TEXT",
        "COMPLIANCE_FLAG": "COMPLIANCE_FLAG_ID:BIGINT DOCUMENT_ID:BIGINT USER_ID:BIGINT FLAG_TYPE:TEXT SEVERITY:BIGINT STATUS:TEXT",
        "SECURITY_ALERT": "SECURITY_ALERT_ID:BIGINT USER_ID:BIGINT EVENT_AT:TIMESTAMP ALERT_TYPE:TEXT SCORE:DECIMAL(18,2)",
        "LEGAL_HOLD": "LEGAL_HOLD_ID:BIGINT DOCUMENT_ID:BIGINT CUSTOMER_ID:BIGINT START_DATE:DATE STATUS:TEXT",
        "AUDIT_DAILY_SUMMARY": "AUDIT_DAILY_SUMMARY_ID:BIGINT SUMMARY_DATE:DATE EVENT_TYPE:TEXT EVENT_COUNT:BIGINT",
        "AUDIT_RECON": "AUDIT_RECON_ID:BIGINT SUMMARY_DATE:DATE SOURCE_COUNT:BIGINT TARGET_COUNT:BIGINT STATUS:TEXT",
    },
}

SPARK_SCHEMAS = {
    table: [tuple(column.split(":")) for column in columns.split()]
    for tables in SPARK_TABLES.values()
    for table, columns in tables.items()
}


@dataclass
class PipelineConfig:
    """Runtime configuration for local Delta Lake execution or Databricks Unity Catalog."""

    delta_root: str = field(
        default_factory=lambda: os.environ.get(
            "DATABRICKS_DELTA_ROOT", str(DATABRICKS_ROOT / ".data" / "delta")
        )
    )
    landing_dir: str = field(
        default_factory=lambda: os.environ.get(
            "LANDING_DIR",
            str(REPO_ROOT / "etl" / "informatica" / "tests" / "fixture" / "landing"),
        )
    )
    load_date: str = field(
        default_factory=lambda: os.environ.get("LOAD_DATE", "20261109")
    )
    catalog: str = field(
        default_factory=lambda: os.environ.get("DATABRICKS_CATALOG", "sfx_prod")
    )
    schema_prefix: str = field(
        default_factory=lambda: os.environ.get("DATABRICKS_SCHEMA_PREFIX", "sfx_")
    )
    reject_root: str | None = None
    state_root: str | None = None
    params: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.reject_root is None:
            self.reject_root = str(Path(self.delta_root) / "_rejects")
        if self.state_root is None:
            self.state_root = str(Path(self.delta_root) / "_state")

    def table_path(self, schema: str, table: str) -> str:
        return str(Path(self.delta_root) / schema.lower() / table.lower())

    def reject_path(self, name: str) -> str:
        return str(Path(self.reject_root) / name.lower())

    def state_file(self, seq_name: str) -> Path:
        return Path(self.state_root) / f"{seq_name.lower()}.json"

    def param(self, name: str, default: str | None = None) -> str | None:
        return self.params.get(name, default)


def ensure_delta_jars(cache_dir: str | Path | None = None) -> list[str]:
    """Ensure Delta Lake 3.2.1 JARs are present locally (via Google Maven Central mirror)."""
    jar_dir = Path(cache_dir) if cache_dir else DATABRICKS_ROOT / ".cache" / "jars"
    jar_dir.mkdir(parents=True, exist_ok=True)
    base = os.environ.get("MAVEN_CENTRAL_BASE", DEFAULT_MAVEN_BASE).rstrip("/")
    jars: list[str] = []
    for artifact in DELTA_ARTIFACTS:
        target = jar_dir / Path(artifact).name
        if not target.exists() or target.stat().st_size == 0:
            tmp = target.with_suffix(".jar.tmp")
            urllib.request.urlretrieve(f"{base}/{artifact}", tmp)
            tmp.replace(target)
        jars.append(str(target))
    return jars


def get_spark(app_name: str = "otterworks-databricks", extra_conf: dict[str, str] | None = None) -> SparkSession:
    """Create or reuse a local PySpark 3.5 + Delta Lake 3.2 session using Java 17."""
    java17 = Path("/usr/lib/jvm/java-17-openjdk-amd64")
    if java17.exists() and "17" not in os.environ.get("JAVA_HOME", ""):
        os.environ["JAVA_HOME"] = str(java17)
    os.environ.setdefault("SPARK_LOCAL_IP", "127.0.0.1")

    existing = SparkSession.getActiveSession()
    if existing is not None:
        return existing

    jars = ensure_delta_jars()
    builder = (
        SparkSession.builder
        .master(os.environ.get("SPARK_MASTER", "local[2]"))
        .appName(app_name)
        .config("spark.jars", ",".join(jars))
        .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
        .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
        .config("spark.driver.bindAddress", "127.0.0.1")
        .config("spark.driver.host", "127.0.0.1")
        .config("spark.ui.enabled", "false")
        .config("spark.sql.shuffle.partitions", "2")
        .config("spark.default.parallelism", "2")
        .config("spark.sql.legacy.timeParserPolicy", "LEGACY")
    )
    if extra_conf:
        for key, value in extra_conf.items():
            builder = builder.config(key, value)
    return builder.getOrCreate()


def delta_exists(config: PipelineConfig, schema: str, table: str) -> bool:
    path = Path(config.table_path(schema, table))
    return (path / "_delta_log").is_dir()


def read_delta(spark: SparkSession, config: PipelineConfig, schema: str, table: str) -> DataFrame:
    return spark.read.format("delta").load(config.table_path(schema, table))


def write_delta(
    df: DataFrame,
    config: PipelineConfig,
    schema: str,
    table: str,
    mode: str = "overwrite",
    partition_by: Sequence[str] | None = None,
    overwrite_schema: bool = True,
) -> int:
    path = config.table_path(schema, table)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    writer = df.write.format("delta").mode(mode)
    if mode == "overwrite" and overwrite_schema:
        writer = writer.option("overwriteSchema", "true")
    if partition_by:
        writer = writer.partitionBy(*partition_by)
    writer.save(path)
    return df.count()


def merge_delta(
    spark: SparkSession,
    df: DataFrame,
    config: PipelineConfig,
    schema: str,
    table: str,
    key_cols: Sequence[str],
    update_cols: Sequence[str] | None = None,
    insert_only: bool = False,
    update_only: bool = False,
    delete_matched: bool = False,
) -> None:
    """Delta Lake MERGE INTO supporting PowerCenter Update Strategy / Update else Insert semantics."""
    path = config.table_path(schema, table)
    if not delta_exists(config, schema, table):
        if delete_matched or update_only:
            write_delta(spark.createDataFrame([], df.schema), config, schema, table, mode="overwrite")
            return
        write_delta(df, config, schema, table, mode="overwrite")
        return

    dt = DeltaTable.forPath(spark, path)
    cond = " AND ".join(f"t.{c} = s.{c}" for c in key_cols)
    merger = dt.alias("t").merge(df.alias("s"), cond)
    if delete_matched:
        merger = merger.whenMatchedDelete()
    elif update_only:
        if update_cols is not None:
            merger = merger.whenMatchedUpdate(set={c: f"s.{c}" for c in update_cols})
        else:
            merger = merger.whenMatchedUpdateAll()
    elif insert_only:
        merger = merger.whenNotMatchedInsertAll()
    else:
        if update_cols is not None:
            merger = merger.whenMatchedUpdate(set={c: f"s.{c}" for c in update_cols})
        else:
            merger = merger.whenMatchedUpdateAll()
        merger = merger.whenNotMatchedInsertAll()
    merger.execute()


def write_rejects(df: DataFrame, config: PipelineConfig, name: str, mode: str = "overwrite") -> int:
    count = df.count()
    path = config.reject_path(name)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    df.write.format("delta").mode(mode).option("overwriteSchema", "true").save(path)
    return count


def allocate_sequence_start(
    config: PipelineConfig,
    seq_name: str,
    count: int,
    start_value: int = 1,
    increment: int = 1,
) -> int:
    """Allocate a contiguous sequence range, persisting next_val across runs (PowerCenter SEQ semantics)."""
    state_file = config.state_file(seq_name)
    state_file.parent.mkdir(parents=True, exist_ok=True)
    if state_file.exists():
        current = int(json.loads(state_file.read_text(encoding="utf-8"))["next_val"])
    else:
        current = start_value
    next_val = current + count * increment
    state_file.write_text(json.dumps({"next_val": next_val}), encoding="utf-8")
    return current


def read_informatica_landing(
    spark: SparkSession,
    config: PipelineConfig,
    area: str,
    table: str,
    schema: StructType | None = None,
    load_date: str | None = None,
) -> DataFrame:
    """Read a pipe-delimited Informatica flat-file landing source."""
    date_part = load_date or config.load_date
    file_path = Path(config.landing_dir) / area / table.upper() / f"{date_part}.psv"
    reader = (
        spark.read
        .option("header", True)
        .option("sep", "|")
        .option("escape", '"')
        .option("nullValue", "")
        .option("emptyValue", "")
    )
    if schema is not None:
        reader = reader.schema(schema)
    return reader.csv(str(file_path))


def spark_table_struct(table: str) -> StructType:
    types = {
        "BIGINT": LongType(),
        "TEXT": StringType(),
        "DATE": DateType(),
        "TIMESTAMP": TimestampType(),
    }
    fields = []
    for name, kind in SPARK_SCHEMAS[table]:
        datatype = types.get(kind)
        if datatype is None:
            precision, scale = map(int, kind[8:-1].split(","))
            datatype = DecimalType(precision, scale)
        fields.append(StructField(name, datatype, True))
    return StructType(fields)


def read_spark_landing(spark: SparkSession, config: PipelineConfig, table: str) -> DataFrame:
    """Read a pipe-delimited Spark landing table using the legacy Spark schema."""
    area = next(area for area, tables in SPARK_TABLES.items() if table in tables)
    pattern = str(Path(config.landing_dir) / area / table / "*.psv")
    return (
        spark.read
        .option("header", True)
        .option("sep", "|")
        .option("escape", '"')
        .schema(spark_table_struct(table))
        .csv(pattern)
    )


def register_spark_views(spark: SparkSession, config: PipelineConfig, *tables: str) -> None:
    for table in tables:
        read_spark_landing(spark, config, table).createOrReplaceTempView(table)


def seed_gl_accounts(spark: SparkSession, config: PipelineConfig) -> None:
    """Seed the 10 reference GL_ACCOUNT rows matching bootstrap.sql when not yet present."""
    if delta_exists(config, "sfx_billing", "gl_account"):
        return
    rows = [
        (1000, "1000", "Cash and bank", "ASSET", "DR"),
        (1200, "1200", "Accounts receivable", "ASSET", "DR"),
        (2100, "2100", "Accounts payable", "LIABILITY", "CR"),
        (2200, "2200", "Sales tax payable", "LIABILITY", "CR"),
        (2300, "2300", "Deferred revenue", "LIABILITY", "CR"),
        (3000, "3000", "Retained earnings", "EQUITY", "CR"),
        (4000, "4000", "Subscription revenue", "REVENUE", "CR"),
        (4100, "4100", "Usage revenue", "REVENUE", "CR"),
        (5000, "5000", "Hosting and storage costs", "EXPENSE", "DR"),
        (6100, "6100", "Payment processing fees", "EXPENSE", "DR"),
    ]
    schema = StructType([
        StructField("GL_ACCOUNT_ID", LongType(), False),
        StructField("ACCOUNT_NUMBER", StringType(), True),
        StructField("ACCOUNT_NAME", StringType(), True),
        StructField("ACCOUNT_TYPE", StringType(), True),
        StructField("NORMAL_BALANCE", StringType(), True),
    ])
    write_delta(spark.createDataFrame(rows, schema), config, "sfx_billing", "gl_account", mode="overwrite")
