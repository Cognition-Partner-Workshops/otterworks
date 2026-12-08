"""Apply Alembic migrations at service start."""

from __future__ import annotations

import asyncio
from pathlib import Path

import structlog
from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import AsyncEngine

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

logger = structlog.get_logger()

SERVICE_ROOT = Path(__file__).resolve().parents[2]

# Revision that matches a schema created by ``Base.metadata.create_all`` before
# the service ran migrations on boot, and the tables that revision owns.
LEGACY_BASELINE = "001"
LEGACY_BASELINE_TABLES = frozenset({"documents", "document_versions", "comments", "templates"})


def _alembic_config() -> Config:
    cfg = Config(str(SERVICE_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(SERVICE_ROOT / "alembic"))
    return cfg


def _table_names(sync_conn) -> set[str]:  # noqa: ANN001
    return set(inspect(sync_conn).get_table_names())


def _db_revision(sync_conn) -> str | None:  # noqa: ANN001
    return sync_conn.execute(text("SELECT version_num FROM alembic_version")).scalar()


async def upgrade_to_head(engine: AsyncEngine) -> None:
    async with engine.connect() as conn:
        tables = await conn.run_sync(_table_names)
        revision = await conn.run_sync(_db_revision) if "alembic_version" in tables else None
    cfg = _alembic_config()
    known = {script.revision for script in ScriptDirectory.from_config(cfg).walk_revisions()}
    if revision and revision not in known:
        # A newer image migrated this database and was rolled back. Its revisions
        # are additive, so serve on the newer schema rather than crash-looping.
        logger.warning("alembic_revision_ahead_of_image", revision=revision)
        return
    legacy = tables & LEGACY_BASELINE_TABLES
    if legacy and "alembic_version" not in tables:
        missing = LEGACY_BASELINE_TABLES - tables
        if missing:
            raise RuntimeError(
                "database has an unversioned partial schema: found "
                f"{sorted(legacy)} but not {sorted(missing)}; restore or drop the "
                f"schema before starting (refusing to stamp revision {LEGACY_BASELINE})"
            )
        logger.info("alembic_stamping_legacy_schema", revision=LEGACY_BASELINE)
        await asyncio.to_thread(command.stamp, cfg, LEGACY_BASELINE)
    await asyncio.to_thread(command.upgrade, cfg, "head")
    logger.info("alembic_upgraded", revision="head")
