from solution import capitalize_words, celsius_to_fahrenheit, median, roman_to_int, normalize_whitespace


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


def test_capwords_0():
    eq(capitalize_words("hello big world"), "Hello Big World", "capitalize_words('hello big world')")


def test_capwords_1():
    eq(capitalize_words("a"), "A", "capitalize_words('a')")


def test_fahrenheit_0():
    eq(celsius_to_fahrenheit(100), 212, "celsius_to_fahrenheit(100)")


def test_fahrenheit_1():
    eq(celsius_to_fahrenheit(0), 32, "celsius_to_fahrenheit(0)")


def test_fahrenheit_2():
    eq(celsius_to_fahrenheit(-40), -40, "celsius_to_fahrenheit(-40)")


def test_median_0():
    eq(median([3, 1, 2]), 2, "median([3, 1, 2])")


def test_median_1():
    eq(median([4, 1, 3, 2]), 2.5, "median([4, 1, 3, 2])")


def test_median_2():
    eq(median([5]), 5, "median([5])")


def test_roman_0():
    eq(roman_to_int("IV"), 4, "roman_to_int('IV')")


def test_roman_1():
    eq(roman_to_int("MCMXCIV"), 1994, "roman_to_int('MCMXCIV')")


def test_roman_2():
    eq(roman_to_int("III"), 3, "roman_to_int('III')")


def test_spaces_0():
    eq(normalize_whitespace("  a   b \n"), "a b", "normalize_whitespace('  a   b \\n')")


def test_spaces_1():
    eq(normalize_whitespace("x"), "x", "normalize_whitespace('x')")
