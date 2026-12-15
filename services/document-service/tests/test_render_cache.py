"""Regression tests for bounded LRU eviction in RenderCache."""

from types import SimpleNamespace
from uuid import uuid4

from app.services.render_cache import DEFAULT_MAX_ENTRIES, RenderCache
from app.telemetry import RENDER_CACHE_ENTRIES, SERVICE


def _doc(doc_id=None, version: int = 1, title: str = "Doc", content: str = "hello"):
    return SimpleNamespace(
        id=doc_id or uuid4(),
        version=version,
        title=title,
        content=content,
    )


def test_render_cache_caps_entries_and_evicts_lru() -> None:
    cache = RenderCache(max_entries=10, max_bytes=10 * 1024 * 1024)
    doc_id = uuid4()

    docs = [_doc(doc_id=doc_id, version=v, content=f"body-{v}") for v in range(1, 25)]
    for d in docs[:10]:
        cache.put(d, "html", f"<p>{d.content}</p>", "text/html")

    # Touch version 1 so version 2 becomes the least-recently-used entry.
    assert cache.get(docs[0], "html") == ("<p>body-1</p>", "text/html")

    for d in docs[10:]:
        cache.put(d, "html", f"<p>{d.content}</p>", "text/html")

    assert len(cache) == 10
    assert RENDER_CACHE_ENTRIES.labels(SERVICE)._value.get() == 10
    # Old versions were evicted; newest 10 versions remain.
    assert cache.get(docs[1], "html") is None
    assert cache.get(docs[-1], "html") == ("<p>body-24</p>", "text/html")


def test_render_cache_caps_total_bytes() -> None:
    cache = RenderCache(max_entries=100, max_bytes=4096)
    doc_id = uuid4()

    for v in range(1, 20):
        payload = "x" * 600
        d = _doc(doc_id=doc_id, version=v, content=payload)
        cache.put(d, "html", payload, "text/html")

    assert cache._total_bytes <= 4096
    assert len(cache) < 20


def test_render_cache_default_bound_under_gate_ceiling() -> None:
    cache = RenderCache()
    doc_id = uuid4()
    for v in range(1, DEFAULT_MAX_ENTRIES + 500):
        d = _doc(doc_id=doc_id, version=v, content=f"v-{v}")
        cache.put(d, "html", f"<p>v-{v}</p>", "text/html")

    assert len(cache) == DEFAULT_MAX_ENTRIES
    assert len(cache) <= 1000
