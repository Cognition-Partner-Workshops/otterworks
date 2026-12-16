from types import SimpleNamespace
from uuid import uuid4

from app.services.render_cache import RenderCache
from app.telemetry import RENDER_CACHE_ENTRIES, SERVICE


def _doc(doc_id: str, version: int, content: str = "body") -> SimpleNamespace:
    return SimpleNamespace(id=doc_id, version=version, title=f"Doc v{version}", content=content)


def test_render_cache_evicts_lru_past_max_entries() -> None:
    cache = RenderCache(max_entries=3, max_bytes=1024 * 1024)
    doc_id = str(uuid4())

    for v in range(1, 4):
        cache.put(_doc(doc_id, v), "html", f"<p>v{v}</p>", "text/html")

    # Touch v1 so v2 becomes the least-recently-used entry.
    assert cache.get(_doc(doc_id, 1), "html") == ("<p>v1</p>", "text/html")

    cache.put(_doc(doc_id, 4), "html", "<p>v4</p>", "text/html")

    assert len(cache) == 3
    assert cache.get(_doc(doc_id, 2), "html") is None
    assert cache.get(_doc(doc_id, 1), "html") == ("<p>v1</p>", "text/html")
    assert cache.get(_doc(doc_id, 3), "html") == ("<p>v3</p>", "text/html")
    assert cache.get(_doc(doc_id, 4), "html") == ("<p>v4</p>", "text/html")
    assert RENDER_CACHE_ENTRIES.labels(SERVICE)._value.get() == 3


def test_render_cache_caps_entries_under_sustained_edits() -> None:
    cache = RenderCache(max_entries=50, max_bytes=1024 * 1024)
    doc_id = str(uuid4())

    for v in range(1, 2501):
        cache.put(_doc(doc_id, v), "html", f"<p>version {v}</p>", "text/html")

    assert len(cache) == 50
    assert cache.get(_doc(doc_id, 1), "html") is None
    assert cache.get(_doc(doc_id, 2500), "html") == ("<p>version 2500</p>", "text/html")
    assert RENDER_CACHE_ENTRIES.labels(SERVICE)._value.get() == 50


def test_render_cache_enforces_max_bytes() -> None:
    cache = RenderCache(max_entries=100, max_bytes=100)
    doc_id = str(uuid4())

    for v in range(1, 6):
        cache.put(_doc(doc_id, v), "txt", "x" * 30, "text/plain")

    assert len(cache) <= 2
    assert cache._total_bytes <= 100
    assert cache.get(_doc(doc_id, 1), "txt") is None
    assert cache.get(_doc(doc_id, 5), "txt") == ("x" * 30, "text/plain")

    # Single entry larger than max_bytes is skipped without evicting existing entries.
    before_len = len(cache)
    cache.put(_doc(doc_id, 99), "txt", "y" * 200, "text/plain")
    assert len(cache) == before_len
    assert cache.get(_doc(doc_id, 99), "txt") is None
