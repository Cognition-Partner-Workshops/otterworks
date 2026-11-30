"""Boot-time migrations only adopt a legacy schema that is actually complete."""

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import create_async_engine

from app.db import migrate
from app.db.base import Base
from app.models.document import Document


@pytest.fixture
def alembic_calls(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    calls: list[str] = []
    monkeypatch.setattr(migrate.command, "stamp", lambda cfg, rev: calls.append(f"stamp {rev}"))
    monkeypatch.setattr(migrate.command, "upgrade", lambda cfg, rev: calls.append(f"upgrade {rev}"))
    return calls


@pytest.mark.asyncio
async def test_partial_unversioned_schema_refuses_to_stamp(alembic_calls: list[str]) -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(lambda sync: Document.__table__.create(sync))

    with pytest.raises(RuntimeError, match="partial schema"):
        await migrate.upgrade_to_head(engine)
    assert alembic_calls == []


@pytest.mark.asyncio
async def test_complete_legacy_schema_is_stamped_then_upgraded(alembic_calls: list[str]) -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    await migrate.upgrade_to_head(engine)
    assert alembic_calls == [f"stamp {migrate.LEGACY_BASELINE}", "upgrade head"]


@pytest.mark.asyncio
async def test_empty_database_just_upgrades(alembic_calls: list[str]) -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    await migrate.upgrade_to_head(engine)
    assert alembic_calls == ["upgrade head"]


@pytest.mark.asyncio
async def test_database_ahead_of_image_skips_upgrade(alembic_calls: list[str]) -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32))"))
        await conn.execute(text("INSERT INTO alembic_version VALUES ('999_from_a_newer_image')"))

    await migrate.upgrade_to_head(engine)
    assert alembic_calls == []


@pytest.mark.asyncio
async def test_list_indexes_are_created_idempotently(alembic_calls: list[str]) -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.execute(text("DROP INDEX ix_documents_owner_listing"))
        await conn.execute(text("DROP INDEX ix_document_versions_document_version"))

    await migrate.upgrade_to_head(engine)
    await migrate.upgrade_to_head(engine)

    def _index_names(sync_conn) -> set[str]:  # noqa: ANN001
        insp = inspect(sync_conn)
        return {i["name"] for t in ("documents", "document_versions") for i in insp.get_indexes(t)}

    async with engine.connect() as conn:
        names = await conn.run_sync(_index_names)
    assert {"ix_documents_owner_listing", "ix_document_versions_document_version"} <= names


def test_schema_head_is_a_revision_the_previous_image_knows() -> None:
    script = migrate.ScriptDirectory.from_config(migrate._alembic_config())
    assert script.get_current_head() == "003"
