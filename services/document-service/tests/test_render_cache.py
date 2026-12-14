"""Regression tests pinning bounded LRU eviction for RenderCache."""

import uuid
from types import SimpleNamespace

from app.services.render_cache import DEFAULT_MAX_ENTRIES, RenderCache
from app.telemetry import RENDER_CACHE_ENTRIES, SERVICE


def _doc(doc_id: uuid.UUID, version: int) -> SimpleNamespace:
    return SimpleNamespace(
        id=doc_id,
        version=version,
        title=f"Doc v{version}",
        content=f"Body for version {version}",
    )


def test_render_cache_bounds_entry_count_under_version_churn():
    cache = RenderCache()
    doc_id = uuid.uuid4()

    for version in range(1, 2501):
        doc = _doc(doc_id, version)
        cache.put(doc, "markdown", f"# Doc v{version}\n" + ("x" * 200), "text/markdown")

    assert len(cache) == DEFAULT_MAX_ENTRIES
    assert len(cache) <= 1000
    assert RENDER_CACHE_ENTRIES.labels(SERVICE)._value.get() == DEFAULT_MAX_ENTRIES
    assert cache.get(_doc(doc_id, 1), "markdown") is None
    assert cache.get(_doc(doc_id, 2500), "markdown") is not None


def test_render_cache_evicts_least_recently_used_entry():
    cache = RenderCache(max_entries=2, max_bytes=1024 * 1024)
    doc_id = uuid.uuid4()
    d1, d2, d3 = _doc(doc_id, 1), _doc(doc_id, 2), _doc(doc_id, 3)

    cache.put(d1, "html", "<p>1</p>", "text/html")
    cache.put(d2, "html", "<p>2</p>", "text/html")
    assert cache.get(d1, "html") == ("<p>1</p>", "text/html")

    cache.put(d3, "html", "<p>3</p>", "text/html")
    assert len(cache) == 2
    assert cache.get(d1, "html") == ("<p>1</p>", "text/html")
    assert cache.get(d2, "html") is None
    assert cache.get(d3, "html") == ("<p>3</p>", "text/html")


def test_render_cache_enforces_byte_budget_and_clear():
    cache = RenderCache(max_entries=100, max_bytes=100)
    doc_id = uuid.uuid4()

    for version in range(1, 10):
        cache.put(_doc(doc_id, version), "markdown", "a" * 30, "text/plain")

    assert len(cache) <= 2
    assert cache._total_bytes <= 100

    cache.put(_doc(doc_id, 99), "markdown", "b" * 200, "text/plain")
    assert cache.get(_doc(doc_id, 99), "markdown") is None

    cache.clear()
    assert len(cache) == 0
    assert cache._total_bytes == 0
    assert RENDER_CACHE_ENTRIES.labels(SERVICE)._value.get() == 0
