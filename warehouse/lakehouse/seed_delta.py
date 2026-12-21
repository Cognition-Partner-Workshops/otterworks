import argparse
import os
from pathlib import Path

import psycopg
from psycopg import sql

from gateway import TABLES, spark_session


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
        fields = [
            sql.SQL("rtrim({})").format(sql.Identifier(name)) if kind == "character" else sql.Identifier(name)
            for name, kind, _, _ in columns
        ]
        rows = connection.execute(sql.SQL("SELECT {} FROM sfx_billing.{}").format(
            sql.SQL(", ").join(fields), sql.Identifier(table)
        )).fetchall()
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
