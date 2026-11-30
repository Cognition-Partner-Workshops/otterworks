#!/usr/bin/env python3
import argparse
import os
import time
from pathlib import Path

from botocore.exceptions import ClientError
from botocore.session import get_session

TABLES = {
    "announcements": ("announcements.announcement", "id"),
    "feedback": ("feedback.feedback", "id"),
    "preferences": ("user_preferences.user_preference", "user_id"),
}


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
    if args.operation == "reset":
        sql = (Path(__file__).with_name("reset-feedback.sql").read_text() if args.context == "feedback"
               else f"TRUNCATE {table} RESTART IDENTITY")
    else:
        sql = (f"SELECT json_build_object('{table}', COALESCE(json_agg(t ORDER BY t.{key}), '[]'::json))"
               f"::text FROM {table} AS t")
    for attempt in range(30):
        try:
            result = client.execute_statement(resourceArn=cluster, secretArn=secret, database=database, sql=sql)
            break
        except ClientError as exc:
            if exc.response["Error"]["Code"] != "DatabaseResumingException" or attempt == 29:
                raise
            time.sleep(5)
    if args.operation == "state":
        print(result["records"][0][0]["stringValue"])


if __name__ == "__main__":
    main()
