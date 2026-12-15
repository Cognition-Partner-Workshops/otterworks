"""The render cache stays bounded however many document versions are exported."""

import uuid
from types import SimpleNamespace

from app.services.render_cache import RenderCache
from app.telemetry import RENDER_CACHE_ENTRIES, SERVICE


def _doc(doc_id: uuid.UUID, version: int) -> SimpleNamespace:
    return SimpleNamespace(id=doc_id, version=version, title="t", content="c" * 100)


def test_inserting_past_the_bound_keeps_size_capped() -> None:
    cache = RenderCache(max_entries=50)
    doc_id = uuid.uuid4()
    for version in range(1, 501):
        cache.put(_doc(doc_id, version), "html", f"<p>{version}</p>", "text/html")

    assert len(cache) == 50
    assert RENDER_CACHE_ENTRIES.labels(SERVICE)._value.get() == 50
    assert cache.get(_doc(doc_id, 1), "html") is None
    assert cache.get(_doc(doc_id, 500), "html") == ("<p>500</p>", "text/html")


def test_recently_read_entry_survives_eviction() -> None:
    cache = RenderCache(max_entries=2)
    a, b, c = (_doc(uuid.uuid4(), 1) for _ in range(3))
    cache.put(a, "html", "a", "text/html")
    cache.put(b, "html", "b", "text/html")
    assert cache.get(a, "html") == ("a", "text/html")
    cache.put(c, "html", "c", "text/html")

    assert cache.get(b, "html") is None
    assert cache.get(a, "html") == ("a", "text/html")
    assert cache.get(c, "html") == ("c", "text/html")
