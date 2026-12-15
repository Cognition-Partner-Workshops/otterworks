"""The render cache stays bounded no matter how many versions are exported."""

import uuid

from app.models.document import Document
from app.services.render_cache import RenderCache
from app.telemetry import RENDER_CACHE_ENTRIES, SERVICE


def _doc(version: int, doc_id: uuid.UUID | None = None) -> Document:
    return Document(id=doc_id or uuid.uuid4(), version=version, title="t", content="c" * 64)


def test_cache_size_stays_capped_past_the_bound():
    cache = RenderCache(max_entries=50)
    doc_id = uuid.uuid4()
    for version in range(1, 501):
        cache.put(_doc(version, doc_id), "html", "<p>body</p>", "text/html")
    assert len(cache) == 50
    assert RENDER_CACHE_ENTRIES.labels(SERVICE)._value.get() == 50
    assert cache.get(_doc(500, doc_id), "html") is not None
    assert cache.get(_doc(1, doc_id), "html") is None


def test_recently_read_entry_survives_eviction():
    cache = RenderCache(max_entries=2)
    a, b, c = _doc(1), _doc(1), _doc(1)
    cache.put(a, "html", "a", "text/html")
    cache.put(b, "html", "b", "text/html")
    assert cache.get(a, "html") == ("a", "text/html")
    cache.put(c, "html", "c", "text/html")
    assert cache.get(a, "html") is not None
    assert cache.get(b, "html") is None
