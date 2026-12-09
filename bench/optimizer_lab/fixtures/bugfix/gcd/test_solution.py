from solution import gcd


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


def test_0():
    eq(gcd(12, 18), 6, "gcd(12, 18)")


def test_1():
    eq(gcd(7, 5), 1, "gcd(7, 5)")


def test_2():
    eq(gcd(10, 0), 10, "gcd(10, 0)")
