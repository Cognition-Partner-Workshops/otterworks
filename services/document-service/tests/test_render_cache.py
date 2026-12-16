"""Regression tests for the bounded LRU RenderCache."""

import uuid
from types import SimpleNamespace

from app.services.render_cache import RenderCache


def _doc(version: int, doc_id: uuid.UUID | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        id=doc_id or uuid.uuid4(),
        version=version,
        title=f"Doc v{version}",
        content="body " * 20,
    )


def test_render_cache_evicts_lru_past_max_entries() -> None:
    cache = RenderCache(max_entries=3, max_bytes=1024 * 1024)
    doc_id = uuid.uuid4()
    docs = [_doc(v, doc_id=doc_id) for v in range(1, 6)]

    for d in docs[:3]:
        cache.put(d, "html", f"<p>{d.version}</p>", "text/html")

    # Promote v1 so v2 becomes the least recently used entry.
    assert cache.get(docs[0], "html") == ("<p>1</p>", "text/html")

    for d in docs[3:]:
        cache.put(d, "html", f"<p>{d.version}</p>", "text/html")

    assert len(cache) == 3
    assert cache.get(docs[0], "html") == ("<p>1</p>", "text/html")
    assert cache.get(docs[1], "html") is None
    assert cache.get(docs[2], "html") is None
    assert cache.get(docs[3], "html") == ("<p>4</p>", "text/html")
    assert cache.get(docs[4], "html") == ("<p>5</p>", "text/html")


def test_render_cache_enforces_byte_budget() -> None:
    cache = RenderCache(max_entries=100, max_bytes=250)
    doc_id = uuid.uuid4()

    for version in range(1, 20):
        cache.put(_doc(version, doc_id=doc_id), "html", "x" * 100, "text/html")

    assert len(cache) <= 2
    assert cache._total_bytes <= 250


def test_render_cache_skips_single_entry_over_byte_budget() -> None:
    cache = RenderCache(max_entries=10, max_bytes=100)
    d = _doc(1)
    cache.put(d, "html", "x" * 200, "text/html")

    assert len(cache) == 0
    assert cache.get(d, "html") is None
