import argparse
import os
from pathlib import Path

import psycopg

from gateway import TABLES, spark_session

READ_TABLES = {
    "customer_account": "SELECT * FROM sfx_billing.customer_account",
    "customer_account_hist": "SELECT * FROM sfx_billing.customer_account_hist",
    "invoice_hdr": "SELECT * FROM sfx_billing.invoice_hdr",
    "payment": "SELECT * FROM sfx_billing.payment",
    "credit_note": "SELECT * FROM sfx_billing.credit_note",
    "gl_account": "SELECT * FROM sfx_billing.gl_account",
    "gl_journal_line": "SELECT * FROM sfx_billing.gl_journal_line",
    "subscription": "SELECT * FROM sfx_billing.subscription",
    "plan_catalog": "SELECT * FROM sfx_billing.plan_catalog",
}


def emulator_connection():
    return psycopg.connect(
        host="127.0.0.1", port=os.environ["TD_PG_PORT"], dbname="teradata", user="postgres"
    )


def seed(spark, connection, root):
    from pyspark.sql.types import (
        DateType, DecimalType, IntegerType, LongType, StringType, StructField, StructType, TimestampType,
    )

    types = {
        "character": StringType, "character varying": StringType, "text": StringType,
        "smallint": IntegerType, "integer": IntegerType, "bigint": LongType,
        "date": DateType, "timestamp without time zone": TimestampType,
    }
    for table in TABLES:
        columns = connection.execute("""
            SELECT column_name, data_type, numeric_precision, numeric_scale
            FROM information_schema.columns
            WHERE table_schema = 'sfx_billing' AND table_name = %s ORDER BY ordinal_position
        """, (table,)).fetchall()
        if not columns:
            raise ValueError(f"missing fixture table: {table}")
        schema = StructType([
            StructField(name.upper(), DecimalType(precision, scale) if kind == "numeric" else types[kind]())
            for name, kind, precision, scale in columns
        ])
        fixed_width = [kind == "character" for _, kind, _, _ in columns]
        rows = [
            tuple(value.rstrip(" ") if trim and value is not None else value
                  for value, trim in zip(row, fixed_width, strict=True))
            for row in connection.execute(READ_TABLES[table])
        ]
        frame = spark.createDataFrame(rows, schema)
        frame.coalesce(1).write.format("delta").mode("overwrite").save(str(root / table))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("delta_root", type=Path)
    args = parser.parse_args()
    spark = spark_session()
    try:
        with emulator_connection() as connection:
            seed(spark, connection, args.delta_root)
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
