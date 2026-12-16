"""Regression tests for bounded LRU eviction in RenderCache."""

from types import SimpleNamespace
from uuid import uuid4

from app.services.render_cache import DEFAULT_MAX_ENTRIES, RenderCache
from app.telemetry import RENDER_CACHE_ENTRIES, SERVICE


def _doc(doc_id: str, version: int) -> SimpleNamespace:
    return SimpleNamespace(
        id=doc_id,
        version=version,
        title=f"Doc v{version}",
        content="x" * 1024,
    )


def test_render_cache_evicts_lru_past_max_entries() -> None:
    cache = RenderCache(max_entries=10, max_bytes=10 * 1024 * 1024)
    doc_id = str(uuid4())

    for v in range(1, 11):
        cache.put(_doc(doc_id, v), "html", f"<p>v{v}</p>", "text/html")

    # Touch version 1 so version 2 becomes the least recently used.
    assert cache.get(_doc(doc_id, 1), "html") == ("<p>v1</p>", "text/html")

    for v in range(11, 25):
        cache.put(_doc(doc_id, v), "html", f"<p>v{v}</p>", "text/html")

    assert len(cache) == 10
    assert RENDER_CACHE_ENTRIES.labels(SERVICE)._value.get() == 10
    assert cache.get(_doc(doc_id, 2), "html") is None
    assert cache.get(_doc(doc_id, 24), "html") == ("<p>v24</p>", "text/html")


def test_render_cache_respects_max_bytes() -> None:
    cache = RenderCache(max_entries=100, max_bytes=200)
    doc_id = str(uuid4())

    for v in range(1, 20):
        cache.put(_doc(doc_id, v), "html", "a" * 60, "text/html")

    assert len(cache) <= 3
    assert cache._total_bytes <= 200


def test_default_render_cache_stays_bounded_under_version_churn() -> None:
    cache = RenderCache()
    doc_id = str(uuid4())

    for v in range(1, DEFAULT_MAX_ENTRIES + 500):
        cache.put(_doc(doc_id, v), "html", f"<p>render {v}</p>", "text/html")

    assert len(cache) <= DEFAULT_MAX_ENTRIES
    cache.clear()
    assert len(cache) == 0
    assert RENDER_CACHE_ENTRIES.labels(SERVICE)._value.get() == 0
