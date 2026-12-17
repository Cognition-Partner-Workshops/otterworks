"""The database URL carries a credential, so it must never have a default in source."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.config import Settings

SERVICE_DIR = Path(__file__).resolve().parents[1]


def test_database_url_has_no_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DOC_SVC_DATABASE_URL", raising=False)

    with pytest.raises(ValidationError) as exc_info:
        Settings(_env_file=None)

    assert [err["loc"] for err in exc_info.value.errors()] == [("database_url",)]


def test_database_url_comes_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DOC_SVC_DATABASE_URL", "postgresql+asyncpg://db.internal/docs")

    assert Settings(_env_file=None).database_url == "postgresql+asyncpg://db.internal/docs"


def test_alembic_ini_carries_no_database_url() -> None:
    lines = (SERVICE_DIR / "alembic.ini").read_text().splitlines()

    assert not [line for line in lines if line.strip().startswith("sqlalchemy.url")]
