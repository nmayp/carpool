from solution import normalize_whitespace


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


def test_0():
    eq(normalize_whitespace("  a   b \n"), "a b", "normalize_whitespace('  a   b \\n')")


def test_1():
    eq(normalize_whitespace("x"), "x", "normalize_whitespace('x')")
