from solution import roman_to_int


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


def test_0():
    eq(roman_to_int("IV"), 4, "roman_to_int('IV')")


def test_1():
    eq(roman_to_int("MCMXCIV"), 1994, "roman_to_int('MCMXCIV')")


def test_2():
    eq(roman_to_int("III"), 3, "roman_to_int('III')")
