"""Tests for required Search Service configuration."""

import pytest

from app.config import AppConfig
from app.main import create_app


@pytest.mark.parametrize("value", [None, "", " \t"])
def test_create_app_requires_meilisearch_url(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("MEILISEARCH_URL", raising=False)
    else:
        monkeypatch.setenv("MEILISEARCH_URL", value)

    with pytest.raises(ValueError, match="^MEILISEARCH_URL must be set$"):
        create_app()


def test_app_config_uses_configured_meilisearch_url(monkeypatch):
    monkeypatch.setenv("MEILISEARCH_URL", " http://meilisearch:7700 ")

    assert AppConfig().meilisearch.url == "http://meilisearch:7700"
