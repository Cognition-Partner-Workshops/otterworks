"""Regression tests for bounded LRU render cache eviction."""

import uuid
from types import SimpleNamespace

from app.services.render_cache import DEFAULT_MAX_ENTRIES, RenderCache
from app.telemetry import RENDER_CACHE_ENTRIES, SERVICE


def _doc(doc_id: uuid.UUID | None = None, version: int = 1) -> SimpleNamespace:
    return SimpleNamespace(
        id=doc_id or uuid.uuid4(),
        version=version,
        title=f"Doc v{version}",
        content="x" * 128,
    )


def test_render_cache_evicts_past_max_entries():
    cache = RenderCache(max_entries=16, max_bytes=1024 * 1024)
    doc_id = uuid.uuid4()

    for version in range(1, 51):
        cache.put(_doc(doc_id, version=version), "markdown", f"body-{version}", "text/markdown")

    assert len(cache) == 16
    assert RENDER_CACHE_ENTRIES.labels(SERVICE)._value.get() == 16
    assert cache.get(_doc(doc_id, version=1), "markdown") is None
    assert cache.get(_doc(doc_id, version=50), "markdown") == ("body-50", "text/markdown")


def test_render_cache_lru_keeps_recently_read_entries():
    cache = RenderCache(max_entries=3, max_bytes=1024 * 1024)
    doc_id = uuid.uuid4()

    for version in (1, 2, 3):
        cache.put(_doc(doc_id, version=version), "html", f"<p>{version}</p>", "text/html")

    assert cache.get(_doc(doc_id, version=1), "html") == ("<p>1</p>", "text/html")
    cache.put(_doc(doc_id, version=4), "html", "<p>4</p>", "text/html")

    assert len(cache) == 3
    assert cache.get(_doc(doc_id, version=1), "html") == ("<p>1</p>", "text/html")
    assert cache.get(_doc(doc_id, version=2), "html") is None
    assert cache.get(_doc(doc_id, version=4), "html") == ("<p>4</p>", "text/html")


def test_render_cache_respects_byte_budget():
    cache = RenderCache(max_entries=100, max_bytes=200)
    doc_id = uuid.uuid4()

    for version in range(1, 10):
        cache.put(_doc(doc_id, version=version), "markdown", "a" * 60, "text/markdown")

    assert len(cache) <= 2

    cache.put(_doc(doc_id, version=99), "markdown", "b" * 300, "text/markdown")
    assert cache.get(_doc(doc_id, version=99), "markdown") is None


def test_default_render_cache_is_bounded():
    cache = RenderCache()
    doc_id = uuid.uuid4()

    for version in range(1, DEFAULT_MAX_ENTRIES + 100):
        cache.put(_doc(doc_id, version=version), "markdown", f"v{version}", "text/markdown")

    assert len(cache) == DEFAULT_MAX_ENTRIES
    assert len(cache) <= 1000
