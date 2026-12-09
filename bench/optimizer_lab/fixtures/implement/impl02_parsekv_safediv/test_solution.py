from solution import parse_kv, safe_div, binary_search, factorial, days_in_month


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


def test_parsekv_0():
    eq(parse_kv("a=1;b=2"), {"a": "1", "b": "2"}, "parse_kv('a=1;b=2')")


def test_parsekv_1():
    eq(parse_kv(""), {}, "parse_kv('')")


def test_parsekv_2():
    eq(parse_kv("x=y"), {"x": "y"}, "parse_kv('x=y')")


def test_safediv_0():
    eq(safe_div(6, 3), 2, "safe_div(6, 3)")


def test_safediv_1():
    eq(safe_div(1, 0), None, "safe_div(1, 0)")


def test_bsearch_0():
    eq(binary_search([1, 3, 5, 7], 7), 3, "binary_search([1, 3, 5, 7], 7)")


def test_bsearch_1():
    eq(binary_search([1, 3, 5, 7], 1), 0, "binary_search([1, 3, 5, 7], 1)")


def test_bsearch_2():
    eq(binary_search([1, 3, 5, 7], 4), -1, "binary_search([1, 3, 5, 7], 4)")


def test_bsearch_3():
    eq(binary_search([2], 2), 0, "binary_search([2], 2)")


def test_factorial_0():
    eq(factorial(0), 1, "factorial(0)")


def test_factorial_1():
    eq(factorial(5), 120, "factorial(5)")


def test_factorial_2():
    eq(factorial(1), 1, "factorial(1)")


def test_leapyear_0():
    eq(days_in_month(1900, 2), 28, "days_in_month(1900, 2)")


def test_leapyear_1():
    eq(days_in_month(2000, 2), 29, "days_in_month(2000, 2)")


def test_leapyear_2():
    eq(days_in_month(2024, 2), 29, "days_in_month(2024, 2)")


def test_leapyear_3():
    eq(days_in_month(2023, 4), 30, "days_in_month(2023, 4)")
