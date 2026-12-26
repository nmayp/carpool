from solution import is_prime


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


def test_0():
    eq(is_prime(1), False, "is_prime(1)")


def test_1():
    eq(is_prime(2), True, "is_prime(2)")


def test_2():
    eq(is_prime(9), False, "is_prime(9)")


def test_3():
    eq(is_prime(13), True, "is_prime(13)")
