"""In-process memo of rendered document exports.

Added for the exports dashboard so repeated downloads of the same document
version do not re-render. Entries are keyed by document, version and format and
evicted least-recently-used once the entry count or the byte budget is exceeded,
so the cache cannot grow past a fixed share of the container's memory.
"""

from __future__ import annotations

import sys
from collections import OrderedDict

import structlog

from app.config import settings
from app.models.document import Document
from app.telemetry import RENDER_CACHE_BYTES, RENDER_CACHE_ENTRIES, SERVICE

logger = structlog.get_logger()


class RenderCache:
    def __init__(self, max_entries: int | None = None, max_bytes: int | None = None) -> None:
        self.max_entries = settings.render_cache_max_entries if max_entries is None else max_entries
        self.max_bytes = settings.render_cache_max_bytes if max_bytes is None else max_bytes
        self._entries: OrderedDict[tuple[str, int, str], tuple[str, str, int]] = OrderedDict()
        self._bytes = 0

    def _key(self, document: Document, fmt: str) -> tuple[str, int, str]:
        return (str(document.id), document.version, fmt)

    def get(self, document: Document, fmt: str) -> tuple[str, str] | None:
        key = self._key(document, fmt)
        hit = self._entries.get(key)
        if hit is None:
            return None
        self._entries.move_to_end(key)
        body, content_type, _ = hit
        return body, content_type

    def put(self, document: Document, fmt: str, body: str, content_type: str) -> None:
        size = sys.getsizeof(body)
        key = self._key(document, fmt)
        self._discard(key)
        if size > self.max_bytes or self.max_entries <= 0:
            self._publish()
            return
        self._entries[key] = (body, content_type, size)
        self._bytes += size
        evicted = 0
        while len(self._entries) > self.max_entries or self._bytes > self.max_bytes:
            _, (_, _, old_size) = self._entries.popitem(last=False)
            self._bytes -= old_size
            evicted += 1
        if evicted:
            logger.debug("render_cache_evicted", evicted=evicted, entries=len(self._entries))
        self._publish()

    def _discard(self, key: tuple[str, int, str]) -> None:
        old = self._entries.pop(key, None)
        if old is not None:
            self._bytes -= old[2]

    def _publish(self) -> None:
        RENDER_CACHE_ENTRIES.labels(SERVICE).set(len(self._entries))
        RENDER_CACHE_BYTES.labels(SERVICE).set(self._bytes)

    def clear(self) -> None:
        self._entries.clear()
        self._bytes = 0
        self._publish()

    @property
    def size_bytes(self) -> int:
        return self._bytes

    def __len__(self) -> int:
        return len(self._entries)


render_cache = RenderCache()
