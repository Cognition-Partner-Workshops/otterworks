"""Regression tests for bounded RenderCache eviction."""

from types import SimpleNamespace
from uuid import uuid4

from app.services.render_cache import DEFAULT_MAX_ENTRIES, RenderCache


def _doc(doc_id, version: int):
    return SimpleNamespace(
        id=doc_id,
        version=version,
        title=f"Doc v{version}",
        content="x" * 1024,
    )


def test_render_cache_evicts_lru_past_bound():
    cache = RenderCache(max_entries=3)
    doc_id = uuid4()

    d1, d2, d3, d4 = (_doc(doc_id, v) for v in (1, 2, 3, 4))
    cache.put(d1, "html", "<p>1</p>", "text/html")
    cache.put(d2, "html", "<p>2</p>", "text/html")
    cache.put(d3, "html", "<p>3</p>", "text/html")

    # Touch v1 so v2 becomes the least-recently-used entry.
    assert cache.get(d1, "html") == ("<p>1</p>", "text/html")

    cache.put(d4, "html", "<p>4</p>", "text/html")

    assert len(cache) == 3
    assert cache.get(d2, "html") is None
    assert cache.get(d1, "html") == ("<p>1</p>", "text/html")
    assert cache.get(d3, "html") == ("<p>3</p>", "text/html")
    assert cache.get(d4, "html") == ("<p>4</p>", "text/html")


def test_render_cache_stays_capped_under_many_versions():
    cache = RenderCache()
    doc_id = uuid4()

    for version in range(1, DEFAULT_MAX_ENTRIES * 3 + 1):
        cache.put(_doc(doc_id, version), "markdown", f"# v{version}", "text/markdown")

    assert len(cache) == DEFAULT_MAX_ENTRIES
    assert cache.get(_doc(doc_id, 1), "markdown") is None
    assert cache.get(_doc(doc_id, DEFAULT_MAX_ENTRIES * 3), "markdown") is not None
