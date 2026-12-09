from solution import rotate


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


def test_0():
    eq(rotate([1, 2, 3, 4], 1), [4, 1, 2, 3], "rotate([1, 2, 3, 4], 1)")


def test_1():
    eq(rotate([1, 2, 3], 3), [1, 2, 3], "rotate([1, 2, 3], 3)")


def test_2():
    eq(rotate([], 2), [], "rotate([], 2)")
