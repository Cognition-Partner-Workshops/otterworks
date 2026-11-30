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

# Indexes for the My Documents list and its recent-versions lookup. They are
# created here rather than in an Alembic revision so the schema stays at a
# revision the previous image knows: rolling the image back needs no downgrade,
# and the extra indexes are harmless to older code.
LIST_INDEXES = (
    "CREATE INDEX IF NOT EXISTS ix_documents_owner_listing "
    "ON documents (owner_id, is_deleted, is_template, updated_at)",
    "CREATE INDEX IF NOT EXISTS ix_document_versions_document_version "
    "ON document_versions (document_id, version_number)",
)


def _alembic_config() -> Config:
    cfg = Config(str(SERVICE_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(SERVICE_ROOT / "alembic"))
    return cfg


def _table_names(sync_conn) -> set[str]:  # noqa: ANN001
    return set(inspect(sync_conn).get_table_names())


def _db_revision(sync_conn) -> str | None:  # noqa: ANN001
    return sync_conn.execute(text("SELECT version_num FROM alembic_version")).scalar()


async def ensure_list_indexes(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        tables = await conn.run_sync(_table_names)
        if {"documents", "document_versions"} <= tables:
            for statement in LIST_INDEXES:
                await conn.execute(text(statement))


async def upgrade_to_head(engine: AsyncEngine) -> None:
    async with engine.connect() as conn:
        tables = await conn.run_sync(_table_names)
        revision = await conn.run_sync(_db_revision) if "alembic_version" in tables else None
    cfg = _alembic_config()
    known = {script.revision for script in ScriptDirectory.from_config(cfg).walk_revisions()}
    if revision and revision not in known:
        # A newer image migrated this database and was rolled back; serve on the
        # newer schema instead of failing every boot until someone downgrades.
        logger.warning("alembic_revision_ahead_of_image", revision=revision)
        await ensure_list_indexes(engine)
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
    await ensure_list_indexes(engine)
