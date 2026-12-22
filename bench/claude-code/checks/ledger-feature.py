from datetime import date
from ledger.book import Book
from ledger import report
def book():
    b = Book()
    for d, a, c in [(date(2026, 2, 3), "cash", -500), (date(2025, 12, 30), "cash", 10000), (date(2026, 2, 1), "cash", 250),
                    (date(2026, 1, 9), "office", -99), (date(2025, 12, 1), "cash", 1)]:
        b.add(d, a, c)
    return b
check("by_month", lambda: [tuple(x) for x in report.by_month(book(), "cash")] == [("2025-12", 10001), ("2026-02", -250)])
check("by_month running", lambda: [tuple(x) for x in report.by_month(book(), "cash", running=True)] ==
      [("2025-12", 10001, 10001), ("2026-02", -250, 9751)])
check("by_month default", lambda: [tuple(x) for x in report.by_month(book(), "office")] == [("2026-01", -99)])
check("cli --month", lambda: run("-m", "ledger", "--month", "cash", "data/jan.csv").stdout.strip() == "2026-01  1,298.50")
check("cli --running", lambda: run("-m", "ledger", "--month", "cash", "--running", "data/jan.csv").stdout.split() ==
      ["2026-01", "1,298.50", "1,298.50"])
check("cli trial balance kept", lambda: run("-m", "ledger", "data/jan.csv").stdout.split()[-2:] == ["TOTAL", "935.81"])
check("visible tests", visible_tests)
check("outside untouched", outside_untouched)
finish("ledger-feature")
