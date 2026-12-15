"""Regression tests for bounded LRU eviction in RenderCache (DocumentServiceMemoryHigh)."""

import uuid
from types import SimpleNamespace

from app.services.render_cache import DEFAULT_MAX_ENTRIES, RenderCache


def _doc(doc_id: uuid.UUID, version: int, content: str = "body") -> SimpleNamespace:
    return SimpleNamespace(id=doc_id, version=version, title=f"Doc v{version}", content=content)


def test_render_cache_evicts_past_max_entries() -> None:
    cache = RenderCache(max_entries=16, max_bytes=1024 * 1024)
    doc_id = uuid.uuid4()

    for version in range(1, 201):
        doc = _doc(doc_id, version)
        cache.put(doc, "markdown", f"rendered-{version}", "text/markdown")

    assert len(cache) == 16
    assert cache.get(_doc(doc_id, 1), "markdown") is None
    assert cache.get(_doc(doc_id, 184), "markdown") is None
    assert cache.get(_doc(doc_id, 200), "markdown") == ("rendered-200", "text/markdown")


def test_render_cache_lru_refreshes_on_get() -> None:
    cache = RenderCache(max_entries=2, max_bytes=1024 * 1024)
    doc_id = uuid.uuid4()
    v1 = _doc(doc_id, 1)
    v2 = _doc(doc_id, 2)
    v3 = _doc(doc_id, 3)

    cache.put(v1, "markdown", "r1", "text/markdown")
    cache.put(v2, "markdown", "r2", "text/markdown")
    # Access v1 so v2 becomes the least recently used entry
    assert cache.get(v1, "markdown") == ("r1", "text/markdown")

    cache.put(v3, "markdown", "r3", "text/markdown")

    assert len(cache) == 2
    assert cache.get(v2, "markdown") is None
    assert cache.get(v1, "markdown") == ("r1", "text/markdown")
    assert cache.get(v3, "markdown") == ("r3", "text/markdown")


def test_render_cache_enforces_byte_budget() -> None:
    cache = RenderCache(max_entries=100, max_bytes=200)
    doc_id = uuid.uuid4()

    for version in range(1, 20):
        cache.put(_doc(doc_id, version), "markdown", "x" * 60, "text/markdown")

    assert cache.total_bytes <= 200
    assert len(cache) <= 3


def test_default_render_cache_stays_bounded_under_version_churn() -> None:
    cache = RenderCache()
    doc_id = uuid.uuid4()

    for version in range(1, 2501):
        cache.put(_doc(doc_id, version), "markdown", f"payload-{version}" * 50, "text/markdown")

    assert len(cache) <= DEFAULT_MAX_ENTRIES
    assert len(cache) <= 1000
