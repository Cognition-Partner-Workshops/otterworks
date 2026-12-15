"""The export render cache stays bounded however many versions are rendered."""

import uuid
from types import SimpleNamespace

from app.services.render_cache import RenderCache


def _doc(doc_id: uuid.UUID, version: int) -> SimpleNamespace:
    return SimpleNamespace(id=doc_id, version=version, title="t", content="x" * 100)


def test_cache_size_stays_capped_past_the_bound() -> None:
    cache = RenderCache(max_entries=50)
    doc_id = uuid.uuid4()
    for version in range(1, 1001):
        cache.put(_doc(doc_id, version), "html", f"<p>{version}</p>", "text/html")
        assert len(cache) <= 50
    assert len(cache) == 50
    assert cache.get(_doc(doc_id, 1), "html") is None
    assert cache.get(_doc(doc_id, 1000), "html") == ("<p>1000</p>", "text/html")


def test_recently_read_entry_survives_eviction() -> None:
    cache = RenderCache(max_entries=2)
    first, second, third = (_doc(uuid.uuid4(), 1) for _ in range(3))
    cache.put(first, "html", "a", "text/html")
    cache.put(second, "html", "b", "text/html")
    assert cache.get(first, "html") == ("a", "text/html")
    cache.put(third, "html", "c", "text/html")
    assert cache.get(second, "html") is None
    assert cache.get(first, "html") == ("a", "text/html")
    assert cache.get(third, "html") == ("c", "text/html")
