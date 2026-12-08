"""Row-for-row comparison of legacy and dbt outputs.

Report files are compared line by line when the legacy query has an ORDER BY, otherwise as
multisets (duplicates count). Lines are compared as exact text: field values, number scale,
NULL rendering and case all have to match.

One legacy behaviour is undefined: when a NOT CASESPECIFIC group holds several spellings
('USD', 'usd'), BTEQ labels it with whichever row its scan meets first. A difference confined
to such a label field (meta.case_label_fields) is reported as case_label_only, never hidden.

Core tables are compared as multisets of rows cast to text, column by column.
"""
import collections
import json
from pathlib import Path

from psycopg import sql

DBT_ROOT = Path(__file__).resolve().parents[1]

# Core tables built by both chains: legacy schema suffix -> table names (dbt models of the same name).
CORE_TABLES = {
    'users': ['app_user', 'user_profile', 'team', 'team_member', 'role_grant', 'sso_identity',
              'user_status_hist', 'login_event', 'user_activity_daily'],
    'billing': ['customer_account', 'customer_account_hist', 'account_hist_batch', 'plan_catalog', 'tax_rate',
                'gl_account', 'gl_journal_line', 'subscription', 'invoice_hdr', 'invoice_line', 'payment',
                'credit_note', 'billing_adj', 'usage_daily'],
    'documents': ['folder', 'document', 'doc_version', 'doc_share', 'doc_tag', 'file_object', 'doc_comment',
                  'collab_session', 'storage_usage_daily'],
    'audit': ['audit_event', 'access_review', 'retention_policy', 'data_export_req', 'compliance_flag',
              'security_alert', 'legal_hold', 'audit_daily_summary', 'audit_recon'],
}


def normalize(line, fields):
    parts = line.split('|')
    for index in fields:
        if index < len(parts):
            parts[index] = parts[index].casefold()
    return '|'.join(parts)


# Rows the legacy chain picks arbitrarily among ties on these keys (QUALIFY ROW_NUMBER with an
# incomplete ORDER BY). A difference confined to which tied row was kept is reported as tie_only.
TIE_KEYS = {'documents.doc_version': ('document_id', 'version_ts')}


def report_specs(business_date):
    manifest = json.loads((DBT_ROOT / 'target' / 'manifest.json').read_text())
    specs = {}
    for node in manifest['nodes'].values():
        meta = node.get('config', {}).get('meta', {})
        if node['resource_type'] == 'model' and 'export' in meta:
            specs[meta['export'].format(business_date=business_date)] = (meta['parity'], meta.get('case_label_fields', []))
    return specs


def read_lines(path):
    return path.read_text(encoding='utf-8').splitlines() if path.is_file() else None


def compare_reports(legacy_dir, dbt_dir, business_date):
    legacy_dir, dbt_dir = Path(legacy_dir), Path(dbt_dir)
    specs = report_specs(business_date)
    names = sorted(set(specs) | {p.name for p in legacy_dir.glob('*.psv')} | {p.name for p in dbt_dir.glob('*.psv')})
    results = []
    for name in names:
        legacy, dbt = read_lines(legacy_dir / name), read_lines(dbt_dir / name)
        mode, label_fields = specs.get(name, ('unmapped', []))
        result = {'report': name, 'mode': mode,
                  'legacy_rows': None if legacy is None else len(legacy),
                  'dbt_rows': None if dbt is None else len(dbt)}
        if legacy is None or dbt is None or mode == 'unmapped':
            result.update(match=False, case_label_only=False,
                          reason='missing on one side' if mode != 'unmapped' else 'no dbt report model')
        elif mode == 'ordered':
            differing = [i for i, (a, b) in enumerate(zip(legacy, dbt)) if a != b]
            if len(legacy) != len(dbt):
                differing.append(min(len(legacy), len(dbt)))
            label_only = bool(differing) and len(legacy) == len(dbt) and all(
                normalize(legacy[i], label_fields) == normalize(dbt[i], label_fields) for i in differing)
            result.update(match=not differing, case_label_only=label_only)
            if differing:
                first = differing[0]
                result.update(reason=f'{len(differing)} differing lines, first at line {first + 1}',
                              legacy_lines=[legacy[i] for i in differing[:5] if i < len(legacy)],
                              dbt_lines=[dbt[i] for i in differing[:5] if i < len(dbt)])
        else:
            a, b = collections.Counter(legacy), collections.Counter(dbt)
            legacy_only, dbt_only = list((a - b).elements()), list((b - a).elements())
            differing = bool(legacy_only or dbt_only)
            label_only = differing and collections.Counter(normalize(x, label_fields) for x in legacy_only) == \
                collections.Counter(normalize(x, label_fields) for x in dbt_only)
            result.update(match=not differing, case_label_only=label_only)
            if differing:
                result.update(reason=f'{len(legacy_only)} legacy-only, {len(dbt_only)} dbt-only rows',
                              legacy_lines=legacy_only[:5], dbt_lines=dbt_only[:5])
        result['passed'] = result['match'] or result['case_label_only']
        results.append(result)
    return results


def table_columns(conn, schema, table):
    return [r[0] for r in conn.execute(
        """SELECT attname FROM pg_attribute WHERE attrelid=%s::regclass AND attnum>0 AND NOT attisdropped
           ORDER BY attnum""", (f'{schema}.{table}',))]


def table_rows(conn, schema, table, columns):
    query = sql.SQL('SELECT {} FROM {}.{}').format(
        sql.SQL(', ').join(sql.SQL('{}::text').format(sql.Identifier(c)) for c in columns),
        sql.Identifier(schema), sql.Identifier(table))
    return collections.Counter(conn.execute(query).fetchall())  # nosemgrep: python.sqlalchemy.security.sqlalchemy-execute-raw-query.sqlalchemy-execute-raw-query -- psycopg sql.Composed with sql.Identifier, not SQLAlchemy


def compare_tables(legacy_conn, dbt_conn, legacy_prefix='sfx', dbt_prefix='sfx'):
    results = []
    for area, tables in CORE_TABLES.items():
        for table in tables:
            columns = table_columns(legacy_conn, f'{legacy_prefix}_{area}', table)
            a = table_rows(legacy_conn, f'{legacy_prefix}_{area}', table, columns)
            b = table_rows(dbt_conn, f'{dbt_prefix}_{area}', table, columns)
            legacy_only, dbt_only = a - b, b - a
            match = not legacy_only and not dbt_only
            tie_only = False
            keys = TIE_KEYS.get(f'{area}.{table}')
            if keys and not match:
                index = [columns.index(k) for k in keys]
                def tie_keys(rows):
                    return collections.Counter(tuple(r[i] for i in index) for r in rows.elements())
                tie_only = tie_keys(legacy_only) == tie_keys(dbt_only)
            results.append({'table': f'{area}.{table}', 'legacy_rows': sum(a.values()), 'dbt_rows': sum(b.values()),
                            'match': match, 'tie_only': tie_only, 'passed': match or tie_only,
                            'legacy_only': sum(legacy_only.values()), 'dbt_only': sum(dbt_only.values()),
                            'sample_legacy_only': [list(r) for r in list(legacy_only)[:2]],
                            'sample_dbt_only': [list(r) for r in list(dbt_only)[:2]]})
    return results
