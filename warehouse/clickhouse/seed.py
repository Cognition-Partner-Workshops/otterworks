"""Deterministic copy-tool input. One headerless TSV stream per source table."""

import argparse
import sys
from datetime import date, timedelta

INVOICES = 2_000_000
CUSTOMERS = 50_000
START = date(2025, 7, 1)
DATES = [(START + timedelta(days=i)).isoformat() for i in range(760)]
NULL = r"\N"
COUNTS = {
    "customer_account": CUSTOMERS,
    "invoice_header": INVOICES,
    "invoice_line": INVOICES * 5,
    "payment": INVOICES * 3 // 4,
    "gl_account": 5,
    "gl_journal_line": INVOICES * 2,
}


def scramble(i):
    return (i * 2654435761) & 0xFFFFFFFF


def day(i):
    return scramble(i ^ 0x312983) % 730


def customer(i):
    # The largest accounts receive a disproportionate share of invoices.
    key = scramble(i ^ 0xA55A)
    return 1 + (key // 10 % 100 if key % 10 < 6 else key // 10 % CUSTOMERS)


def net(i):
    return 1000 + scramble(i ^ 0xB552) % 60_000


def tax(i):
    return net(i) // 10 if i % 11 else None


def gross(i):
    return net(i) + (tax(i) or 0)


def money(cents):
    return f"{cents // 100}.{cents % 100:02d}" if cents is not None else NULL


def rows(table):
    if table == "customer_account":
        for i in range(1, CUSTOMERS + 1):
            yield (
                i,
                f"AC{i:06}",
                f"Customer {i:06}",
                ("NA", "EMEA", "APAC", NULL)[i % 4],
            )
    elif table == "invoice_header":
        for i in range(1, INVOICES + 1):
            yield (
                i,
                customer(i),
                DATES[day(i)],
                DATES[day(i) + 1],
                ("USD", "EUR", "GBP")[i % 3],
                money(gross(i)),
                money(tax(i)),
                f"INV{i:08}",
            )
    elif table == "invoice_line":
        for i in range(1, INVOICES + 1):
            subtotal = net(i)
            portion, remainder = divmod(subtotal, 4)
            for j, label in enumerate(("storage", "seat", "usage", "support", "tax")):
                amount = (
                    (tax(i) or 0) if j == 4 else portion + (remainder if j == 0 else 0)
                )
                if i % 10007 == 0 and j == 2:
                    amount += 1
                yield (i - 1) * 5 + j + 1, i, label, money(amount)
    elif table == "payment":
        for p in range(1, COUNTS[table] + 1):
            # Some invoices have installments, some have none.
            i = p if p % 7 else p - 1
            amount = gross(i) // 2 if p % 7 in (0, 6) or i % 8 == 0 else gross(i)
            yield p, i, DATES[day(i) + 1 + p % 28], money(amount)
    elif table == "gl_account":
        for i, label in enumerate(
            ("Receivables", "Sales", "Tax", "Cash", "Adjustments"), 1
        ):
            yield i, f"{i}000", label
    elif table == "gl_journal_line":
        for i in range(1, INVOICES + 1):
            posting = DATES[day(i) + 1]
            amount = money(gross(i))
            yield i * 2 - 1, i, 1, posting, amount, NULL
            yield i * 2, i, 2, posting, NULL, amount


def write_table(table, out):
    for row in rows(table):
        out.write("\t".join(map(str, row)) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("table", choices=COUNTS)
    write_table(parser.parse_args().table, sys.stdout)
