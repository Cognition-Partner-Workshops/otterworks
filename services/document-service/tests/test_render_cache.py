"""Regression tests ensuring RenderCache stays bounded under version churn."""

import uuid
from types import SimpleNamespace

from app.services.render_cache import DEFAULT_MAX_ENTRIES, RenderCache
from app.telemetry import RENDER_CACHE_ENTRIES, SERVICE


def _doc(doc_id: uuid.UUID, version: int) -> SimpleNamespace:
    return SimpleNamespace(id=doc_id, version=version, title=f"Doc v{version}", content="x" * 64)


def test_render_cache_evicts_lru_past_max_entries() -> None:
    cache = RenderCache(max_entries=5, max_bytes=1024 * 1024)
    doc_id = uuid.uuid4()

    for version in range(1, 6):
        cache.put(_doc(doc_id, version), "markdown", f"body-{version}", "text/markdown")

    # Touch version 1 so version 2 becomes the least-recently-used entry.
    assert cache.get(_doc(doc_id, 1), "markdown") == ("body-1", "text/markdown")

    for version in range(6, 15):
        cache.put(_doc(doc_id, version), "markdown", f"body-{version}", "text/markdown")

    assert len(cache) == 5
    assert cache.get(_doc(doc_id, 2), "markdown") is None
    assert cache.get(_doc(doc_id, 14), "markdown") == ("body-14", "text/markdown")
    assert RENDER_CACHE_ENTRIES.labels(SERVICE)._value.get() == 5


def test_render_cache_enforces_byte_budget() -> None:
    cache = RenderCache(max_entries=100, max_bytes=256)
    doc_id = uuid.uuid4()

    for version in range(1, 20):
        cache.put(_doc(doc_id, version), "html", "a" * 80, "text/html")

    assert cache.total_bytes <= 256
    assert len(cache) <= 3


def test_render_cache_default_bounds_under_heavy_churn() -> None:
    cache = RenderCache()
    doc_id = uuid.uuid4()

    for version in range(1, 1500):
        cache.put(_doc(doc_id, version), "markdown", f"rendered-{version}", "text/markdown")

    assert len(cache) == DEFAULT_MAX_ENTRIES
    assert len(cache) <= 1000
