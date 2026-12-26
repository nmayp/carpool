from solution import remove_duplicates, gcd, parse_kv, safe_div, binary_search


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


def test_dedupe_0():
    eq(remove_duplicates([3, 1, 3, 2, 1]), [3, 1, 2], "remove_duplicates([3, 1, 3, 2, 1])")


def test_dedupe_1():
    eq(remove_duplicates([]), [], "remove_duplicates([])")


def test_dedupe_2():
    eq(remove_duplicates(["b", "a", "b"]), ["b", "a"], "remove_duplicates(['b', 'a', 'b'])")


def test_gcd_0():
    eq(gcd(12, 18), 6, "gcd(12, 18)")


def test_gcd_1():
    eq(gcd(7, 5), 1, "gcd(7, 5)")


def test_gcd_2():
    eq(gcd(10, 0), 10, "gcd(10, 0)")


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
