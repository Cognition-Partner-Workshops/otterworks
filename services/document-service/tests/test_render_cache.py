"""Regression tests for bounded LRU eviction in RenderCache."""

from types import SimpleNamespace
from uuid import uuid4

from app.services.render_cache import DEFAULT_MAX_ENTRIES, RenderCache
from app.telemetry import RENDER_CACHE_ENTRIES, SERVICE


def _doc(doc_id, version: int, content: str = "hello") -> SimpleNamespace:
    return SimpleNamespace(id=doc_id, version=version, title=f"Doc v{version}", content=content)


def test_render_cache_caps_entries_and_evicts_lru() -> None:
    cache = RenderCache(max_entries=3, max_bytes=1024 * 1024)
    doc_id = uuid4()

    d1, d2, d3, d4 = (_doc(doc_id, v) for v in (1, 2, 3, 4))
    cache.put(d1, "markdown", "v1", "text/markdown")
    cache.put(d2, "markdown", "v2", "text/markdown")
    cache.put(d3, "markdown", "v3", "text/markdown")

    # Touch d1 so d2 becomes least recently used.
    assert cache.get(d1, "markdown") == ("v1", "text/markdown")

    cache.put(d4, "markdown", "v4", "text/markdown")

    assert len(cache) == 3
    assert cache.get(d2, "markdown") is None
    assert cache.get(d1, "markdown") == ("v1", "text/markdown")
    assert cache.get(d3, "markdown") == ("v3", "text/markdown")
    assert cache.get(d4, "markdown") == ("v4", "text/markdown")


def test_render_cache_stays_bounded_under_many_versions() -> None:
    cache = RenderCache()
    doc_id = uuid4()
    payload = "x" * 2048

    for version in range(1, DEFAULT_MAX_ENTRIES * 4 + 1):
        cache.put(_doc(doc_id, version, payload), "html", payload, "text/html")

    assert len(cache) <= DEFAULT_MAX_ENTRIES
    assert RENDER_CACHE_ENTRIES.labels(SERVICE)._value.get() == len(cache)


def test_render_cache_enforces_byte_budget() -> None:
    cache = RenderCache(max_entries=100, max_bytes=100)
    doc_id = uuid4()

    for version in range(1, 20):
        cache.put(_doc(doc_id, version), "markdown", "a" * 30, "text/plain")

    assert len(cache) <= 2

    # Oversized single entry is not stored and does not grow the cache.
    before = len(cache)
    cache.put(_doc(doc_id, 99), "markdown", "b" * 500, "text/plain")
    assert len(cache) == before
    assert cache.get(_doc(doc_id, 99), "markdown") is None
