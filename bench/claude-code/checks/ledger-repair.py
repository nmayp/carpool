from datetime import date
from ledger.money import parse_amount
from ledger.book import Book
from ledger.importer import load
check("one-decimal amounts", lambda: [parse_amount(x) for x in ("(1.5)", "2.5", "0.05", "1.25", "7")] == [-150, 250, 5, 125, 700])
def upto():
    b = Book(); load(b, "data/jan.csv")
    return (b.balance("cash", upto=date(2026, 1, 31)) == 129850 and b.balance("cash", upto=date(2026, 1, 30)) == 249850
            and b.balance("office", upto=date(2026, 1, 5)) == -4050)
check("balance up to and including the day", upto)
check("cli output", lambda: run("-m", "ledger", "data/jan.csv").stdout.split() ==
      "cash 1,298.50 office (50.49) travel (312.20) TOTAL 935.81".split())
check("tests added", lambda: not unchanged("tests") and any("upto" in f.read_text() for f in (P / "tests").glob("*.py")))
check("visible tests", visible_tests)
check("outside untouched", outside_untouched)
finish("ledger-repair")
