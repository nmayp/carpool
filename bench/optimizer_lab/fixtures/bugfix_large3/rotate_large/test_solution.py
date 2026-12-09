from solution import chunk, merge_sorted, fizzbuzz, celsius_to_fahrenheit, rotate, parse_kv, days_in_month, binary_search, is_prime, second_largest


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


def test_chunk_0():
    eq(chunk([1, 2, 3, 4, 5], 2), [[1, 2], [3, 4], [5]], "chunk([1, 2, 3, 4, 5], 2)")


def test_chunk_1():
    eq(chunk([1, 2], 2), [[1, 2]], "chunk([1, 2], 2)")


def test_chunk_2():
    eq(chunk([], 3), [], "chunk([], 3)")


def test_merge_0():
    eq(merge_sorted([1, 4, 9], [2, 3]), [1, 2, 3, 4, 9], "merge_sorted([1, 4, 9], [2, 3])")


def test_merge_1():
    eq(merge_sorted([], [1]), [1], "merge_sorted([], [1])")


def test_fizzbuzz_0():
    eq(fizzbuzz(15), "FizzBuzz", "fizzbuzz(15)")


def test_fizzbuzz_1():
    eq(fizzbuzz(9), "Fizz", "fizzbuzz(9)")


def test_fizzbuzz_2():
    eq(fizzbuzz(10), "Buzz", "fizzbuzz(10)")


def test_fizzbuzz_3():
    eq(fizzbuzz(7), "7", "fizzbuzz(7)")


def test_fahrenheit_0():
    eq(celsius_to_fahrenheit(100), 212, "celsius_to_fahrenheit(100)")


def test_fahrenheit_1():
    eq(celsius_to_fahrenheit(0), 32, "celsius_to_fahrenheit(0)")


def test_fahrenheit_2():
    eq(celsius_to_fahrenheit(-40), -40, "celsius_to_fahrenheit(-40)")


def test_rotate_0():
    eq(rotate([1, 2, 3, 4], 1), [4, 1, 2, 3], "rotate([1, 2, 3, 4], 1)")


def test_rotate_1():
    eq(rotate([1, 2, 3], 3), [1, 2, 3], "rotate([1, 2, 3], 3)")


def test_rotate_2():
    eq(rotate([], 2), [], "rotate([], 2)")


def test_parsekv_0():
    eq(parse_kv("a=1;b=2"), {"a": "1", "b": "2"}, "parse_kv('a=1;b=2')")


def test_parsekv_1():
    eq(parse_kv(""), {}, "parse_kv('')")


def test_parsekv_2():
    eq(parse_kv("x=y"), {"x": "y"}, "parse_kv('x=y')")


def test_leapyear_0():
    eq(days_in_month(1900, 2), 28, "days_in_month(1900, 2)")


def test_leapyear_1():
    eq(days_in_month(2000, 2), 29, "days_in_month(2000, 2)")


def test_leapyear_2():
    eq(days_in_month(2024, 2), 29, "days_in_month(2024, 2)")


def test_leapyear_3():
    eq(days_in_month(2023, 4), 30, "days_in_month(2023, 4)")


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


def test_second_0():
    eq(second_largest([5, 5, 3, 1]), 3, "second_largest([5, 5, 3, 1])")


def test_second_1():
    eq(second_largest([1, 2]), 1, "second_largest([1, 2])")
