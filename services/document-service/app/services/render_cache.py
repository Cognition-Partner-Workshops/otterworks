"""In-process memo of rendered document exports.

Added for the exports dashboard so repeated downloads of the same document
version do not re-render. Entries are keyed by document, version and format.
"""

from __future__ import annotations

from collections import OrderedDict

import structlog

from app.models.document import Document
from app.telemetry import RENDER_CACHE_ENTRIES, SERVICE

logger = structlog.get_logger()

DEFAULT_MAX_ENTRIES = 256
DEFAULT_MAX_BYTES = 16 * 1024 * 1024  # 16 MiB


class RenderCache:
    def __init__(
        self,
        max_entries: int = DEFAULT_MAX_ENTRIES,
        max_bytes: int = DEFAULT_MAX_BYTES,
    ) -> None:
        self._max_entries = max(0, max_entries)
        self._max_bytes = max(0, max_bytes)
        self._entries: OrderedDict[tuple[str, int, str], tuple[str, str, int]] = OrderedDict()
        self._total_bytes = 0

    @property
    def max_entries(self) -> int:
        return self._max_entries

    @property
    def max_bytes(self) -> int:
        return self._max_bytes

    @property
    def total_bytes(self) -> int:
        return self._total_bytes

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
        if self._max_entries == 0 or self._max_bytes == 0:
            return
        entry_bytes = len(body.encode("utf-8")) + len(content_type.encode("utf-8"))
        if entry_bytes > self._max_bytes:
            return

        key = self._key(document, fmt)
        existing = self._entries.pop(key, None)
        if existing is not None:
            self._total_bytes -= existing[2]

        self._entries[key] = (body, content_type, entry_bytes)
        self._total_bytes += entry_bytes

        while len(self._entries) > self._max_entries or self._total_bytes > self._max_bytes:
            _, evicted = self._entries.popitem(last=False)
            self._total_bytes -= evicted[2]

        RENDER_CACHE_ENTRIES.labels(SERVICE).set(len(self._entries))

    def clear(self) -> None:
        self._entries.clear()
        self._total_bytes = 0
        RENDER_CACHE_ENTRIES.labels(SERVICE).set(0)

    def __len__(self) -> int:
        return len(self._entries)


render_cache = RenderCache()
