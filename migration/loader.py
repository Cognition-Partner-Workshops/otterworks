"""Shared Oracle -> MongoDB loader/seed entry point for this migration run.

Every batch loads through this module (never a private copy):

    python -m migration.loader \
        --unit plans --mode fixture \
        --source-dsn-secret ORACLE_FIXTURE_JSON \
        --target-uri-secret MONGO_LOCAL_URI \
        --target-db tp_mongodb_20261208T155825Z

Secrets are passed by environment-variable NAME only; values are read from the
environment and never printed or persisted. The source secret JSON is
{"user","password","dsn"} (optionally "schema"); the target secret is a MongoDB
URI. `--mode fixture` reads the local fixture Oracle (the fixture user owns its
tables, so no schema switch); `--mode live` reads the frozen source and resolves
the schema from .migration/census.json unless --source-schema is given.

Behavior is driven entirely by .migration/mapping_spec.json + units.json:
extracts each collection's root table (plus array-embed children and
extended_reference copied_fields joins), converts every field per its declared
bson_type and canonicalization rules, drops and recreates the target namespace
on every run, creates every declared index at load time, and writes explicit
BSON nulls (fields without null_missing_equiv compare None != missing).
"""

from __future__ import annotations

import argparse
import datetime as dt
import decimal
import json
import os
import re
import sys
import time
from pathlib import Path

IDENTIFIER_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_$#]*$")

# Token sets mirror recon/canon.py _yn_to_bool / int_to_bool defaults exactly.
YN_TRUE = {"Y", "T", "1", "TRUE", "YES"}
YN_FALSE = {"N", "F", "0", "FALSE", "NO"}


class LoaderError(Exception):
    pass


def _secret(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise LoaderError(f"secret env var {name} is not set")
    return value


def _parse_oracle_secret(raw: str) -> dict:
    try:
        secret = json.loads(raw)
    except ValueError as exc:
        raise LoaderError("source secret is not JSON") from exc
    missing = {"user", "password", "dsn"} - set(secret)
    if missing:
        raise LoaderError(f"source secret missing keys: {sorted(missing)}")
    return secret


def _number_as_decimal(number_type):
    """Fetch non-integer NUMBER as Decimal; mirrors the recon harness adapter so
    the loader and the harness read identical source values."""

    def handler(cursor, metadata):
        if metadata.type_code is number_type and not (metadata.scale == 0 and metadata.precision):
            return cursor.var(decimal.Decimal, arraysize=cursor.arraysize)

    return handler


def connect_oracle(secret_json: str, schema: str | None):
    import oracledb

    secret = _parse_oracle_secret(secret_json)
    schema = schema or secret.get("schema")
    if schema is not None and not IDENTIFIER_RE.match(schema):
        raise LoaderError(f"invalid schema identifier: {schema!r}")
    conn = oracledb.connect(user=secret["user"], password=secret["password"], dsn=secret["dsn"])
    conn.outputtypehandler = _number_as_decimal(oracledb.DB_TYPE_NUMBER)
    if schema:
        conn.cursor().execute(f"ALTER SESSION SET CURRENT_SCHEMA = {schema}")
    return conn


def _quote(identifier: str) -> str:
    if not IDENTIFIER_RE.match(identifier):
        raise LoaderError(f"invalid identifier: {identifier!r}")
    return f'"{identifier}"'


def fetch_rows(conn, table: str, columns: list[str]) -> list[dict]:
    cols = [_quote(c) for c in dict.fromkeys(columns)]
    cur = conn.cursor()
    cur.execute(f"SELECT {', '.join(cols)} FROM {_quote(table)} ORDER BY {', '.join(cols[:1])}")
    names = [d[0] for d in cur.description]
    return [dict(zip(names, row)) for row in cur]


def _to_bool(value):
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, str):
        token = value.strip().upper()
        if token in YN_TRUE:
            return True
        if token in YN_FALSE:
            return False
        return value  # unknown token: store raw so the harness surfaces it, per canon policy
    if isinstance(value, (int, decimal.Decimal)):
        return bool(value) if value in (0, 1) else value
    return value


def convert_value(value, bson_type: str, rules: list[str], field: dict,
                  default_date_format: str | None = None):
    """Convert one source value to its BSON representation. Nulls stay null and
    are always written explicitly; conversions mirror recon/canon.py so loaded
    values canonicalize equal to the source."""
    from bson.decimal128 import Decimal128
    from bson.int64 import Int64

    if value is None:
        return None
    if bson_type == "string":
        text = value if isinstance(value, str) else str(value)
        if "rstrip_spaces" in rules:
            text = text.rstrip(" ")
        if "empty_string_is_null" in rules and text == "":
            return None
        return text
    if bson_type == "long":
        # bson_type long means BSON int64; PyMongo encodes small python ints as
        # int32 unless given an explicit Int64.
        return Int64(int(value))
    if bson_type == "decimal":
        return Decimal128(str(decimal.Decimal(str(value))))
    if bson_type == "bool":
        return _to_bool(value)
    if bson_type == "date":
        if isinstance(value, dt.datetime):
            return value.replace(microsecond=(value.microsecond // 1000) * 1000)
        if isinstance(value, dt.date):
            return dt.datetime(value.year, value.month, value.day)
        if isinstance(value, str):
            # Field-level format wins; otherwise the spec's canonicalization
            # default for date_string_to_date applies.
            fmt = field.get("date_format") or default_date_format
            if fmt:
                try:
                    return dt.datetime.strptime(value.strip(), fmt)
                except ValueError:
                    return None  # unparseable text dates load as null; the raw copy keeps the source text
        raise LoaderError(f"cannot convert {type(value).__name__} to date for {field.get('target')}")
    if bson_type == "array":
        if isinstance(value, list):
            return value
        items = [p.strip() for p in str(value).split(",")]
        return [p for p in items if p != ""]
    raise LoaderError(f"unsupported bson_type {bson_type!r} for field {field.get('target')}")


def _set_nested(doc: dict, dotted: str, value) -> None:
    parts = dotted.split(".")
    node = doc
    for part in parts[:-1]:
        node = node.setdefault(part, {})
    node[parts[-1]] = value


def _field_index(entries: list[dict]) -> dict:
    return {e["source"]: e for e in entries}


def build_document(row: dict, coll: dict, date_fmt: str | None = None) -> dict:
    doc = {}
    key = coll["key"]
    key_fields = _field_index(coll.get("decision", {}).get("key_fields", []))
    targets = key["target"] if isinstance(key["target"], list) else [key["target"]]
    for source_col, target_name in zip(key["source"], targets):
        spec = key_fields.get(source_col)
        value = convert_value(row.get(source_col), spec["bson_type"] if spec else "string",
                              spec["rules"] if spec else [], spec or {"target": target_name}, date_fmt)
        _set_nested(doc, target_name, value)
    for field in coll["fields"]:
        value = convert_value(row.get(field["source"]), field["bson_type"], field["rules"], field, date_fmt)
        _set_nested(doc, field["target"], value)
    return doc


def build_elements(rows: list[dict], embed: dict, date_fmt: str | None = None) -> list[dict]:
    child_fields = _field_index(embed["child_fields"])
    key_targets = embed["key"]["target"] if isinstance(embed["key"]["target"], list) else [embed["key"]["target"]]
    elements = []
    for row in rows:
        element = {}
        for source_col, target_name in zip(embed["key"]["source"], key_targets):
            spec = child_fields[source_col]
            element[target_name] = convert_value(row.get(source_col), spec["bson_type"], spec["rules"], spec, date_fmt)
        for field in embed["fields"]:
            element[field["target"]] = convert_value(row.get(field["source"]), field["bson_type"],
                                                     field["rules"], field, date_fmt)
        elements.append(element)
    key_names = list(zip(embed["key"]["source"], key_targets))
    elements.sort(key=lambda e: tuple(e[name] for _, name in key_names))
    return elements


def load_collection(conn, mongo_db, coll: dict, date_fmt: str | None = None) -> dict:
    root_cols = list(coll["key"]["source"]) + [f["source"] for f in coll["fields"]]
    join_cols = [c for cf in coll.get("copied_fields", []) for c in cf["join"]["local"]]
    rows = fetch_rows(conn, coll["root_table"], root_cols + join_cols)

    # extended_reference copies: read each remote table once, join locally.
    lookups = {}
    for cf in coll.get("copied_fields", []):
        remote_cols = list(cf["join"]["remote"]) + [f["source"] for f in cf["fields"]]
        remote_rows = fetch_rows(conn, cf["from_table"], remote_cols)
        lookups[cf["path"]] = {tuple(str(r[c]) for c in cf["join"]["remote"]): r for r in remote_rows}

    embed_children = {}
    for embed in coll.get("embeds", []):
        if embed["shape"] != "array":
            raise LoaderError(f"embed shape {embed['shape']!r} on {coll['collection']} is not "
                              "implemented in the shared loader; the owning batch extends it")
        child_cols = list(embed["parent_key"]) + [f["source"] for f in embed["child_fields"]]
        child_rows = fetch_rows(conn, embed["child_table"], child_cols)
        grouped: dict[tuple, list[dict]] = {}
        for child in child_rows:
            grouped.setdefault(tuple(str(child[c]) for c in embed["parent_key"]), []).append(child)
        embed_children[embed["array_path"]] = (embed, grouped)

    docs = []
    for row in rows:
        doc = build_document(row, coll, date_fmt)
        for cf in coll.get("copied_fields", []):
            join_key = tuple(str(row.get(c)) for c in cf["join"]["local"])
            remote = lookups[cf["path"]].get(join_key)
            for field in cf["fields"]:
                value = convert_value(remote.get(field["source"]) if remote else None,
                                      field["bson_type"], field["rules"], field, date_fmt)
                _set_nested(doc, field["target"], value)
        parent_key = tuple(str(row.get(c)) for c in coll["key"]["source"])
        for array_path, (embed, grouped) in embed_children.items():
            elements = build_elements(grouped.get(parent_key, []), embed, date_fmt)
            _set_nested(doc, array_path, elements)
        docs.append(doc)

    target = mongo_db[coll["collection"]]
    target.drop()
    # Recreate explicitly even when the unit has no rows or indexes: insert_many
    # skips empty inputs and index creation is the only other thing that
    # materializes a collection, so without this an empty unit silently loses
    # its namespace and Tier 1 fails.
    mongo_db.create_collection(coll["collection"])
    for index in coll.get("indexes", []):
        keys = [(name, direction) for name, direction in index["keys"]]
        target.create_index(keys, unique=bool(index.get("unique", False)))
    if docs:
        target.insert_many(docs)
    return {"collection": coll["collection"], "root_table": coll["root_table"],
            "rows": len(docs), "indexes": len(coll.get("indexes", []))}


def resolve_schema(workspace: Path, unit_tables: list[str], mode: str, explicit: str | None) -> str | None:
    if explicit:
        return explicit
    if mode != "live":
        return None  # fixture user owns its tables
    census_path = workspace / ".migration" / "census.json"
    if not census_path.exists():
        return None
    census = json.loads(census_path.read_text())
    tables = census.get("tables", {})
    schemas = {tables[t]["schema"] for t in unit_tables if t in tables and tables[t].get("schema")}
    return schemas.pop() if len(schemas) == 1 else None


def run(args) -> dict:
    workspace = Path(args.workspace)
    spec = json.loads((workspace / ".migration" / "mapping_spec.json").read_text())
    units = json.loads((workspace / ".migration" / "units.json").read_text())
    allowed = json.loads((workspace / ".migration" / "allowed_targets.json").read_text())

    if args.target_db not in allowed.get("databases", []):
        raise LoaderError(f"target database {args.target_db} is not in .migration/allowed_targets.json")

    unit = next((u for u in units["units"] if u["id"] == args.unit), None)
    if unit is None:
        raise LoaderError(f"unit {args.unit!r} not in .migration/units.json")
    collections = [c for c in spec["collections"] if c["collection"] in unit["collections"]]
    missing = set(unit["collections"]) - {c["collection"] for c in collections}
    if missing:
        raise LoaderError(f"unit {args.unit} collections missing from mapping spec: {sorted(missing)}")

    canon_rules = spec.get("canonicalization", {}).get("rules", [])
    date_fmt = next((r["params"]["format"] for r in canon_rules
                     if r.get("rule") == "date_string_to_date" and "format" in r.get("params", {})), None)

    schema = resolve_schema(workspace, unit["tables"], args.mode, args.source_schema)
    conn = connect_oracle(_secret(args.source_dsn_secret), schema)

    from pymongo import MongoClient
    from pymongo.errors import AutoReconnect, ServerSelectionTimeoutError

    client = MongoClient(_secret(args.target_uri_secret))
    mongo_db = client[args.target_db]

    # The demo M0 cluster's TLS handshake flakes intermittently; the loader is
    # idempotent (drop + recreate per run), so retrying the whole load is safe.
    for attempt in range(5):
        try:
            results = [load_collection(conn, mongo_db, coll, date_fmt) for coll in collections]
            break
        except (AutoReconnect, ServerSelectionTimeoutError):
            if attempt == 4:
                raise
            time.sleep(2 * attempt + 1)
    return {"unit": args.unit, "mode": args.mode, "target_db": args.target_db,
            "source_schema": schema, "collections": results}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="migration.loader", description=__doc__)
    parser.add_argument("--unit", required=True)
    parser.add_argument("--mode", required=True, choices=["fixture", "live"])
    parser.add_argument("--source-dsn-secret", required=True,
                        help="name of the env var holding the Oracle secret JSON")
    parser.add_argument("--target-uri-secret", required=True,
                        help="name of the env var holding the MongoDB URI")
    parser.add_argument("--target-db", required=True)
    parser.add_argument("--source-schema", default=None)
    parser.add_argument("--workspace", default=".")
    args = parser.parse_args(argv)
    try:
        summary = run(args)
    except LoaderError as exc:
        print(f"loader error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
