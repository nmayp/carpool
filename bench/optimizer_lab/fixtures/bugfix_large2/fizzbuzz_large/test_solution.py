from solution import is_palindrome, celsius_to_fahrenheit, parse_kv, normalize_whitespace, fizzbuzz, binary_search, is_prime, roman_to_int, factorial, capitalize_words


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


def test_palindrome_0():
    eq(is_palindrome("Never odd or even"), True, "is_palindrome('Never odd or even')")


def test_palindrome_1():
    eq(is_palindrome("abc"), False, "is_palindrome('abc')")


def test_palindrome_2():
    eq(is_palindrome("Aba"), True, "is_palindrome('Aba')")


def test_fahrenheit_0():
    eq(celsius_to_fahrenheit(100), 212, "celsius_to_fahrenheit(100)")


def test_fahrenheit_1():
    eq(celsius_to_fahrenheit(0), 32, "celsius_to_fahrenheit(0)")


def test_fahrenheit_2():
    eq(celsius_to_fahrenheit(-40), -40, "celsius_to_fahrenheit(-40)")


def test_parsekv_0():
    eq(parse_kv("a=1;b=2"), {"a": "1", "b": "2"}, "parse_kv('a=1;b=2')")


def test_parsekv_1():
    eq(parse_kv(""), {}, "parse_kv('')")


def test_parsekv_2():
    eq(parse_kv("x=y"), {"x": "y"}, "parse_kv('x=y')")


def test_spaces_0():
    eq(normalize_whitespace("  a   b \n"), "a b", "normalize_whitespace('  a   b \\n')")


def test_spaces_1():
    eq(normalize_whitespace("x"), "x", "normalize_whitespace('x')")


def test_fizzbuzz_0():
    eq(fizzbuzz(15), "FizzBuzz", "fizzbuzz(15)")


def test_fizzbuzz_1():
    eq(fizzbuzz(9), "Fizz", "fizzbuzz(9)")


def test_fizzbuzz_2():
    eq(fizzbuzz(10), "Buzz", "fizzbuzz(10)")


def test_fizzbuzz_3():
    eq(fizzbuzz(7), "7", "fizzbuzz(7)")


def test_bsearch_0():
    eq(binary_search([1, 3, 5, 7], 7), 3, "binary_search([1, 3, 5, 7], 7)")


def test_bsearch_1():
    eq(binary_search([1, 3, 5, 7], 1), 0, "binary_search([1, 3, 5, 7], 1)")


def test_bsearch_2():
    eq(binary_search([1, 3, 5, 7], 4), -1, "binary_search([1, 3, 5, 7], 4)")


def test_bsearch_3():
    eq(binary_search([2], 2), 0, "binary_search([2], 2)")


def test_prime_0():
    eq(is_prime(1), False, "is_prime(1)")


def test_prime_1():
    eq(is_prime(2), True, "is_prime(2)")


def test_prime_2():
    eq(is_prime(9), False, "is_prime(9)")


def test_prime_3():
    eq(is_prime(13), True, "is_prime(13)")


def test_roman_0():
    eq(roman_to_int("IV"), 4, "roman_to_int('IV')")


def test_roman_1():
    eq(roman_to_int("MCMXCIV"), 1994, "roman_to_int('MCMXCIV')")


def test_roman_2():
    eq(roman_to_int("III"), 3, "roman_to_int('III')")


def test_factorial_0():
    eq(factorial(0), 1, "factorial(0)")


def test_factorial_1():
    eq(factorial(5), 120, "factorial(5)")


def test_factorial_2():
    eq(factorial(1), 1, "factorial(1)")


def test_capwords_0():
    eq(capitalize_words("hello big world"), "Hello Big World", "capitalize_words('hello big world')")


def test_capwords_1():
    eq(capitalize_words("a"), "A", "capitalize_words('a')")
