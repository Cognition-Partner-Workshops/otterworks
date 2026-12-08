#!/usr/bin/env python3
"""Load the nightly landing feeds into the dbt warehouse's landing schema.

Replaces the FastLoad/TPT step: every feed is truncated and reloaded verbatim from
<landing>/<area>/<TABLE>/<YYYYMMDD>.psv. Character fields keep empty strings, empty
non-character fields become NULL, and _load_seq records the line number of each row.
"""
import argparse
import csv
import sys
from pathlib import Path

from psycopg import sql

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from seed.columns import TABLES  # noqa: E402
from warehouse_db import connect, ensure_database  # noqa: E402

SCHEMA = 'landing'
TYPES = {'B': 'bigint', 'I': 'integer', 'N': 'numeric(14,2)', 'Q': 'numeric(7,4)', 'D': 'date', 'T': 'timestamp(0)'}


def column_type(kind):
    return TYPES.get(kind, 'varchar(200)')


def ensure_table(conn, table):
    columns = [sql.SQL('_load_seq bigint NOT NULL')] + [
        sql.SQL('{} {}').format(sql.Identifier(c.name.lower()), sql.SQL(column_type(c.kind))) for c in table.columns]
    conn.execute(sql.SQL('CREATE TABLE IF NOT EXISTS {}.{} ({})').format(  # nosemgrep: python.sqlalchemy.security.sqlalchemy-execute-raw-query.sqlalchemy-execute-raw-query -- psycopg sql.Composed with sql.Identifier, not SQLAlchemy
        sql.Identifier(SCHEMA), sql.Identifier(table.name.lower()), sql.SQL(', ').join(columns)))


def load_table(conn, table, path):
    character = [column_type(c.kind).startswith('varchar') for c in table.columns]
    names = [sql.Identifier('_load_seq')] + [sql.Identifier(c.name.lower()) for c in table.columns]
    count = 0
    with conn.transaction():
        conn.execute(sql.SQL('TRUNCATE {}.{}').format(sql.Identifier(SCHEMA), sql.Identifier(table.name.lower())))  # nosemgrep: python.sqlalchemy.security.sqlalchemy-execute-raw-query.sqlalchemy-execute-raw-query -- psycopg sql.Composed with sql.Identifier, not SQLAlchemy
        copy_sql = sql.SQL('COPY {}.{} ({}) FROM STDIN').format(
            sql.Identifier(SCHEMA), sql.Identifier(table.name.lower()), sql.SQL(', ').join(names))
        with conn.cursor().copy(copy_sql) as copy, path.open(newline='', encoding='utf-8') as handle:
            for line_no, fields in enumerate(csv.reader(handle, delimiter='|'), 1):
                if len(fields) != len(character):
                    raise ValueError(f'{path}:{line_no}: expected {len(character)} fields, got {len(fields)}')
                copy.write_row([line_no] + [v if text or v != '' else None for v, text in zip(fields, character)])
                count = line_no
    return count


def load_all(conn, landing, business_date):
    conn.execute(sql.SQL('CREATE SCHEMA IF NOT EXISTS {}').format(sql.Identifier(SCHEMA)))  # nosemgrep: python.sqlalchemy.security.sqlalchemy-execute-raw-query.sqlalchemy-execute-raw-query -- psycopg sql.Composed with sql.Identifier, not SQLAlchemy
    result = {}
    for table in TABLES:
        path = Path(landing) / table.area / table.name / f'{business_date}.psv'
        if not path.is_file():
            raise FileNotFoundError(f'missing landing feed {path}')
        ensure_table(conn, table)
        result[table.name] = load_table(conn, table, path)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--landing', default='warehouse/landing')
    parser.add_argument('--business-date', required=True)
    args = parser.parse_args(argv)
    ensure_database()
    with connect() as conn:
        counts = load_all(conn, args.landing, args.business_date)
    for name, count in counts.items():
        print(f'{name}|{count}')


if __name__ == '__main__':
    main()
