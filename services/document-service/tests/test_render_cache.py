"""Regression tests for bounded LRU RenderCache eviction."""

from types import SimpleNamespace
from uuid import uuid4

from app.services.render_cache import DEFAULT_MAX_ENTRIES, RenderCache
from app.telemetry import RENDER_CACHE_ENTRIES, SERVICE


def _doc(doc_id: str, version: int, content: str = "body") -> SimpleNamespace:
    return SimpleNamespace(id=doc_id, version=version, title="Doc", content=content)


def test_render_cache_evicts_lru_past_max_entries() -> None:
    cache = RenderCache(max_entries=3)
    doc_id = str(uuid4())
    d1 = _doc(doc_id, 1)
    d2 = _doc(doc_id, 2)
    d3 = _doc(doc_id, 3)
    d4 = _doc(doc_id, 4)

    cache.put(d1, "markdown", "v1", "text/markdown")
    cache.put(d2, "markdown", "v2", "text/markdown")
    cache.put(d3, "markdown", "v3", "text/markdown")
    # Touch d1 so d2 becomes the least-recently-used entry.
    assert cache.get(d1, "markdown") == ("v1", "text/markdown")

    cache.put(d4, "markdown", "v4", "text/markdown")

    assert len(cache) == 3
    assert cache.get(d2, "markdown") is None
    assert cache.get(d1, "markdown") == ("v1", "text/markdown")
    assert cache.get(d3, "markdown") == ("v3", "text/markdown")
    assert cache.get(d4, "markdown") == ("v4", "text/markdown")
    assert RENDER_CACHE_ENTRIES.labels(SERVICE)._value.get() == 3


def test_render_cache_stays_bounded_under_many_versions() -> None:
    cache = RenderCache()
    doc_id = str(uuid4())
    for version in range(1, DEFAULT_MAX_ENTRIES * 5 + 1):
        cache.put(_doc(doc_id, version), "html", f"<p>{version}</p>", "text/html")

    assert len(cache) == DEFAULT_MAX_ENTRIES
    assert cache.get(_doc(doc_id, 1), "html") is None
    assert cache.get(_doc(doc_id, DEFAULT_MAX_ENTRIES * 5), "html") == (
        f"<p>{DEFAULT_MAX_ENTRIES * 5}</p>",
        "text/html",
    )


def test_render_cache_enforces_byte_budget() -> None:
    cache = RenderCache(max_entries=100, max_bytes=200)
    doc_id = str(uuid4())
    for version in range(1, 10):
        cache.put(_doc(doc_id, version), "markdown", "x" * 60, "text/markdown")

    assert len(cache) <= 2
    # Single entry larger than max_bytes is skipped rather than evicting everything.
    before_len = len(cache)
    cache.put(_doc(doc_id, 99), "markdown", "x" * 300, "text/markdown")
    assert len(cache) == before_len
    assert cache.get(_doc(doc_id, 99), "markdown") is None
