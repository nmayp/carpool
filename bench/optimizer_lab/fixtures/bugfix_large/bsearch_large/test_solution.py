from solution import clamp, days_in_month, word_count, running_sum, binary_search, second_largest, factorial, gcd, safe_div, median


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


def test_clamp_0():
    eq(clamp(5, 0, 10), 5, "clamp(5, 0, 10)")


def test_clamp_1():
    eq(clamp(-3, 0, 10), 0, "clamp(-3, 0, 10)")


def test_clamp_2():
    eq(clamp(42, 0, 10), 10, "clamp(42, 0, 10)")


def test_leapyear_0():
    eq(days_in_month(1900, 2), 28, "days_in_month(1900, 2)")


def test_leapyear_1():
    eq(days_in_month(2000, 2), 29, "days_in_month(2000, 2)")


def test_leapyear_2():
    eq(days_in_month(2024, 2), 29, "days_in_month(2024, 2)")


def test_leapyear_3():
    eq(days_in_month(2023, 4), 30, "days_in_month(2023, 4)")


def test_wordcount_0():
    eq(word_count("a  b\tc\nd"), 4, "word_count('a  b\\tc\\nd')")


def test_wordcount_1():
    eq(word_count(""), 0, "word_count('')")


def test_wordcount_2():
    eq(word_count("one"), 1, "word_count('one')")


def test_runsum_0():
    eq(running_sum([1, 2, 3]), [1, 3, 6], "running_sum([1, 2, 3])")


def test_runsum_1():
    eq(running_sum([]), [], "running_sum([])")


def test_runsum_2():
    eq(running_sum([5]), [5], "running_sum([5])")


def test_bsearch_0():
    eq(binary_search([1, 3, 5, 7], 7), 3, "binary_search([1, 3, 5, 7], 7)")


def test_bsearch_1():
    eq(binary_search([1, 3, 5, 7], 1), 0, "binary_search([1, 3, 5, 7], 1)")


def test_bsearch_2():
    eq(binary_search([1, 3, 5, 7], 4), -1, "binary_search([1, 3, 5, 7], 4)")


def test_bsearch_3():
    eq(binary_search([2], 2), 0, "binary_search([2], 2)")


def test_second_0():
    eq(second_largest([5, 5, 3, 1]), 3, "second_largest([5, 5, 3, 1])")


def test_second_1():
    eq(second_largest([1, 2]), 1, "second_largest([1, 2])")


def test_factorial_0():
    eq(factorial(0), 1, "factorial(0)")


def test_factorial_1():
    eq(factorial(5), 120, "factorial(5)")


def test_factorial_2():
    eq(factorial(1), 1, "factorial(1)")


def test_gcd_0():
    eq(gcd(12, 18), 6, "gcd(12, 18)")


def test_gcd_1():
    eq(gcd(7, 5), 1, "gcd(7, 5)")


def test_gcd_2():
    eq(gcd(10, 0), 10, "gcd(10, 0)")


def test_safediv_0():
    eq(safe_div(6, 3), 2, "safe_div(6, 3)")


def test_safediv_1():
    eq(safe_div(1, 0), None, "safe_div(1, 0)")


def test_median_0():
    eq(median([3, 1, 2]), 2, "median([3, 1, 2])")


def test_median_1():
    eq(median([4, 1, 3, 2]), 2.5, "median([4, 1, 3, 2])")


def test_median_2():
    eq(median([5]), 5, "median([5])")
