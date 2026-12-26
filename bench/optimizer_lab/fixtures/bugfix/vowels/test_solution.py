from solution import count_vowels


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


def test_0():
    eq(count_vowels("Ubuntu"), 3, "count_vowels('Ubuntu')")


def test_1():
    eq(count_vowels("xyz"), 0, "count_vowels('xyz')")


def test_2():
    eq(count_vowels("AEIOU"), 5, "count_vowels('AEIOU')")
