#!/usr/bin/env python3
import argparse
import os
import re
import time

from botocore.exceptions import ClientError
from botocore.session import get_session

TABLES = {
    "announcements": ("announcements.announcement", "id"),
    "feedback": ("feedback.feedback", "id"),
    "preferences": ("user_preferences.user_preference", "user_id"),
}


def seed_select(path, table):
    """Column list and SELECT of the seed file's INSERT for one table (LP_SEED_FILE is read, never changed)."""
    text = open(path, encoding="utf-8").read()
    match = re.search(rf"INSERT INTO {re.escape(table)} \(([^)]*)\)\s*(SELECT .*?)\s*ON CONFLICT DO NOTHING;", text, re.S)
    if not match:
        raise SystemExit(f"{path} has no seed INSERT for {table}")
    return match.group(1), match.group(2)


def seeded_sql(table, key, cols, select):
    """Rows that differ from the seed in full, plus counts covering every seeded row."""
    return (f"WITH seed AS ({select}), live AS (SELECT {cols} FROM {table}), "
            f"changed AS (SELECT * FROM live EXCEPT SELECT * FROM seed) "
            f"SELECT json_build_object('{table}', COALESCE((SELECT json_agg(t ORDER BY t.{key}) FROM {table} AS t "
            f"WHERE t.{key} IN (SELECT {key} FROM changed)), '[]'::json), "
            f"'{table}#seed', json_build_array(json_build_object("
            f"'rows', (SELECT count(*) FROM {table}), "
            f"'missingSeedRows', (SELECT count(*) FROM (SELECT * FROM seed EXCEPT SELECT * FROM live) m), "
            f"'unchangedSeedRows', (SELECT count(*) FROM (SELECT * FROM seed INTERSECT SELECT * FROM live) u))))::text")


def main():
    parser = argparse.ArgumentParser(description="Reset or snapshot one run-owned Aurora context")
    parser.add_argument("operation", choices=["reset", "state"])
    parser.add_argument("context", choices=["common", *TABLES])
    args = parser.parse_args()
    if args.context == "common":
        if args.operation == "state":
            print("{}")
        return
    cluster, secret, database = (os.environ[key] for key in ("CLUSTER_ARN", "SECRET_ARN", "DATABASE"))
    run = os.environ["LP_SERVERLESS_RUN"]
    if not cluster.endswith(f":cluster:{run}") or f":secret:{run}/aurora/master-" not in secret:
        parser.error("cluster and secret must match LP_SERVERLESS_RUN")
    client = get_session().create_client("rds-data", region_name=os.environ["AWS_REGION"])
    table, key = TABLES[args.context]
    seed = seed_select(os.environ["LP_SEED_FILE"], table) if os.environ.get("LP_SEED_FILE") else None
    if args.operation == "reset":
        statements = [f"TRUNCATE {table} RESTART IDENTITY"]
        if seed:
            statements.append(f"INSERT INTO {table} ({seed[0]}) {seed[1]}")
    elif seed:
        statements = [seeded_sql(table, key, *seed)]
    else:
        statements = [f"SELECT json_build_object('{table}', COALESCE(json_agg(t ORDER BY t.{key}), '[]'::json))"
                      f"::text FROM {table} AS t"]
    for sql in statements:
        result = execute(client, cluster, secret, database, sql)
    if args.operation == "state":
        print(result["records"][0][0]["stringValue"])


def execute(client, cluster, secret, database, sql):
    for attempt in range(30):
        try:
            return client.execute_statement(resourceArn=cluster, secretArn=secret, database=database, sql=sql)
        except ClientError as exc:
            if exc.response["Error"]["Code"] != "DatabaseResumingException" or attempt == 29:
                raise
            time.sleep(5)


if __name__ == "__main__":
    main()
