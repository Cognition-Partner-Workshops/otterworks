import argparse
import json
import os
import re
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

QUERIES = {
    "report_summary": {"period": int},
    "report_overdue": {"period": int},
    "analytics": {"status": str, "plan": str},
    "billing": {"run_date": date.fromisoformat},
    "aging": {},
    "admin_summary": {},
    "admin_overdue": {},
    "partner": {"extract_date": date.fromisoformat},
    "account_status": {"business_date": date.fromisoformat},
}
SQL = Path(__file__).with_name("sql")
TABLES = (
    "customer_account", "customer_account_hist", "invoice_hdr", "payment",
    "credit_note", "gl_account", "gl_journal_line", "subscription", "plan_catalog",
)
VIEWS = {
    "v_account_invoices": """
        SELECT a.customer_id, a.account_name, i.invoice_id, i.invoice_dt, i.currency_cd, i.total_amount
        FROM customer_account a JOIN invoice_hdr i ON a.customer_id = i.customer_id
    """,
    "v_invoice_base": """
        SELECT customer_id, account_name, invoice_id, invoice_dt, currency_cd, total_amount
        FROM v_account_invoices
    """,
}


def spark_session():
    from delta import configure_spark_with_delta_pip
    from pyspark.sql import SparkSession

    builder = (SparkSession.builder.master("local[2]").appName("billing-lakehouse")
               .config("spark.ui.enabled", "false")
               .config("spark.sql.shuffle.partitions", "4")
               .config("spark.databricks.delta.snapshotPartitions", "4")
               .config("spark.sql.session.timeZone", "UTC")
               .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
               .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
               .config("spark.driver.bindAddress", "127.0.0.1")
               .config("spark.driver.host", "127.0.0.1")
               .config("spark.jars.repositories", "https://repo.maven.apache.org/maven2"))
    jars = os.getenv("DELTA_SPARK_JARS")
    spark = (builder.config("spark.jars", jars) if jars else configure_spark_with_delta_pip(builder)).getOrCreate()
    spark.sparkContext.setLogLevel("WARN")
    return spark


class LocalDelta:
    def __init__(self, spark, root: Path, as_of: date | None = None):
        self.spark = spark
        self.as_of = as_of
        for table in TABLES:
            spark.read.format("delta").load(str(root / table)).createOrReplaceTempView(table)
        for name, sql in VIEWS.items():
            spark.sql(sql).createOrReplaceTempView(name)

    def query(self, name, args):
        return self.spark.sql((SQL / f"{name}.sql").read_text(), {"as_of": self.as_of or date.today(), **args}).collect()


class DatabricksSQL:
    def query(self, name, args):
        from databricks import sql

        with sql.connect(
            server_hostname=os.environ["DATABRICKS_SERVER_HOSTNAME"],
            http_path=os.environ["DATABRICKS_HTTP_PATH"],
            access_token=os.environ["DATABRICKS_TOKEN"],
            catalog=os.environ["DATABRICKS_CATALOG"],
            schema=os.environ.get("DATABRICKS_SCHEMA", "billing"),
        ) as connection, connection.cursor() as cursor:
            statement = (SQL / f"{name}.sql").read_text().replace(":as_of", "current_date()")
            cursor.execute(statement, args)
            return cursor.fetchall()


def parse_args(name, raw):
    expected = QUERIES[name]
    args = parse_qs(raw, keep_blank_values=True, max_num_fields=len(expected))
    if args.keys() - expected.keys() or any(len(values) != 1 for values in args.values()):
        raise ValueError("invalid arguments")
    result = {}
    for key, parse in expected.items():
        if key == "run_date" and key not in args:
            result[key] = None
        elif key in args:
            result[key] = parse(args[key][0])
        else:
            raise ValueError("missing argument")
    if "period" in result and not re.fullmatch(r"[0-9]{4}(0[1-9]|1[0-2])", args["period"][0]):
        raise ValueError("invalid period")
    return result


def wire_row(row):
    return {key.upper(): None if value is None else str(value) for key, value in row.asDict().items()}


def make_server(backend, port):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlsplit(self.path)
            name = url.path.removeprefix("/queries/")
            if url.path != f"/queries/{name}" or name not in QUERIES:
                self.send_error(404)
                return
            try:
                args = parse_args(name, url.query)
            except ValueError:
                self.send_error(400)
                return
            try:
                payload = json.dumps([wire_row(row) for row in backend.query(name, args)]).encode()
            except Exception:
                self.send_error(503, "finance warehouse unavailable")
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--delta-root", type=Path)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--databricks", action="store_true")
    args = parser.parse_args()
    if args.databricks == bool(args.delta_root):
        parser.error("choose exactly one of --delta-root or --databricks")
    spark = None if args.databricks else spark_session()
    try:
        backend = DatabricksSQL() if args.databricks else LocalDelta(spark, args.delta_root)
        with make_server(backend, args.port) as server:
            server.serve_forever()
    finally:
        if spark is not None:
            spark.stop()


if __name__ == "__main__":
    main()
