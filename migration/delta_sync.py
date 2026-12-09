"""Incremental-load delta sync for the parallel-run coexistence window (s5.1).

Oracle-family sources have no mongosync, so currency is kept by incremental
loads: each production cycle re-queries every source table's high-watermark
pair (row count + MAX(ORA_ROWSCN), one scan per table) and compares it with
the committed watermark state. A table whose watermark moved is reloaded
through the run's one shared loader (migration/loader.py) at collection
granularity; a quiet table is never touched. With the source frozen, every
cycle must detect zero deltas, write nothing to the target, and still record
full evidence: the watermarks, the target-vs-source count cross-check, and
the cycle verdict.

    python -m migration.delta_sync \
        --cycle 1 \
        --source-dsn-secret OW_TP_ORACLE_RO_JSON \
        --target-uri-secret MONGODB_ATLAS_URI_SCOPED \
        --target-db tp_mongodb_20261208T155825Z

Secrets are environment-variable NAMES only; values are read from the
environment and never printed or persisted. The source secret JSON is the
harness shape {"user","password","dsn","schema"}; its HMAC fingerprint is
recorded (never the value) so evidence binds to the frozen source in
.migration/connectivity.json. Evidence lands at
.migration/recon/continuous/cycle-<N>/delta_sync.json and the watermark state
at .migration/sync/state.json, both committed on the worker branch.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import hmac
import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from migration.loader import LoaderError, connect_oracle, load_collection  # noqa: E402


def _secret(name: str) -> str:
    import os

    value = os.environ.get(name)
    if not value:
        raise LoaderError(f"secret env var {name} is not set")
    return value


def _fingerprint(secret_raw: str) -> str | None:
    import os

    salt = os.environ.get("RECON_REDACT_SALT")
    if not salt:
        return None
    digest = hmac.new(salt.encode(), secret_raw.encode(), hashlib.sha256).hexdigest()
    return f"hmac-sha256:{digest[:16]}"


def _git_head(workspace: Path) -> str:
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=workspace,
                          capture_output=True, text=True, check=True).stdout.strip()


def probe_watermarks(conn, tables: list[str]) -> dict:
    """One scan per table: row count plus the table's modification watermark.

    ORA_ROWSCN is Oracle's per-row (block-level) system change number; the pair
    (COUNT(*), MAX(ORA_ROWSCN)) moves on any insert or update, and a delete
    always drops the count, so the pair is a complete table-level delta
    detector. Empty tables watermark as NULL.
    """
    out = {}
    cur = conn.cursor()
    for table in tables:
        cur.execute(f'SELECT COUNT(*), MAX(ORA_ROWSCN) FROM "{table}"')
        count, max_scn = cur.fetchone()
        out[table] = {"count": int(count), "max_scn": int(max_scn) if max_scn is not None else None}
    return out


def count_changed_rows(conn, table: str, prev_max_scn: int) -> int:
    cur = conn.cursor()
    cur.execute(f'SELECT COUNT(*) FROM "{table}" WHERE ORA_ROWSCN > :s', s=prev_max_scn)
    return int(cur.fetchone()[0])


def mongo_counts(client, target_db: str, collections: list[str]) -> dict:
    """Per-collection document count plus existence: a missing collection reads
    as count 0, which must not pass the drift check for a legitimately empty
    unit."""
    db = client[target_db]
    existing = set(db.list_collection_names())
    return {c: {"count": db[c].count_documents({}), "exists": c in existing} for c in collections}


class _StagedDb:
    """Database shim redirecting a collection name to its staging namespace, so a
    drift reload builds the replacement beside the live collection and swaps it
    in with one rename instead of dropping the live data first. The per-invocation
    token keeps overlapping repair runs from sharing a staging name."""

    def __init__(self, db, token: str):
        self._db = db
        self._token = token

    def staged_name(self, name: str) -> str:
        return f"{name}__delta_stage_{self._token}"

    def __getitem__(self, name):
        return self._db[self.staged_name(name)]

    def create_collection(self, name):
        return self._db.create_collection(self.staged_name(name))


def run(args) -> dict:
    workspace = Path(args.workspace).resolve()
    spec = json.loads((workspace / ".migration" / "mapping_spec.json").read_text())
    units = json.loads((workspace / ".migration" / "units.json").read_text())
    allowed = json.loads((workspace / ".migration" / "allowed_targets.json").read_text())
    connectivity = json.loads((workspace / ".migration" / "connectivity.json").read_text())

    if args.target_db not in allowed.get("databases", []):
        raise LoaderError(f"target database {args.target_db} is not in .migration/allowed_targets.json")

    spec_by_name = {c["collection"]: c for c in spec["collections"]}
    tables: set[str] = set()
    table_collections: dict[str, set[str]] = {}
    root_count_check: dict[str, str] = {}  # collection -> root_table
    all_collections: list[str] = []
    for unit in units["units"]:
        for coll_name in unit["collections"]:
            coll = spec_by_name[coll_name]
            all_collections.append(coll_name)
            root_count_check[coll_name] = coll["root_table"]
            watched = [coll["root_table"]]
            watched += [e["child_table"] for e in coll.get("embeds", []) if e.get("child_table")]
            # extended_reference sources: a change there invalidates the copies
            # this collection holds, so it owns the reload too.
            watched += [cf["from_table"] for cf in coll.get("copied_fields", [])]
            for t in watched:
                tables.add(t)
                table_collections.setdefault(t, set()).add(coll_name)

    secret_raw = _secret(args.source_dsn_secret)
    fingerprint = _fingerprint(secret_raw)
    expected = (connectivity.get("source") or {}).get("server")
    if expected and fingerprint is None:
        raise LoaderError(
            "RECON_REDACT_SALT is not set: cannot verify the frozen-source "
            "fingerprint against connectivity.json; refusing to run unbound")
    if fingerprint is not None and expected and fingerprint != expected:
        raise LoaderError(
            f"source fingerprint {fingerprint} does not match connectivity.json {expected}: "
            "refusing to run against an unbound source")
    secret = json.loads(secret_raw)
    schema = secret.get("schema")

    conn = connect_oracle(secret_raw, schema)
    watermarks = probe_watermarks(conn, sorted(tables))

    from pymongo import MongoClient
    from pymongo.errors import AutoReconnect, ServerSelectionTimeoutError

    client = MongoClient(_secret(args.target_uri_secret))
    target_counts = None
    for attempt in range(5):
        try:
            target_counts = mongo_counts(client, args.target_db, all_collections)
            break
        except (AutoReconnect, ServerSelectionTimeoutError):
            if attempt == 4:
                raise
            time.sleep(2 * attempt + 1)

    state_path = workspace / ".migration" / "sync" / "state.json"
    prior = json.loads(state_path.read_text()) if state_path.exists() else None
    prior_wm = (prior or {}).get("watermarks", {})

    table_rows = []
    drift_tables = []
    for table in sorted(watermarks):
        now = watermarks[table]
        prev = prior_wm.get(table)
        delta = prev is not None and (prev["count"] != now["count"] or prev["max_scn"] != now["max_scn"])
        row = {"table": table, "count": now["count"], "max_scn": now["max_scn"],
               "prev_count": prev["count"] if prev else None,
               "prev_max_scn": prev["max_scn"] if prev else None,
               "delta_detected": bool(delta)}
        if delta:
            drift_tables.append(table)
            if prev["max_scn"] is not None and now["max_scn"] is not None and now["max_scn"] > prev["max_scn"]:
                row["rows_past_watermark"] = count_changed_rows(conn, table, prev["max_scn"])
            row["delete_signal"] = now["count"] < prev["count"]
        table_rows.append(row)

    collection_rows = []
    count_mismatches = []
    for coll_name in sorted(all_collections):
        root = root_count_check[coll_name]
        src = watermarks[root]["count"]
        tgt = target_counts[coll_name]
        match = tgt["exists"] and src == tgt["count"]
        if not match:
            count_mismatches.append(coll_name)
        collection_rows.append({"collection": coll_name, "root_table": root,
                                "source_root_count": src, "target_count": tgt["count"],
                                "target_exists": tgt["exists"], "match": match})

    actions = []
    if drift_tables or count_mismatches:
        # Fix on the migrated side only: reload every collection that owns a
        # moved table or whose target count disagrees, through the shared loader.
        reloads = set(count_mismatches)
        for t in drift_tables:
            reloads |= table_collections.get(t, set())
        canon_rules = spec.get("canonicalization", {}).get("rules", [])
        date_fmt = next((r["params"]["format"] for r in canon_rules
                         if r.get("rule") == "date_string_to_date" and "format" in r.get("params", {})), None)
        import uuid

        db = client[args.target_db]
        # Unique tokens mean an interrupted run's leftover stage is never reused;
        # sweep any survivors before staging fresh replacements.
        for leftover in [n for n in db.list_collection_names() if "__delta_stage_" in n]:
            db.drop_collection(leftover)
        staged = _StagedDb(db, uuid.uuid4().hex[:12])
        for coll_name in sorted(reloads):
            result = load_collection(conn, staged, spec_by_name[coll_name], date_fmt)
            # Atomic swap: the live collection keeps serving reads until the
            # fully-built replacement renames over it (dropTarget), so a reload
            # never leaves a dropped/empty window; an interrupted run leaves
            # only a stale staging namespace the next reload drops.
            db[staged.staged_name(coll_name)].rename(coll_name, dropTarget=True)
            actions.append({"action": "incremental_reload", "staged": True, **result})
        target_counts = mongo_counts(client, args.target_db, all_collections)
        for row in collection_rows:
            row["target_count_post_sync"] = target_counts[row["collection"]]["count"]
            row["match_post_sync"] = (target_counts[row["collection"]]["exists"]
                                      and row["source_root_count"] == target_counts[row["collection"]]["count"])

    verdict = "ZERO_DELTA" if not drift_tables and not count_mismatches else "DRIFT"
    evidence = {
        "kind": "delta-sync-cycle",
        "plan_step": "s5.1-delta-sync",
        "cycle": args.cycle,
        "run_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "mechanism": "incremental-load",
        "sync_mechanism_note": "oracle family: no mongosync; per-cycle high-watermark "
                               "(COUNT(*), MAX(ORA_ROWSCN)) re-query per source table plus "
                               "target-vs-source count cross-check; moved tables reload "
                               "through the shared loader at collection granularity",
        "mode": "continuous",
        "git_head": _git_head(workspace),
        "target_db": args.target_db,
        "source_db": connectivity.get("source", {}).get("database"),
        "source_server": fingerprint,
        "redacted": True,
        "redaction_salted": fingerprint is not None,
        "mapping_version": "map-draft-2",
        "mapping_sha256": hashlib.sha256((workspace / ".migration" / "mapping_spec.json").read_bytes()).hexdigest(),
        "recon_tolerances_version": "tol-2",
        "tolerance_sha256": hashlib.sha256((workspace / ".migration" / "recon_tolerances.json").read_bytes()).hexdigest(),
        "baseline": prior is None,
        "tables": table_rows,
        "collections": collection_rows,
        "actions": actions,
        "delta_rows_total": sum(r.get("rows_past_watermark", 0) for r in table_rows),
        "verdict": verdict,
    }

    out_dir = workspace / ".migration" / "recon" / "continuous" / f"cycle-{args.cycle}"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "delta_sync.json").write_text(json.dumps(evidence, indent=1) + "\n")

    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps({
        "kind": "delta-sync-watermarks",
        "updated_at": evidence["run_at"],
        "cycle": args.cycle,
        "watermarks": watermarks,
    }, indent=1) + "\n")

    return evidence


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="migration.delta_sync", description=__doc__)
    parser.add_argument("--cycle", required=True, type=int)
    parser.add_argument("--source-dsn-secret", required=True)
    parser.add_argument("--target-uri-secret", required=True)
    parser.add_argument("--target-db", required=True)
    parser.add_argument("--workspace", default=".")
    args = parser.parse_args(argv)
    try:
        evidence = run(args)
    except LoaderError as exc:
        print(f"delta sync error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"cycle": evidence["cycle"], "verdict": evidence["verdict"],
                      "baseline": evidence["baseline"],
                      "delta_rows_total": evidence["delta_rows_total"],
                      "out": f".migration/recon/continuous/cycle-{evidence['cycle']}/delta_sync.json"}, indent=1))
    return 0 if evidence["verdict"] == "ZERO_DELTA" else 1


if __name__ == "__main__":
    raise SystemExit(main())
