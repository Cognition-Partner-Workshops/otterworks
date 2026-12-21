import argparse
import csv
import json
import os
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlencode
from urllib.request import urlopen

EXPORTS = {
    "partner": ("extract_date", ",", (
        "INVOICE_NUMBER", "ACCOUNT_NUMBER", "INVOICE_DATE", "TOTAL_AMOUNT", "TAX_AMOUNT",
        "OPEN_BALANCE", "CURRENCY_CD",
    )),
    "account_status": ("business_date", "|", (
        "BUSINESS_DT", "STATUS_CD", "CURRENCY_CD", "ACCOUNT_COUNT",
    )),
}


def export(name, day, output):
    parameter, delimiter, columns = EXPORTS[name]
    url = os.environ.get("FINANCE_WAREHOUSE_URL", "http://127.0.0.1:8765").rstrip("/")
    query = urlencode({parameter: day.isoformat()})
    with urlopen(f"{url}/queries/{name}?{query}", timeout=60) as response:
        rows = json.load(response)
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", newline="", encoding="utf-8", dir=output.parent, delete=False) as stream:
            temporary = Path(stream.name)
            writer = csv.writer(stream, delimiter=delimiter, lineterminator="\n")
            writer.writerows([row[column] for column in columns] for row in rows)
        temporary.replace(output)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("name", choices=EXPORTS)
    parser.add_argument("date", type=date.fromisoformat)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    export(args.name, args.date, args.output)


if __name__ == "__main__":
    main()
