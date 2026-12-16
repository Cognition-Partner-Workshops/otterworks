"""Regression tests pinning RenderCache memory and entry bounds."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

from app.services.render_cache import RenderCache
from app.telemetry import RENDER_CACHE_ENTRIES, SERVICE


def _doc(doc_id: uuid.UUID, version: int, content: str = "x" * 1024) -> SimpleNamespace:
    return SimpleNamespace(id=doc_id, version=version, title=f"Doc v{version}", content=content)


def test_render_cache_evicts_lru_past_max_entries() -> None:
    cache = RenderCache(max_entries=10, max_bytes=10 * 1024 * 1024)
    doc_id = uuid.uuid4()

    for version in range(1, 51):
        d = _doc(doc_id, version)
        cache.put(d, "markdown", f"# body {version}", "text/markdown")

    assert len(cache) == 10
    assert cache.get(_doc(doc_id, 1), "markdown") is None
    assert cache.get(_doc(doc_id, 50), "markdown") == ("# body 50", "text/markdown")
    assert RENDER_CACHE_ENTRIES.labels(SERVICE)._value.get() == 10


def test_render_cache_promotes_recently_read_entry() -> None:
    cache = RenderCache(max_entries=3, max_bytes=10 * 1024 * 1024)
    doc_id = uuid.uuid4()

    d1, d2, d3, d4 = (_doc(doc_id, v) for v in (1, 2, 3, 4))
    cache.put(d1, "html", "<p>1</p>", "text/html")
    cache.put(d2, "html", "<p>2</p>", "text/html")
    cache.put(d3, "html", "<p>3</p>", "text/html")

    # Touch d1 so d2 becomes the least recently used entry.
    assert cache.get(d1, "html") == ("<p>1</p>", "text/html")

    cache.put(d4, "html", "<p>4</p>", "text/html")
    assert len(cache) == 3
    assert cache.get(d2, "html") is None
    assert cache.get(d1, "html") == ("<p>1</p>", "text/html")


def test_render_cache_enforces_byte_budget() -> None:
    cache = RenderCache(max_entries=100, max_bytes=512)
    doc_id = uuid.uuid4()

    for version in range(1, 20):
        cache.put(_doc(doc_id, version), "markdown", "a" * 200, "text/markdown")

    assert cache.total_bytes <= 512
    assert len(cache) <= 2

    cache.clear()
    assert len(cache) == 0
    assert cache.total_bytes == 0
    assert RENDER_CACHE_ENTRIES.labels(SERVICE)._value.get() == 0
