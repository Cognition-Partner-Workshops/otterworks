"""Regression tests for bounded LRU eviction in RenderCache (cache-leak)."""

from types import SimpleNamespace

import pytest

from app.services.render_cache import DEFAULT_MAX_ENTRIES, RenderCache
from app.telemetry import RENDER_CACHE_ENTRIES, SERVICE


def _doc(doc_id: str, version: int) -> SimpleNamespace:
    return SimpleNamespace(
        id=doc_id,
        version=version,
        title=f"Doc {doc_id} v{version}",
        content="x" * 1024,
    )


def test_render_cache_caps_entries_at_max_bound():
    cache = RenderCache(max_entries=128)
    for version in range(1, 501):
        cache.put(_doc("doc-1", version), "html", f"<p>v{version}</p>", "text/html")

    assert len(cache) == 128
    assert RENDER_CACHE_ENTRIES.labels(SERVICE)._value.get() == 128
    assert cache.get(_doc("doc-1", 1), "html") is None
    assert cache.get(_doc("doc-1", 500), "html") == ("<p>v500</p>", "text/html")


def test_render_cache_default_bound_caps_unbounded_growth():
    cache = RenderCache()
    for version in range(1, DEFAULT_MAX_ENTRIES + 400):
        cache.put(_doc("doc-default", version), "html", f"<p>v{version}</p>", "text/html")

    assert len(cache) == DEFAULT_MAX_ENTRIES
    assert DEFAULT_MAX_ENTRIES <= 1000


def test_render_cache_evicts_least_recently_used_entry():
    cache = RenderCache(max_entries=2)
    d1, d2, d3 = _doc("doc-1", 1), _doc("doc-1", 2), _doc("doc-1", 3)

    cache.put(d1, "html", "v1", "text/html")
    cache.put(d2, "html", "v2", "text/html")
    # Access d1 so d2 becomes least-recently-used.
    assert cache.get(d1, "html") == ("v1", "text/html")

    cache.put(d3, "html", "v3", "text/html")
    assert len(cache) == 2
    assert cache.get(d1, "html") == ("v1", "text/html")
    assert cache.get(d2, "html") is None
    assert cache.get(d3, "html") == ("v3", "text/html")


def test_render_cache_clear_resets_size_and_gauge():
    cache = RenderCache(max_entries=4)
    cache.put(_doc("doc-1", 1), "html", "v1", "text/html")
    assert len(cache) == 1

    cache.clear()
    assert len(cache) == 0
    assert RENDER_CACHE_ENTRIES.labels(SERVICE)._value.get() == 0


def test_render_cache_rejects_non_positive_max_entries():
    with pytest.raises(ValueError, match="max_entries must be positive"):
        RenderCache(max_entries=0)
