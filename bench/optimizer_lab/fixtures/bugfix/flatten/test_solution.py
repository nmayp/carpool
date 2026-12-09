from solution import flatten


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


def test_0():
    eq(flatten([1, [2, [3, [4]]]]), [1, 2, 3, 4], "flatten([1, [2, [3, [4]]]])")


def test_1():
    eq(flatten([]), [], "flatten([])")


def test_2():
    eq(flatten([[1], 2]), [1, 2], "flatten([[1], 2])")
