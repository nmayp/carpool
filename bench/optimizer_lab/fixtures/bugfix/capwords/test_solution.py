from solution import capitalize_words


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


def test_0():
    eq(capitalize_words("hello big world"), "Hello Big World", "capitalize_words('hello big world')")


def test_1():
    eq(capitalize_words("a"), "A", "capitalize_words('a')")
