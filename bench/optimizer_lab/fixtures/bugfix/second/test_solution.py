from solution import second_largest


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


def test_0():
    eq(second_largest([5, 5, 3, 1]), 3, "second_largest([5, 5, 3, 1])")


def test_1():
    eq(second_largest([1, 2]), 1, "second_largest([1, 2])")
