"""Regression tests for bounded LRU eviction in RenderCache."""

import uuid
from types import SimpleNamespace

from app.services.render_cache import DEFAULT_MAX_ENTRIES, RenderCache
from app.telemetry import RENDER_CACHE_ENTRIES, SERVICE


def _doc(doc_id: uuid.UUID, version: int, content: str = "body") -> SimpleNamespace:
    return SimpleNamespace(id=doc_id, version=version, title=f"Doc v{version}", content=content)


def test_render_cache_caps_entries_with_lru_eviction():
    cache = RenderCache(max_entries=4, max_bytes=1024 * 1024)
    doc_id = uuid.uuid4()

    for version in range(1, 5):
        cache.put(_doc(doc_id, version), "html", f"<p>v{version}</p>", "text/html")

    # Touch version 1 so version 2 becomes the least recently used entry.
    assert cache.get(_doc(doc_id, 1), "html") == ("<p>v1</p>", "text/html")

    cache.put(_doc(doc_id, 5), "html", "<p>v5</p>", "text/html")

    assert len(cache) == 4
    assert cache.get(_doc(doc_id, 2), "html") is None
    assert cache.get(_doc(doc_id, 1), "html") == ("<p>v1</p>", "text/html")
    assert cache.get(_doc(doc_id, 5), "html") == ("<p>v5</p>", "text/html")
    assert RENDER_CACHE_ENTRIES.labels(SERVICE)._value.get() == 4


def test_render_cache_enforces_byte_budget():
    cache = RenderCache(max_entries=100, max_bytes=120)
    doc_id = uuid.uuid4()

    for version in range(1, 10):
        cache.put(_doc(doc_id, version), "markdown", "x" * 40, "text/markdown")

    assert len(cache) <= 2
    assert cache.get(_doc(doc_id, 9), "markdown") is not None
    assert cache.get(_doc(doc_id, 1), "markdown") is None


def test_default_render_cache_stays_bounded_under_version_churn():
    cache = RenderCache()
    doc_id = uuid.uuid4()

    for version in range(1, 2501):
        cache.put(_doc(doc_id, version), "html", f"<p>version {version}</p>", "text/html")

    assert len(cache) <= DEFAULT_MAX_ENTRIES
    assert RENDER_CACHE_ENTRIES.labels(SERVICE)._value.get() == len(cache)
    cache.clear()
    assert len(cache) == 0
    assert RENDER_CACHE_ENTRIES.labels(SERVICE)._value.get() == 0
