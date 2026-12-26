from solution import safe_div


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


def test_0():
    eq(safe_div(6, 3), 2, "safe_div(6, 3)")


def test_1():
    eq(safe_div(1, 0), None, "safe_div(1, 0)")
