"""Regression tests for RenderCache bounded LRU eviction."""

from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.services.render_cache import DEFAULT_MAX_ENTRIES, RenderCache
from app.telemetry import RENDER_CACHE_ENTRIES, SERVICE


def _doc(doc_id: str, version: int) -> SimpleNamespace:
    return SimpleNamespace(
        id=doc_id,
        version=version,
        title=f"Doc {version}",
        content="body " * 50,
    )


def test_render_cache_evicts_lru_past_max_entries() -> None:
    cache = RenderCache(max_entries=3)
    doc_id = str(uuid4())

    cache.put(_doc(doc_id, 1), "html", "<h1>v1</h1>", "text/html")
    cache.put(_doc(doc_id, 2), "html", "<h1>v2</h1>", "text/html")
    cache.put(_doc(doc_id, 3), "html", "<h1>v3</h1>", "text/html")

    # Promote v1 so v2 becomes least-recently-used
    assert cache.get(_doc(doc_id, 1), "html") == ("<h1>v1</h1>", "text/html")

    cache.put(_doc(doc_id, 4), "html", "<h1>v4</h1>", "text/html")

    assert len(cache) == 3
    assert cache.get(_doc(doc_id, 2), "html") is None
    assert cache.get(_doc(doc_id, 1), "html") == ("<h1>v1</h1>", "text/html")
    assert cache.get(_doc(doc_id, 3), "html") == ("<h1>v3</h1>", "text/html")
    assert cache.get(_doc(doc_id, 4), "html") == ("<h1>v4</h1>", "text/html")
    assert RENDER_CACHE_ENTRIES.labels(SERVICE)._value.get() == 3


def test_render_cache_stays_bounded_under_version_churn() -> None:
    cache = RenderCache()
    doc_id = str(uuid4())

    for version in range(1, 2501):
        cache.put(_doc(doc_id, version), "markdown", f"# v{version}", "text/markdown")

    assert len(cache) == DEFAULT_MAX_ENTRIES
    assert len(cache) <= 1000
    assert RENDER_CACHE_ENTRIES.labels(SERVICE)._value.get() == DEFAULT_MAX_ENTRIES


def test_render_cache_rejects_non_positive_max_entries() -> None:
    with pytest.raises(ValueError, match="max_entries"):
        RenderCache(max_entries=0)
