from solution import running_sum


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


def test_0():
    eq(running_sum([1, 2, 3]), [1, 3, 6], "running_sum([1, 2, 3])")


def test_1():
    eq(running_sum([]), [], "running_sum([])")


def test_2():
    eq(running_sum([5]), [5], "running_sum([5])")
