import csv
from datetime import date

from .money import parse_amount

COLUMNS = ("date", "account", "amount", "memo")


def read_rows(lines):
    """(day, account, cents, memo) for each row of a CSV whose header names the columns; memo is optional.
    Blank lines are skipped."""
    reader = csv.DictReader(line for line in lines if line.strip())
    missing = [c for c in COLUMNS[:3] if c not in (reader.fieldnames or [])]
    if missing:
        raise ValueError(f"missing columns: {', '.join(missing)}")
    out = []
    for n, row in enumerate(reader, start=2):
        try:
            out.append((date.fromisoformat(row["date"].strip()), row["account"].strip(),
                        parse_amount(row["amount"]), (row.get("memo") or "").strip()))
        except ValueError as exc:
            raise ValueError(f"line {n}: {exc}") from None
    return out


def load(book, path):
    """Add a CSV file's rows to the book; returns how many were added."""
    with open(path, encoding="utf-8", newline="") as f:
        rows = read_rows(f)
    for row in rows:
        book.add(*row)
    return len(rows)
