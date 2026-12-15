"""Regression tests for bounded RenderCache eviction (cache-leak scenario)."""

import uuid
from types import SimpleNamespace

from app.services.render_cache import DEFAULT_MAX_ENTRIES, RenderCache


def _doc(doc_id: uuid.UUID, version: int, content: str = "body") -> SimpleNamespace:
    return SimpleNamespace(id=doc_id, version=version, title=f"Doc v{version}", content=content)


def test_render_cache_evicts_lru_past_max_entries() -> None:
    cache = RenderCache(max_entries=3, max_bytes=1024 * 1024)
    doc_id = uuid.uuid4()

    for v in range(1, 4):
        cache.put(_doc(doc_id, v), "html", f"<p>v{v}</p>", "text/html")
    assert len(cache) == 3

    # Touch v1 so v2 becomes least recently used.
    assert cache.get(_doc(doc_id, 1), "html") == ("<p>v1</p>", "text/html")

    cache.put(_doc(doc_id, 4), "html", "<p>v4</p>", "text/html")
    assert len(cache) == 3
    assert cache.get(_doc(doc_id, 2), "html") is None
    assert cache.get(_doc(doc_id, 1), "html") == ("<p>v1</p>", "text/html")
    assert cache.get(_doc(doc_id, 4), "html") == ("<p>v4</p>", "text/html")


def test_render_cache_enforces_byte_budget() -> None:
    cache = RenderCache(max_entries=100, max_bytes=256)
    doc_id = uuid.uuid4()

    for v in range(1, 10):
        cache.put(_doc(doc_id, v), "html", "x" * 100, "text/html")

    assert len(cache) <= 2
    assert cache.get(_doc(doc_id, 1), "html") is None
    assert cache.get(_doc(doc_id, 9), "html") == ("x" * 100, "text/html")


def test_render_cache_default_stays_bounded_under_version_churn() -> None:
    cache = RenderCache()
    doc_id = uuid.uuid4()

    for v in range(1, 2501):
        cache.put(_doc(doc_id, v), "html", f"<p>version {v}</p>", "text/html")

    assert len(cache) == DEFAULT_MAX_ENTRIES
    assert len(cache) <= 1000
