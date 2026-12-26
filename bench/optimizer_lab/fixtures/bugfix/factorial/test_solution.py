from solution import factorial


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


def test_0():
    eq(factorial(0), 1, "factorial(0)")


def test_1():
    eq(factorial(5), 120, "factorial(5)")


def test_2():
    eq(factorial(1), 1, "factorial(1)")
