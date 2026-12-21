from __future__ import annotations

import json
import os
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from typing import Any, Protocol
from urllib.request import urlopen

COLUMNS = (
    "ACCOUNT_NO", "CUSTOMER_NAME", "CURRENCY_CD", "OLDEST_DUE_DATE", "OPEN_BALANCE",
    "CURRENT_AMT", "DAYS_1_30", "DAYS_31_60", "DAYS_61_90", "DAYS_OVER_90", "OPEN_RATIO",
)


class ReceivablesWarehouse(Protocol):
    def ar_aging(self) -> list[dict[str, Any]]: ...


class LakehouseReceivablesWarehouse:
    def __init__(
        self, url: str | None = None, open_response: Callable[..., Any] = urlopen,
    ) -> None:
        self.url = url or os.getenv("FINANCE_WAREHOUSE_URL", "http://127.0.0.1:8765")
        self._open_response = open_response

    def ar_aging(self) -> list[dict[str, Any]]:
        with self._open_response(f"{self.url.rstrip('/')}/queries/aging", timeout=60) as response:
            rows = json.load(response)
        return [self._map_row(tuple(row[column] for column in COLUMNS)) for row in rows]

    @staticmethod
    def _map_row(row: list[Any] | tuple[Any, ...]) -> dict[str, Any]:
        mapped = dict(zip(COLUMNS, row, strict=True))
        for column in COLUMNS[4:]:
            if mapped[column] is not None:
                mapped[column] = str(Decimal(str(mapped[column]).strip()))
        due = mapped["OLDEST_DUE_DATE"]
        mapped["OLDEST_DUE_DATE"] = (
            due.isoformat() if isinstance(due, date) else str(due).strip()
        )
        mapped["ACCOUNT_NO"] = str(mapped["ACCOUNT_NO"]).strip()
        mapped["CURRENCY_CD"] = str(mapped["CURRENCY_CD"]).strip()
        return mapped
