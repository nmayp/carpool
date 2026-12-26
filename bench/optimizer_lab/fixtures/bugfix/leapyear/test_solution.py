from solution import days_in_month


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


def test_0():
    eq(days_in_month(1900, 2), 28, "days_in_month(1900, 2)")


def test_1():
    eq(days_in_month(2000, 2), 29, "days_in_month(2000, 2)")


def test_2():
    eq(days_in_month(2024, 2), 29, "days_in_month(2024, 2)")


def test_3():
    eq(days_in_month(2023, 4), 30, "days_in_month(2023, 4)")
