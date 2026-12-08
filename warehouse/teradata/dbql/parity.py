"""Fingerprint warehouse state and consumer-visible results for before/after parity.

Captures a row-order-independent digest of every SFX_* table, every chain export
file, and the result set of every read-only report shape in the DBQL fixture.
"""
import argparse
import hashlib
import io
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bteq import Runner  # noqa: E402
from dbql.profile import frequencies  # noqa: E402


def table_digests(conn):
    result = {}
    tables = conn.execute("SELECT table_schema, table_name FROM information_schema.tables "
                          "WHERE table_schema LIKE 'sfx\\_%%' AND table_schema <> 'sfx_td' "
                          "AND table_type='BASE TABLE' ORDER BY 1, 2").fetchall()
    for schema, table in tables:
        count, digest = conn.execute(
            f'SELECT count(*), md5(coalesce(string_agg(md5(t::text), \'\' ORDER BY md5(t::text)), \'\')) '
            f'FROM "{schema}"."{table}" t').fetchone()
        result[f'{schema}.{table}'] = [count, digest]
    return result


def export_digests(exports):
    # Some exports have no ORDER BY, so compare their lines as a multiset.
    return {p.name: hashlib.md5(b'\n'.join(sorted(p.read_bytes().splitlines()))).hexdigest()
            for p in sorted(exports.glob('*')) if p.is_file()}


def report_digests(runner, fixture):
    _, users, samples = frequencies(fixture, 90)
    result = {}
    for key, text in sorted(samples.items()):
        # DBC.* reads describe the query log itself, which grows with every run.
        if (re.match(r'(SELECT|SEL)\b', text.strip(), re.I) and not users[key].startswith('svc_etl')
                and not re.search(r'\bDBC\.', text, re.I)):
            runner.output = io.StringIO()
            runner.run(text)
            rows = sorted(repr(tuple(r)) for r in runner.rows)
            result[key] = [len(rows), hashlib.md5('\n'.join(rows).encode()).hexdigest()]
    return result


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest='command', required=True)
    snap = sub.add_parser('snapshot')
    snap.add_argument('out', type=Path)
    snap.add_argument('--exports', type=Path, default=ROOT.parent / 'exports')
    snap.add_argument('--fixture', type=Path, default=Path(__file__).with_name('qrylog.csv'))
    cmp_ = sub.add_parser('compare')
    cmp_.add_argument('before', type=Path)
    cmp_.add_argument('after', type=Path)
    args = parser.parse_args()
    if args.command == 'snapshot':
        with Runner() as runner:
            data = {'tables': table_digests(runner.conn), 'exports': export_digests(args.exports),
                    'reports': report_digests(runner, args.fixture)}
        args.out.write_text(json.dumps(data, indent=1, sort_keys=True))
        print(f"{len(data['tables'])} tables, {len(data['exports'])} exports, {len(data['reports'])} report queries")
        return 0
    before, after = json.loads(args.before.read_text()), json.loads(args.after.read_text())
    failures = 0
    for section in ('tables', 'exports', 'reports'):
        keys = sorted(set(before[section]) | set(after[section]))
        diff = [k for k in keys if before[section].get(k) != after[section].get(k)]
        print(f'{section}: {len(keys) - len(diff)}/{len(keys)} identical')
        for k in diff:
            print(f'  DIFF {k[:120]}: {before[section].get(k)} -> {after[section].get(k)}')
        failures += len(diff)
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
