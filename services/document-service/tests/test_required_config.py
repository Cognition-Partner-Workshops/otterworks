"""Startup rejects missing or blank database and Redis settings."""

from unittest.mock import AsyncMock, Mock

import pytest

from app import main
from app.config import Settings

DATABASE_URL = "postgresql+asyncpg://db.test/documents"
REDIS_HOST = "redis.test"


@pytest.mark.parametrize(
    ("key", "configured_value"),
    [("DOC_SVC_DATABASE_URL", DATABASE_URL), ("REDIS_HOST", REDIS_HOST)],
)
@pytest.mark.parametrize("value", [None, "", " \t ", "configured"])
async def test_startup_required_config(
    monkeypatch: pytest.MonkeyPatch, key: str, configured_value: str, value: str | None
) -> None:
    monkeypatch.setenv("DOC_SVC_DATABASE_URL", DATABASE_URL)
    monkeypatch.setenv("REDIS_HOST", REDIS_HOST)
    if value is None:
        monkeypatch.delenv(key)
    else:
        monkeypatch.setenv(key, f" {configured_value} " if value == "configured" else value)
    monkeypatch.setattr(main, "settings", Settings(_env_file=None))

    engine = Mock(dispose=AsyncMock())
    get_engine = Mock(return_value=engine)
    migrate = AsyncMock()
    monkeypatch.setattr(main, "get_engine", get_engine)
    monkeypatch.setattr(main, "upgrade_to_head", migrate)

    if value == "configured":
        monkeypatch.setattr(main.stats_rollup, "start", Mock(return_value=None))
        monkeypatch.setattr(main, "get_session_factory", Mock())
        async with main.lifespan(main.app):
            get_engine.assert_called_once_with(DATABASE_URL)
            migrate.assert_awaited_once_with(engine)
    else:
        with pytest.raises(RuntimeError, match=f"^{key} must be set$"):
            async with main.lifespan(main.app):
                pytest.fail("Startup succeeded without required config")
        get_engine.assert_not_called()
        migrate.assert_not_awaited()
