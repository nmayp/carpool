from solution import clamp


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


def test_0():
    eq(clamp(5, 0, 10), 5, "clamp(5, 0, 10)")


def test_1():
    eq(clamp(-3, 0, 10), 0, "clamp(-3, 0, 10)")


def test_2():
    eq(clamp(42, 0, 10), 10, "clamp(42, 0, 10)")
