import json
from datetime import date
from decimal import Decimal
from io import StringIO
from unittest.mock import MagicMock

import pytest

from finance_warehouse import COLUMNS, LakehouseReceivablesWarehouse


VALUES = (
    "A000318274", "Bramblewood Outfitters", "USD", date(2025, 10, 15),
    Decimal("6000.00"), Decimal("1000.00"), Decimal("1200.00"),
    Decimal("800.00"), Decimal("500.00"), Decimal("2500.00"), Decimal("0.75"),
)


def test_dal_executes_query_maps_decimals_and_closes():
    response = StringIO(json.dumps([dict(zip(COLUMNS, map(str, VALUES), strict=True))]))
    open_response = MagicMock(return_value=response)
    result = LakehouseReceivablesWarehouse("http://localhost:8765", open_response).ar_aging()
    open_response.assert_called_once_with("http://localhost:8765/queries/aging", timeout=60)
    assert result == [dict(zip(COLUMNS, (
        "A000318274", "Bramblewood Outfitters", "USD", "2025-10-15",
        "6000.00", "1000.00", "1200.00", "800.00", "500.00", "2500.00", "0.75",
    ), strict=True))]
    assert response.closed


def test_dal_empty_results():
    response = StringIO("[]")
    assert LakehouseReceivablesWarehouse(open_response=lambda *a, **kw: response).ar_aging() == []


def test_dal_query_error_closes_connection():
    response = StringIO("not JSON")
    with pytest.raises(json.JSONDecodeError):
        LakehouseReceivablesWarehouse(open_response=lambda *a, **kw: response).ar_aging()
    assert response.closed


def test_null_ratio_and_formatted_values():
    values = list(VALUES)
    values[0] += " "
    values[2] += " "
    values[3] = "2025-10-15"
    values[4] = "   6000.00"
    values[-1] = None
    result = LakehouseReceivablesWarehouse._map_row(values)
    assert result["ACCOUNT_NO"] == "A000318274"
    assert result["CURRENCY_CD"] == "USD"
    assert result["OPEN_BALANCE"] == "6000.00"
    assert result["OPEN_RATIO"] is None
