from solution import median


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


def test_0():
    eq(median([3, 1, 2]), 2, "median([3, 1, 2])")


def test_1():
    eq(median([4, 1, 3, 2]), 2.5, "median([4, 1, 3, 2])")


def test_2():
    eq(median([5]), 5, "median([5])")
