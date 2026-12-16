"""Regression tests for the bounded LRU render cache."""

import uuid
from types import SimpleNamespace

from app.services.render_cache import DEFAULT_MAX_ENTRIES, RenderCache
from app.telemetry import RENDER_CACHE_ENTRIES, SERVICE


def _doc(doc_id: uuid.UUID, version: int) -> SimpleNamespace:
    return SimpleNamespace(id=doc_id, version=version, title=f"Doc v{version}", content="x" * 1024)


def test_render_cache_evicts_lru_past_max_entries():
    cache = RenderCache(max_entries=3)
    doc_id = uuid.uuid4()

    for version in range(1, 4):
        cache.put(_doc(doc_id, version), "html", f"<p>v{version}</p>", "text/html")

    # Touch version 1 so version 2 becomes the least-recently-used entry.
    assert cache.get(_doc(doc_id, 1), "html") == ("<p>v1</p>", "text/html")

    cache.put(_doc(doc_id, 4), "html", "<p>v4</p>", "text/html")

    assert len(cache) == 3
    assert cache.get(_doc(doc_id, 2), "html") is None
    assert cache.get(_doc(doc_id, 1), "html") == ("<p>v1</p>", "text/html")
    assert cache.get(_doc(doc_id, 3), "html") == ("<p>v3</p>", "text/html")
    assert cache.get(_doc(doc_id, 4), "html") == ("<p>v4</p>", "text/html")


def test_render_cache_stays_bounded_under_version_churn():
    cache = RenderCache()
    doc_id = uuid.uuid4()

    for version in range(1, DEFAULT_MAX_ENTRIES * 4 + 1):
        cache.put(_doc(doc_id, version), "markdown", f"# v{version}", "text/markdown")

    assert len(cache) == DEFAULT_MAX_ENTRIES
    assert RENDER_CACHE_ENTRIES.labels(SERVICE)._value.get() == DEFAULT_MAX_ENTRIES
    assert cache.get(_doc(doc_id, 1), "markdown") is None
    assert cache.get(_doc(doc_id, DEFAULT_MAX_ENTRIES * 4), "markdown") == (
        f"# v{DEFAULT_MAX_ENTRIES * 4}",
        "text/markdown",
    )
