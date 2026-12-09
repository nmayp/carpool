from solution import is_prime, second_largest, capitalize_words, celsius_to_fahrenheit, median


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


def test_prime_0():
    eq(is_prime(1), False, "is_prime(1)")


def test_prime_1():
    eq(is_prime(2), True, "is_prime(2)")


def test_prime_2():
    eq(is_prime(9), False, "is_prime(9)")


def test_prime_3():
    eq(is_prime(13), True, "is_prime(13)")


def test_second_0():
    eq(second_largest([5, 5, 3, 1]), 3, "second_largest([5, 5, 3, 1])")


def test_second_1():
    eq(second_largest([1, 2]), 1, "second_largest([1, 2])")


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
