from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Protocol
from urllib.parse import urlencode
from urllib.request import urlopen

from pydantic_settings import BaseSettings

COLUMNS = ("INVOICE_NO", "CUSTOMER_NAME", "ACCOUNT_NO", "INVOICE_DATE", "CURRENCY_CD",
           "AMOUNT_DUE", "TAX_AMT", "OPEN_BALANCE")
MAX_INVOICES = 100000


class WarehouseSettings(BaseSettings):
    enabled: bool = True
    url: str = "http://127.0.0.1:8765"

    model_config = {"env_prefix": "FINANCE_WAREHOUSE_", "extra": "ignore"}


@dataclass(frozen=True)
class InvoiceExportRow:
    invoice_no: str
    customer_name: str
    account_no: str
    invoice_date: date
    currency_cd: str
    amount_due: Decimal
    tax_amt: Decimal
    open_balance: Decimal

    @classmethod
    def from_values(cls, values: list[Any] | tuple[Any, ...]) -> InvoiceExportRow:
        invoice_no, customer, account, issued, currency, amount, tax, balance = values
        return cls(
            str(invoice_no),
            str(customer),
            str(account).strip(),
            issued if isinstance(issued, date) else date.fromisoformat(str(issued).strip()),
            str(currency).strip(),
            Decimal(str(amount).strip()),
            Decimal(str(tax).strip()),
            Decimal(str(balance).strip()),
        )


class InvoiceWarehouse(Protocol):
    def invoices_for_run(self, run_date: date | None) -> list[InvoiceExportRow]: ...


class LakehouseInvoiceWarehouse:
    def __init__(
        self,
        settings: WarehouseSettings | None = None,
        open_response: Callable[..., Any] = urlopen,
    ) -> None:
        self.settings = settings or WarehouseSettings()
        self._open_response = open_response

    def invoices_for_run(self, run_date: date | None) -> list[InvoiceExportRow]:
        if not self.settings.enabled:
            raise RuntimeError("finance warehouse export is disabled")
        query = f"?{urlencode({'run_date': run_date.isoformat()})}" if run_date else ""
        url = f"{self.settings.url.rstrip('/')}/queries/billing{query}"
        with self._open_response(url, timeout=60) as response:
            rows = json.load(response)
        if len(rows) > MAX_INVOICES:
            raise RuntimeError("invoice export exceeds 100000 rows; narrow the export window")
        return [
            InvoiceExportRow.from_values(tuple(row[column] for column in COLUMNS)) for row in rows
        ]
