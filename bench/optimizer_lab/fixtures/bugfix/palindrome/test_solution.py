from solution import is_palindrome


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


def test_0():
    eq(is_palindrome("Never odd or even"), True, "is_palindrome('Never odd or even')")


def test_1():
    eq(is_palindrome("abc"), False, "is_palindrome('abc')")


def test_2():
    eq(is_palindrome("Aba"), True, "is_palindrome('Aba')")
