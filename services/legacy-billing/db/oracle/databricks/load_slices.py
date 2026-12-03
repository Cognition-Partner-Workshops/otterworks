"""Land OW_BILLING tables 1:1 into the run-scoped ow_tp.mig_<run>_<slice> schemas.

Reads Oracle with the read-only ORACLE_BILLING_RO_DSN (user/pass@host:port/service), stages
Parquet in the run landing volume and (re)creates each Delta table as a full refresh, so a
rerun lands the same shape and rows. Databricks auth comes from the standard DATABRICKS_* env.

    python load_slices.py [TABLE ...]
"""
import argparse, json, os, tempfile, time
from pathlib import Path

import oracledb, pyarrow as pa, pyarrow.parquet as pq
from databricks.sdk import WorkspaceClient

REPO = Path(__file__).resolve().parents[5]
POLICY = json.loads((REPO / ".migration/policy.json").read_text())
SLICES = json.loads((REPO / ".migration/slices.json").read_text())["slices"]
CAT = POLICY["targets"]["catalog"]
WAREHOUSE = POLICY["targets"]["warehouse_http_path"].rsplit("/", 1)[-1]
w = WorkspaceClient()


def sql(stmt, timeout=600):
    r = w.statement_execution.execute_statement(warehouse_id=WAREHOUSE, statement=stmt, wait_timeout="30s")
    t0 = time.time()
    while r.status.state.value in ("PENDING", "RUNNING"):
        if time.time() - t0 > timeout:
            raise TimeoutError(stmt[:80])
        time.sleep(2)
        r = w.statement_execution.get_statement(r.statement_id)
    if r.status.state.value != "SUCCEEDED":
        raise RuntimeError(f"{r.status.state.value}: {r.status.error.message if r.status.error else ''} :: {stmt[:120]}")
    return r.result.data_array if r.result and r.result.data_array else []


def types(c):
    t = c["typ"]
    if t in ("VARCHAR2", "CHAR", "NVARCHAR2", "NCHAR", "CLOB"):
        return "STRING", pa.string(), t + (f"({c['length']})" if t != "CLOB" else "")
    if t == "NUMBER":
        p, s = int(c["prec"]), int(c["scale"] or 0)
        if s == 0 and p <= 18:
            return "BIGINT", pa.int64(), f"NUMBER({p},0)"
        return f"DECIMAL({p},{s})", pa.decimal128(p, s), f"NUMBER({p},{s})"
    if t == "DATE" or t.startswith("TIMESTAMP"):
        return "TIMESTAMP_NTZ", pa.timestamp("us"), t
    raise ValueError(t)


def oracle_metadata(cur, owner):
    meta, pks = {}, {}
    cur.execute("SELECT table_name, column_name, data_type, data_precision, data_scale, char_length, nullable "
                "FROM all_tab_columns WHERE owner = :o ORDER BY table_name, column_id", o=owner)
    for t, col, typ, prec, scale, length, nullable in cur:
        meta.setdefault(t, []).append(dict(name=col, typ=typ, prec=prec, scale=scale, length=length, nullable=nullable))
    cur.execute("SELECT c.table_name, cc.column_name FROM all_constraints c JOIN all_cons_columns cc "
                "ON cc.owner = c.owner AND cc.constraint_name = c.constraint_name "
                "WHERE c.owner = :o AND c.constraint_type = 'P' ORDER BY c.table_name, cc.position", o=owner)
    for t, col in cur:
        pks.setdefault(t, []).append(col)
    return meta, pks


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tables", nargs="*")
    args = ap.parse_args()
    run, only = POLICY["targets"]["schema_prefix"].rstrip("_"), {t.upper() for t in args.tables}
    unknown = only - {fq.split(".")[1] for sl in SLICES for fq in sl["tables"]}
    if unknown:
        ap.error(f"not in .migration/slices.json: {', '.join(sorted(unknown))}")
    vol = f"/Volumes/{CAT}/{run}_bronze/landing"
    up, hp = os.environ["ORACLE_BILLING_RO_DSN"].split("@", 1)
    user, pw = up.split("/", 1)
    oracledb.defaults.fetch_decimals = True
    con = oracledb.connect(user=user, password=pw, dsn=hp)
    cur = con.cursor()
    meta, pks = oracle_metadata(cur, "OW_BILLING")
    tmp = tempfile.TemporaryDirectory(prefix=f"{run}_")
    stage = Path(tmp.name)
    for sl in SLICES:
        schema = f"{run}_{sl['id'].replace('-', '_')}"
        objects = []
        for fq in sl["tables"]:
            T = fq.split(".")[1]; t = T.lower(); cols = meta[T]; tt = [types(c) for c in cols]
            objects.append({"object": t, "root_table": fq,
                            "key": {"source": pks[T], "target": [k.lower() for k in pks[T]]},
                            "fields": [{"source": c["name"], "target": c["name"].lower(), "source_type": x[2],
                                        "target_type": x[0].lower()} for c, x in zip(cols, tt)]})
            if only and T not in only:
                continue
            t0 = time.time()
            cur.arraysize = 5000
            cur.execute("SELECT " + ", ".join(f'"{c["name"]}"' for c in cols) + f" FROM {fq}")
            schema_pa = pa.schema([(c["name"].lower(), x[1]) for c, x in zip(cols, tt)])
            path, n = stage / f"{t}.parquet", 0
            with pq.ParquetWriter(path, schema_pa) as wr:
                while rows := cur.fetchmany():
                    n += len(rows)
                    wr.write_table(pa.Table.from_pylist([dict(zip(schema_pa.names, r)) for r in rows], schema=schema_pa))
            with open(path, "rb") as fh:
                w.files.upload(f"{vol}/{t}.parquet", fh, overwrite=True)
            coldefs = ", ".join(f"{c['name'].lower()} {x[0]}" + (" NOT NULL" if c["nullable"] == "N" else "")
                                for c, x in zip(cols, tt))
            pk = ", ".join(k.lower() for k in pks[T])
            sql(f"CREATE OR REPLACE TABLE {CAT}.{schema}.{t} ({coldefs}, CONSTRAINT pk_{t} PRIMARY KEY ({pk})) "
                f"COMMENT 'OW_BILLING.{T} migrated 1:1 (run {run}, {sl['id']})' "
                f"TBLPROPERTIES (delta.enableChangeDataFeed = true)")
            sel = ", ".join(f"CAST({c['name'].lower()} AS {x[0]}) AS {c['name'].lower()}" for c, x in zip(cols, tt))
            sql(f"INSERT INTO {CAT}.{schema}.{t} SELECT {sel} FROM read_files('{vol}/{t}.parquet', format => 'parquet')")
            cnt = int(sql(f"SELECT count(*) FROM {CAT}.{schema}.{t}")[0][0])
            print(T, schema, "oracle", n, "target", cnt, f"{time.time() - t0:.0f}s", flush=True)
        d = REPO / ".migration/recon" / sl["id"] / "inputs"
        d.mkdir(parents=True, exist_ok=True)
        (d / "mapping.json").write_text(json.dumps({"version": "map-2026-12-02-v1", "rerun_posture": "first_run_baseline",
                                                    "objects": objects}, indent=1))
    tmp.cleanup()
    print("DONE")


if __name__ == "__main__":
    main()
