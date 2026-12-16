"""Regression tests for bounded LRU eviction in RenderCache."""

import uuid
from types import SimpleNamespace

from app.services.render_cache import DEFAULT_MAX_ENTRIES, RenderCache


def _doc(doc_id: uuid.UUID, version: int) -> SimpleNamespace:
    return SimpleNamespace(
        id=doc_id,
        version=version,
        title=f"Doc v{version}",
        content=f"content for version {version}",
    )


def test_render_cache_evicts_lru_past_bound() -> None:
    cache = RenderCache(max_entries=3)
    doc_id = uuid.uuid4()

    for version in range(1, 10):
        cache.put(_doc(doc_id, version), "html", f"<p>{version}</p>", "text/html")

    assert len(cache) == 3
    assert cache.get(_doc(doc_id, 1), "html") is None
    assert cache.get(_doc(doc_id, 7), "html") == ("<p>7</p>", "text/html")
    # Accessing version 7 refreshed it; inserting version 10 should evict version 8, not 7.
    cache.put(_doc(doc_id, 10), "html", "<p>10</p>", "text/html")
    assert len(cache) == 3
    assert cache.get(_doc(doc_id, 7), "html") == ("<p>7</p>", "text/html")
    assert cache.get(_doc(doc_id, 8), "html") is None


def test_render_cache_default_bound_caps_unbounded_growth() -> None:
    cache = RenderCache()
    doc_id = uuid.uuid4()

    for version in range(DEFAULT_MAX_ENTRIES + 250):
        cache.put(_doc(doc_id, version), "html", f"<p>{version}</p>", "text/html")

    assert len(cache) == DEFAULT_MAX_ENTRIES
    assert len(cache) <= 1000
