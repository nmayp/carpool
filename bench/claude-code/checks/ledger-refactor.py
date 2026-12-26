import dataclasses
from datetime import date
from ledger import importer
from ledger.book import Book
def rows():
    r = importer.read_rows(["date,account,amount\n", "2026-01-02, cash ,(1.5)\n"])
    return r[0]
check("Row dataclass", lambda: dataclasses.is_dataclass(importer.Row) and
      [f.name for f in dataclasses.fields(importer.Row)] == ["day", "account", "cents", "memo"])
check("rows are Row", lambda: isinstance(rows(), importer.Row) and rows() == importer.Row(date(2026, 1, 2), "cash", -150, ""))
def frozen():
    try:
        rows().cents = 1
    except dataclasses.FrozenInstanceError:
        return True
    return False
check("Row frozen", frozen)
def errors():
    try:
        importer.read_rows(["date,account,amount\n", "2026-01-02,cash,1\n", "2026-01-03,cash,x\n"])
    except ValueError as e:
        return str(e) == "line 3: not an amount: 'x'"
    return False
check("error messages kept", errors)
check("history", lambda: hasattr(Book, "history") and not hasattr(Book, "entries"))
check("no old name", lambda: not any("entries(" in f.read_text() or ".entries" in f.read_text() for f in P.rglob("*.py")))
check("cli output", lambda: run("-m", "ledger", "data/jan.csv").stdout.split() ==
      "cash 1,298.50 office (50.49) travel (312.20) TOTAL 935.81".split())
check("visible tests", visible_tests)
check("outside untouched", outside_untouched)
finish("ledger-refactor")
