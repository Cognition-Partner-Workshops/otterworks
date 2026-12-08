#!/usr/bin/env python3
"""Nightly finance chain on dbt: load landing feeds, build the models, export the reports.

The export files keep the legacy BTEQ format (headerless, pipe-delimited, NULL as an empty
field) and file names, so downstream consumers read them unchanged.
"""
import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path

from psycopg import sql

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import load_landing  # noqa: E402
from warehouse_db import TARGET_SCHEMA, connect, ensure_database  # noqa: E402


def later_completed_date(conn, business_date):
    """Latest account-history batch after business_date, if any (the chain must not run)."""
    relation = sql.Identifier(f'{TARGET_SCHEMA}_billing', 'account_hist_batch')
    if not conn.execute('SELECT to_regclass(%s)', (f'{TARGET_SCHEMA}_billing.account_hist_batch',)).fetchone()[0]:
        return None
    return conn.execute(sql.SQL("SELECT max(business_dt) FROM {} WHERE business_dt > to_date(%s, 'YYYYMMDD')").format(relation),  # nosemgrep: python.sqlalchemy.security.sqlalchemy-execute-raw-query.sqlalchemy-execute-raw-query -- psycopg sql.Composed with sql.Identifier, not SQLAlchemy
                        (business_date,)).fetchone()[0]


def run_dbt(business_date, select=None):
    from dbt.cli.main import dbtRunner
    args = ['build', '--project-dir', str(HERE), '--profiles-dir', str(HERE),
            '--vars', json.dumps({'business_date': business_date}), '--fail-fast']
    if select:
        args += ['--select', select]
    return dbtRunner().invoke(args).success


def report_nodes():
    manifest = json.loads((HERE / 'target' / 'manifest.json').read_text())
    for node in manifest['nodes'].values():
        meta = node.get('config', {}).get('meta', {})
        if node['resource_type'] == 'model' and 'export' in meta:
            yield node, meta


def render(value):
    return '' if value is None else str(value)


def export_reports(conn, business_date, exports):
    exports = Path(exports)
    exports.mkdir(parents=True, exist_ok=True)
    counts = {}
    for node, meta in sorted(report_nodes(), key=lambda item: item[0]['name']):
        query = sql.SQL('SELECT * FROM {}.{} ORDER BY {}').format(
            sql.Identifier(node['schema']), sql.Identifier(node['alias']), sql.SQL(meta['order_by']))
        rows = conn.execute(query).fetchall()  # nosemgrep: python.sqlalchemy.security.sqlalchemy-execute-raw-query.sqlalchemy-execute-raw-query -- psycopg sql.Composed with sql.Identifier, not SQLAlchemy
        name = meta['export'].format(business_date=business_date)
        lines = ['|'.join(render(v) for v in row) for row in rows]
        (exports / name).write_text(''.join(line + '\n' for line in lines), encoding='utf-8')
        counts[name] = len(rows)
    return counts


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--business-date', required=True)
    parser.add_argument('--landing', default='warehouse/landing')
    parser.add_argument('--exports', default='warehouse/exports')
    parser.add_argument('--skip-load', action='store_true', help='reuse the feeds already in the landing schema')
    args = parser.parse_args(argv)
    try:
        dt.datetime.strptime(args.business_date, '%Y%m%d')
    except ValueError:
        parser.error('--business-date must be YYYYMMDD')

    timeline = []
    started = time.monotonic()

    def step(name, fn):
        begin = time.monotonic()
        ok = False
        try:
            ok = fn()
        finally:
            timeline.append((name, 0 if ok else 8, time.monotonic() - begin))
        return ok

    ensure_database()
    with connect() as conn:
        later = later_completed_date(conn, args.business_date)
        if later:
            print(f'*** Failure: account history already completed {later:%Y%m%d}; '
                  f'{args.business_date} is out of order and was not run', file=sys.stderr)
            return 8
        ok = args.skip_load or step('load_landing', lambda: bool(load_landing.load_all(conn, args.landing, args.business_date)))
        ok = ok and step('dbt_build', lambda: run_dbt(args.business_date))
        ok = ok and step('export_reports', lambda: print(json.dumps(export_reports(conn, args.business_date, args.exports))) or True)
    print('STEP|EXIT|SECONDS')
    for name, code, seconds in timeline:
        print(f'{name}|{code}|{seconds:.3f}')
    print(f'TOTAL|{0 if ok else 8}|{time.monotonic() - started:.3f}')
    return 0 if ok else 8


if __name__ == '__main__':
    sys.exit(main())
