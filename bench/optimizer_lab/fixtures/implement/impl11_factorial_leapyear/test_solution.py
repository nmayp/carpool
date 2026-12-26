from solution import factorial, days_in_month, is_prime, second_largest, capitalize_words


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


def test_factorial_0():
    eq(factorial(0), 1, "factorial(0)")


def test_factorial_1():
    eq(factorial(5), 120, "factorial(5)")


def test_factorial_2():
    eq(factorial(1), 1, "factorial(1)")


def test_leapyear_0():
    eq(days_in_month(1900, 2), 28, "days_in_month(1900, 2)")


def test_leapyear_1():
    eq(days_in_month(2000, 2), 29, "days_in_month(2000, 2)")


def test_leapyear_2():
    eq(days_in_month(2024, 2), 29, "days_in_month(2024, 2)")


def test_leapyear_3():
    eq(days_in_month(2023, 4), 30, "days_in_month(2023, 4)")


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
