"""Regression tests for bounded RenderCache eviction."""

import uuid
from types import SimpleNamespace

from app.services.render_cache import DEFAULT_MAX_ENTRIES, RenderCache


def _doc(doc_id: uuid.UUID, version: int, content: str = "body") -> SimpleNamespace:
    return SimpleNamespace(id=doc_id, version=version, title=f"Doc v{version}", content=content)


def test_render_cache_caps_entries_on_repeated_versions():
    cache = RenderCache()
    doc_id = uuid.uuid4()
    total_inserts = DEFAULT_MAX_ENTRIES * 3

    for version in range(1, total_inserts + 1):
        doc = _doc(doc_id, version)
        cache.put(doc, "markdown", f"rendered v{version}", "text/markdown")

    assert len(cache) == DEFAULT_MAX_ENTRIES
    assert cache.get(_doc(doc_id, 1), "markdown") is None
    assert cache.get(_doc(doc_id, total_inserts), "markdown") == (
        f"rendered v{total_inserts}",
        "text/markdown",
    )


def test_render_cache_evicts_least_recently_used():
    cache = RenderCache(max_entries=2, max_bytes=1024)
    doc_id = uuid.uuid4()
    d1, d2, d3 = _doc(doc_id, 1), _doc(doc_id, 2), _doc(doc_id, 3)

    cache.put(d1, "html", "v1", "text/html")
    cache.put(d2, "html", "v2", "text/html")
    assert cache.get(d1, "html") == ("v1", "text/html")

    cache.put(d3, "html", "v3", "text/html")
    assert len(cache) == 2
    assert cache.get(d2, "html") is None
    assert cache.get(d1, "html") == ("v1", "text/html")
    assert cache.get(d3, "html") == ("v3", "text/html")


def test_render_cache_enforces_byte_budget():
    cache = RenderCache(max_entries=100, max_bytes=64)
    doc_id = uuid.uuid4()

    for version in range(1, 20):
        cache.put(_doc(doc_id, version), "markdown", "x" * 20, "text/plain")
        assert cache.total_bytes <= 64

    cache.put(_doc(doc_id, 999), "markdown", "y" * 200, "text/plain")
    assert cache.get(_doc(doc_id, 999), "markdown") is None
    assert cache.total_bytes <= 64
