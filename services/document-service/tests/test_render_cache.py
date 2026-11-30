"""The export render cache stays inside its entry and byte bounds."""

import sys
import uuid
from types import SimpleNamespace

from app.services.render_cache import RenderCache


def _doc(version: int = 1) -> SimpleNamespace:
    return SimpleNamespace(id=uuid.uuid4(), version=version, title="t", content="c")


def test_entry_count_stays_capped_past_the_bound():
    cache = RenderCache(max_entries=10, max_bytes=1 << 30)
    docs = [_doc() for _ in range(50)]
    for doc in docs:
        cache.put(doc, "html", f"<p>{doc.id}</p>", "text/html")
    assert len(cache) == 10
    assert cache.get(docs[0], "html") is None
    assert cache.get(docs[-1], "html") == (f"<p>{docs[-1].id}</p>", "text/html")


def test_byte_budget_stays_capped_past_the_bound():
    body = "x" * 100_000
    budget = sys.getsizeof(body) * 5
    cache = RenderCache(max_entries=1000, max_bytes=budget)
    for _ in range(200):
        cache.put(_doc(), "html", body, "text/html")
    assert len(cache) == 5
    assert cache.size_bytes <= budget


def test_least_recently_used_entry_is_evicted_first():
    cache = RenderCache(max_entries=2, max_bytes=1 << 30)
    a, b, c = _doc(), _doc(), _doc()
    cache.put(a, "html", "a", "text/html")
    cache.put(b, "html", "b", "text/html")
    assert cache.get(a, "html") is not None
    cache.put(c, "html", "c", "text/html")
    assert cache.get(b, "html") is None
    assert cache.get(a, "html") is not None
    assert cache.get(c, "html") is not None


def test_body_larger_than_budget_is_not_cached():
    cache = RenderCache(max_entries=10, max_bytes=1_000)
    cache.put(_doc(), "html", "x" * 10_000, "text/html")
    assert len(cache) == 0
    assert cache.size_bytes == 0


def test_replacing_an_entry_does_not_double_count_bytes():
    cache = RenderCache(max_entries=10, max_bytes=1 << 30)
    doc = _doc()
    cache.put(doc, "html", "x" * 1_000, "text/html")
    first = cache.size_bytes
    cache.put(doc, "html", "x" * 1_000, "text/html")
    assert len(cache) == 1
    assert cache.size_bytes == first


def test_new_versions_of_one_document_are_bounded():
    cache = RenderCache(max_entries=3, max_bytes=1 << 30)
    doc_id = uuid.uuid4()
    for version in range(1, 20):
        doc = SimpleNamespace(id=doc_id, version=version, title="t", content="c")
        cache.put(doc, "markdown", f"v{version}", "text/markdown")
    assert len(cache) == 3
