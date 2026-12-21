"""Shared pytest fixtures for local Databricks PySpark/Delta parity tests."""

from __future__ import annotations

import contextlib
import io
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
DATABRICKS_ROOT = Path(__file__).resolve().parents[1]
INFA_ESTATE = REPO_ROOT / "etl" / "informatica"
SPARK_ESTATE = REPO_ROOT / "etl" / "spark"

for p in (str(REPO_ROOT), str(DATABRICKS_ROOT), str(INFA_ESTATE)):
    if p not in sys.path:
        sys.path.insert(0, p)

from databricks.common.runtime import PipelineConfig, get_spark  # noqa: E402


@pytest.fixture(scope="session")
def spark():
    session = get_spark("otterworks-databricks-tests")
    yield session
    session.stop()


def _pg_connect(dbname: str, port: str | int):
    import psycopg
    from runner import db

    return psycopg.connect(
        host=db.env("TD_HOST"),
        port=int(port),
        dbname=dbname,
        user=db.env("TD_USER"),
        password=db.env("TD_PASSWORD"),
        autocommit=True,
        connect_timeout=3,
    )


@pytest.fixture(scope="session")
def pg_server():
    from runner import db

    port = db.env("TD_PORT")
    try:
        _pg_connect(db.env("TD_DB"), port).close()
        yield port
        return
    except Exception:
        pass

    if os.environ.get("TD_PORT") or not shutil.which("docker"):
        pytest.skip("no PostgreSQL reachable through TD_* and docker is unavailable")

    name = f"sfx-d1110-dbx-oracle-{uuid.uuid4().hex[:6]}"
    subprocess.run(
        [
            "docker", "run", "-d", "--rm", "--name", name,
            "--label", "sfx.run_token=sfx-d1110",
            "-e", "POSTGRES_HOST_AUTH_METHOD=trust",
            "-e", "POSTGRES_DB=teradata",
            "-p", "127.0.0.1::5432",
            "postgres:16",
        ],
        check=True,
        capture_output=True,
    )
    port = (
        subprocess.run(["docker", "port", name, "5432/tcp"], check=True, capture_output=True, text=True)
        .stdout.split(":")[-1]
        .strip()
    )
    for _ in range(60):
        try:
            _pg_connect("teradata", port).close()
            break
        except Exception:
            time.sleep(1)
    try:
        yield port
    finally:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True)


@pytest.fixture()
def infa_oracle(pg_server, tmp_path, monkeypatch):
    """Fresh PostgreSQL DB loaded with Informatica fixture schema + runner helper."""
    from runner import db
    from runner.repo import Repository
    from runner.workflow import Integration

    dbname = f"sfx_dbx_t_{uuid.uuid4().hex[:8]}"
    admin_db = db.env("TD_DB") if not os.environ.get("TD_DB") else os.environ["TD_DB"]
    with _pg_connect(admin_db, pg_server) as c:
        c.execute(f"CREATE DATABASE {dbname}")
    fixture_dir = INFA_ESTATE / "tests" / "fixture"
    with _pg_connect(dbname, pg_server) as c:
        c.execute((fixture_dir / "bootstrap.sql").read_text(encoding="utf-8"))

    monkeypatch.setenv("TD_PORT", str(pg_server))
    monkeypatch.setenv("TD_DB", dbname)
    monkeypatch.setenv("LANDING_DIR", str(fixture_dir / "landing"))
    monkeypatch.setenv("PMROOTDIR", str(tmp_path / "infa_shared"))

    conn = _pg_connect(dbname, pg_server)
    params = [str(INFA_ESTATE / "params" / "sfx_d1110_daily.par")]

    def run_workflow(folder: str, workflow: str, mappings: str | None = None):
        if mappings is not None:
            monkeypatch.setenv("MAPPINGS", mappings)
        else:
            monkeypatch.delenv("MAPPINGS", raising=False)
        repo = Repository(str(INFA_ESTATE / "repository"))
        return Integration(repo, params).run_workflow(folder, workflow)

    try:
        yield {
            "conn": conn,
            "landing_dir": str(fixture_dir / "landing"),
            "pmrootdir": str(tmp_path / "infa_shared"),
            "run_workflow": run_workflow,
        }
    finally:
        conn.close()
        with _pg_connect("postgres", pg_server) as c:
            c.execute(f"DROP DATABASE IF EXISTS {dbname} WITH (FORCE)")


@pytest.fixture()
def infa_config(tmp_path) -> PipelineConfig:
    fixture_landing = str(INFA_ESTATE / "tests" / "fixture" / "landing")
    return PipelineConfig(
        delta_root=str(tmp_path / "delta"),
        landing_dir=fixture_landing,
        load_date="20261109",
    )


@pytest.fixture(scope="session")
def spark_fixture_dir(tmp_path_factory):
    """Deterministic 2000-row Spark fixture (PSVs + binary blobs) generated once per test session."""
    root = tmp_path_factory.mktemp("spark_fixture")
    landing = root / "landing"
    sys.path.insert(0, str(SPARK_ESTATE / "fixture"))
    from generate_fixture import generate  # noqa: E402
    from generate_blobs import generate_blobs  # noqa: E402

    with contextlib.redirect_stdout(io.StringIO()):
        generate(landing, 2000, 1110)
        generate_blobs(landing, 2000, 1110)
    return landing
