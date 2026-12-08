#!/usr/bin/env python3
"""Run the legacy Teradata chain and the dbt chain over the same multi-day feed scenario and
prove every report matches row for row after every run.

The scenario covers a first load, account status and currency changes (including case-only
and trailing-blank variants that must not count as changes), a customer missing from the
feed, a same-day replay, a month rollover with period close, a replay of the latest day with
a corrected feed, and an out-of-order run that both chains must reject without side effects.

Writes evidence.json and PARITY.md to --out and exits non-zero on any difference.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path

import psycopg
from psycopg import sql

DBT_ROOT = Path(__file__).resolve().parents[1]
WAREHOUSE = DBT_ROOT.parent
REPO = WAREHOUSE.parent
sys.path.insert(0, str(DBT_ROOT))
sys.path.insert(0, str(WAREHOUSE))
from parity.compare import compare_reports, compare_tables  # noqa: E402
from seed.generate import generate  # noqa: E402
from warehouse_db import conninfo, ensure_database  # noqa: E402

CUSTOMER_FEED = ('billing', 'CUSTOMER_ACCOUNT')
STATUS, CURRENCY = 3, 4


def edit_accounts(changes=None, drop=(), add=()):
    """Return a feed mutation: {customer_id: {column: value}}, ids to drop, rows to append."""
    def apply(rows):
        out = []
        for row in rows:
            key = int(row[0])
            if key in drop:
                continue
            for column, value in (changes or {}).get(key, {}).items():
                row[column] = value
            out.append(row)
        return out + [list(r) for r in add]
    return apply


def new_account(customer_id, status, currency):
    return [str(customer_id), '1', f'Scenario Account {customer_id}', status, currency, '2026-11-10',
            f'ACC-{customer_id}', 'US', 'California']


SCENARIO = [
    {'name': 'first-load', 'date': '20261109', 'mutate': None},
    {'name': 'status-currency-changes', 'date': '20261110', 'mutate': edit_accounts(
        changes={1: {STATUS: 'SUSPENDED'}, 2: {CURRENCY: 'EUR'}, 3: {STATUS: 'active'},
                 5: {STATUS: 'ACTIVE  '}, 6: {STATUS: 'suspended'}, 9000000001: {CURRENCY: 'usd'}},
        drop={4}, add=[new_account(9100000001, 'Suspended', 'USD')])},
    {'name': 'same-day-replay', 'date': '20261110', 'mutate': 'repeat'},
    {'name': 'month-rollover', 'date': '20261201', 'mutate': edit_accounts(
        changes={7: {STATUS: 'CLOSED'}, 2: {CURRENCY: 'EUR'}})},
    {'name': 'latest-day-replay-corrected', 'date': '20261201', 'mutate': edit_accounts(
        changes={1: {STATUS: 'SUSPENDED'}, 8: {STATUS: 'CLOSED'}, 2: {CURRENCY: 'EUR'}})},
    {'name': 'out-of-order-rejected', 'date': '20261110', 'mutate': 'repeat', 'expect_failure': True},
]


def write_feed(landing, rows_per_table, seed, step):
    date = step['date']
    if step['mutate'] == 'repeat':
        return
    generate(rows_per_table, seed, landing, date)
    if step['mutate']:
        path = landing.joinpath(*CUSTOMER_FEED, f'{date}.psv')
        rows = [line.split('|') for line in path.read_text(encoding='utf-8').splitlines()]
        path.write_text(''.join('|'.join(r) + '\n' for r in step['mutate'](rows)), encoding='utf-8')


def fixture_checksum(landing, date):
    digest = hashlib.sha256()
    for path in sorted(landing.glob(f'*/*/{date}.psv')):
        digest.update(str(path.relative_to(landing)).encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def legacy_env():
    env = dict(os.environ)
    env['PYTHONPATH'] = str(WAREHOUSE / 'teradata')
    env.setdefault('TD_PG_PORT', '5432')
    return env


def legacy_conninfo():
    return psycopg.conninfo.make_conninfo(
        host=os.environ.get('TD_PG_HOST', 'localhost'), port=os.environ.get('TD_PG_PORT', '5432'),
        user=os.environ.get('TD_PG_USER', 'postgres'), password=os.environ.get('TD_PG_PASSWORD', ''),
        dbname=os.environ.get('TD_PG_DB', 'teradata'))


def reset_legacy(legacy_python, log):
    dbname = os.environ.get('TD_PG_DB', 'teradata')
    admin = psycopg.conninfo.make_conninfo(legacy_conninfo(), dbname='postgres')
    with psycopg.connect(admin, autocommit=True) as conn:
        conn.execute(sql.SQL('DROP DATABASE IF EXISTS {} WITH (FORCE)').format(sql.Identifier(dbname)))  # nosemgrep: python.sqlalchemy.security.sqlalchemy-execute-raw-query.sqlalchemy-execute-raw-query -- psycopg sql.Composed with sql.Identifier, not SQLAlchemy
        conn.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(dbname)))  # nosemgrep: python.sqlalchemy.security.sqlalchemy-execute-raw-query.sqlalchemy-execute-raw-query -- psycopg sql.Composed with sql.Identifier, not SQLAlchemy
    run([legacy_python, '-m', 'bteq.setup'], legacy_env(), log)


def run(command, env, log):
    started = time.monotonic()
    with log.open('a') as handle:
        handle.write(f'\n$ {" ".join(map(str, command))}\n')
        handle.flush()
        code = subprocess.run(command, env=env, cwd=REPO, stdout=handle, stderr=subprocess.STDOUT).returncode
    return code, time.monotonic() - started


def source_revision():
    head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=REPO, capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(['git', 'status', '--porcelain', '--', 'warehouse'], cwd=REPO,
                           capture_output=True, text=True).stdout.strip()
    return {'commit': head, 'warehouse_tree_clean': not dirty}


def target_identity(info):
    params = psycopg.conninfo.conninfo_to_dict(info)
    with psycopg.connect(info) as conn:
        version = conn.execute('SHOW server_version').fetchone()[0]
        system_id = conn.execute('SELECT system_identifier FROM pg_control_system()').fetchone()[0]
    return {'host': params.get('host'), 'port': params.get('port'), 'dbname': params.get('dbname'),
            'server_version': version, 'system_identifier': str(system_id)}


def markdown(evidence):
    lines = ['# dbt vs legacy Teradata parity', '',
             f"- Source commit: `{evidence['source']['commit']}` (warehouse tree clean: {evidence['source']['warehouse_tree_clean']})",
             f"- Rows per table: {evidence['rows_per_table']}, seed {evidence['seed']}",
             f"- Legacy target: {evidence['targets']['legacy']['dbname']} @ {evidence['targets']['legacy']['host']}:{evidence['targets']['legacy']['port']}",
             f"- dbt target: {evidence['targets']['dbt']['dbname']} @ {evidence['targets']['dbt']['host']}:{evidence['targets']['dbt']['port']}",
             f"- Result: **{'PASS' if evidence['passed'] else 'FAIL'}**", '']
    for step in evidence['steps']:
        lines += [f"## {step['step']} ({step['business_date']})", '',
                  f"Fixture sha256 `{step['fixture_sha256']}`; legacy exit {step['legacy_exit']} in {step['legacy_seconds']:.1f}s, "
                  f"dbt exit {step['dbt_exit']} in {step['dbt_seconds']:.1f}s.", '']
        if step['reports']:
            lines += ['| Report | Compared | Legacy rows | dbt rows | Result |', '|---|---|---:|---:|---|']
            for r in step['reports']:
                if r['match']:
                    verdict = 'identical'
                elif r['case_label_only']:
                    verdict = (f"same rows; group label spelling differs ({r['reason']}): legacy "
                               f"`{'`, `'.join(r['legacy_lines'])}` vs dbt `{'`, `'.join(r['dbt_lines'])}`")
                else:
                    verdict = f"**DIFF** ({r['reason']})"
                lines.append(f"| {r['report']} | {r['mode']} | {r['legacy_rows']} | {r['dbt_rows']} | {verdict} |")
            lines.append('')
        tables = step['tables']
        matched = sum(t['match'] for t in tables)
        lines.append(f"Core tables: {matched}/{len(tables)} identical "
                     f"({sum(t['legacy_rows'] for t in tables)} legacy rows, {sum(t['dbt_rows'] for t in tables)} dbt rows).")
        for t in tables:
            if t['tie_only']:
                lines.append(f"- {t['table']}: {t['legacy_only']} rows differ only in which tied row was kept "
                             f"(legacy order is undefined for ties)")
            elif not t['match']:
                lines.append(f"- {t['table']}: **DIFF** {t['legacy_only']} legacy-only, {t['dbt_only']} dbt-only rows")
        lines.append('')
    return '\n'.join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--rows', type=int, default=2000)
    parser.add_argument('--seed', type=int, default=1110)
    parser.add_argument('--legacy-python', default=str(WAREHOUSE / '.venv' / 'bin' / 'python'))
    parser.add_argument('--out', type=Path, default=WAREHOUSE / 'parity-results' / 'local')
    parser.add_argument('--steps', help='comma-separated step names to run (default: all)')
    args = parser.parse_args(argv)

    out = args.out.resolve()
    shutil.rmtree(out, ignore_errors=True)
    landing, log = out / 'landing', out / 'run.log'
    landing.mkdir(parents=True)
    started = dt.datetime.now(dt.timezone.utc)

    reset_legacy(args.legacy_python, log)
    ensure_database(recreate=True)
    evidence = {'started_utc': started.isoformat(), 'rows_per_table': args.rows, 'seed': args.seed,
                'host': platform.node(), 'source': source_revision(),
                'targets': {'legacy': target_identity(legacy_conninfo()), 'dbt': target_identity(conninfo())},
                'steps': []}
    steps = [s for s in SCENARIO if not args.steps or s['name'] in args.steps.split(',')]
    passed = True
    for index, step in enumerate(steps, 1):
        date = step['date']
        write_feed(landing, args.rows, args.seed, step)
        legacy_out, dbt_out = out / f'{index:02d}-{step["name"]}' / 'legacy', out / f'{index:02d}-{step["name"]}' / 'dbt'
        legacy_out.mkdir(parents=True)
        dbt_out.mkdir(parents=True)
        checksum = fixture_checksum(landing, date)
        legacy_code, legacy_seconds = run(
            [args.legacy_python, WAREHOUSE / 'teradata' / 'jobs' / 'daily_chain', '--reuse-landing',
             '--business-date', date, '--landing', landing, '--exports', legacy_out], legacy_env(), log)
        dbt_code, dbt_seconds = run(
            [sys.executable, DBT_ROOT / 'nightly.py', '--business-date', date, '--landing', landing,
             '--exports', dbt_out], dict(os.environ), log)
        record = {'step': step['name'], 'business_date': date, 'fixture_sha256': checksum,
                  'legacy_exit': legacy_code, 'legacy_seconds': legacy_seconds,
                  'dbt_exit': dbt_code, 'dbt_seconds': dbt_seconds, 'reports': [], 'tables': []}
        if step.get('expect_failure'):
            ok = legacy_code != 0 and dbt_code != 0 and not any(legacy_out.iterdir()) and not any(dbt_out.iterdir())
            record['expected_failure_observed'] = ok
        else:
            ok = legacy_code == 0 and dbt_code == 0
            record['reports'] = compare_reports(legacy_out, dbt_out, date)
            ok = ok and all(r['passed'] for r in record['reports'])
        with psycopg.connect(legacy_conninfo()) as legacy, psycopg.connect(conninfo()) as dbt:
            record['tables'] = compare_tables(legacy, dbt)
        ok = ok and all(t['passed'] for t in record['tables'])
        record['passed'] = ok
        passed = passed and ok
        evidence['steps'].append(record)
        print(f"{step['name']:<30} {date} legacy={legacy_code} dbt={dbt_code} "
              f"reports={sum(r['match'] for r in record['reports'])}/{len(record['reports'])} identical"
              f"{' +' + str(sum(r['case_label_only'] for r in record['reports'])) + ' label-case' if any(r['case_label_only'] for r in record['reports']) else ''} "
              f"tables={sum(t['match'] for t in record['tables'])}/{len(record['tables'])} identical"
              f"{' +' + str(sum(t['tie_only'] for t in record['tables'])) + ' tie' if any(t['tie_only'] for t in record['tables']) else ''} "
              f"{'PASS' if ok else 'FAIL'}",
              flush=True)

    evidence['finished_utc'] = dt.datetime.now(dt.timezone.utc).isoformat()
    evidence['passed'] = passed
    (out / 'evidence.json').write_text(json.dumps(evidence, indent=2, default=str))
    (out / 'PARITY.md').write_text(markdown(evidence))
    print(f"{'PASS' if passed else 'FAIL'}: evidence in {out}")
    return 0 if passed else 1


if __name__ == '__main__':
    sys.exit(main())
