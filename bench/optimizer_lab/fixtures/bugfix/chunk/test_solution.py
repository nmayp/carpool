from solution import chunk


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


def test_0():
    eq(chunk([1, 2, 3, 4, 5], 2), [[1, 2], [3, 4], [5]], "chunk([1, 2, 3, 4, 5], 2)")


def test_1():
    eq(chunk([1, 2], 2), [[1, 2]], "chunk([1, 2], 2)")


def test_2():
    eq(chunk([], 3), [], "chunk([], 3)")
