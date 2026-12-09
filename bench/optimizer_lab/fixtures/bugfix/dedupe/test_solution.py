from solution import remove_duplicates


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


def test_0():
    eq(remove_duplicates([3, 1, 3, 2, 1]), [3, 1, 2], "remove_duplicates([3, 1, 3, 2, 1])")


def test_1():
    eq(remove_duplicates([]), [], "remove_duplicates([])")


def test_2():
    eq(remove_duplicates(["b", "a", "b"]), ["b", "a"], "remove_duplicates(['b', 'a', 'b'])")
