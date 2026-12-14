"""Regression tests for bounded LRU eviction in RenderCache."""

import uuid
from types import SimpleNamespace

from app.services.render_cache import DEFAULT_MAX_ENTRIES, RenderCache


def _fake_doc(doc_id: uuid.UUID, version: int, content: str = "body") -> SimpleNamespace:
    return SimpleNamespace(id=doc_id, version=version, title=f"Doc v{version}", content=content)


def test_render_cache_evicts_lru_past_max_entries():
    cache = RenderCache(max_entries=3)
    doc_id = uuid.uuid4()
    docs = [_fake_doc(doc_id, v) for v in range(1, 6)]

    for d in docs[:3]:
        cache.put(d, "html", f"<p>v{d.version}</p>", "text/html")
    assert len(cache) == 3

    # Touch version 1 so version 2 becomes the least-recently-used entry.
    assert cache.get(docs[0], "html") == ("<p>v1</p>", "text/html")

    cache.put(docs[3], "html", "<p>v4</p>", "text/html")
    assert len(cache) == 3
    assert cache.get(docs[1], "html") is None
    assert cache.get(docs[0], "html") == ("<p>v1</p>", "text/html")
    assert cache.get(docs[3], "html") == ("<p>v4</p>", "text/html")


def test_render_cache_stays_bounded_under_version_churn():
    cache = RenderCache()
    doc_id = uuid.uuid4()
    for version in range(1, 2500):
        doc = _fake_doc(doc_id, version)
        cache.put(doc, "html", f"<p>rendered {version}</p>", "text/html")

    assert len(cache) == DEFAULT_MAX_ENTRIES
    assert len(cache) <= 1000
    assert cache.get(_fake_doc(doc_id, 1), "html") is None
    assert cache.get(_fake_doc(doc_id, 2499), "html") == ("<p>rendered 2499</p>", "text/html")


def test_render_cache_enforces_byte_budget():
    cache = RenderCache(max_entries=100, max_bytes=100)
    doc_id = uuid.uuid4()
    for version in range(1, 10):
        cache.put(_fake_doc(doc_id, version), "html", "x" * 35, "text/html")

    assert len(cache) <= 2
    assert cache.get(_fake_doc(doc_id, 9), "html") == ("x" * 35, "text/html")
