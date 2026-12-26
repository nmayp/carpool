from solution import capitalize_words, merge_sorted, fizzbuzz, remove_duplicates, factorial, clamp, days_in_month, word_count, running_sum, second_largest


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


def test_capwords_0():
    eq(capitalize_words("hello big world"), "Hello Big World", "capitalize_words('hello big world')")


def test_capwords_1():
    eq(capitalize_words("a"), "A", "capitalize_words('a')")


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


def test_dedupe_0():
    eq(remove_duplicates([3, 1, 3, 2, 1]), [3, 1, 2], "remove_duplicates([3, 1, 3, 2, 1])")


def test_dedupe_1():
    eq(remove_duplicates([]), [], "remove_duplicates([])")


def test_dedupe_2():
    eq(remove_duplicates(["b", "a", "b"]), ["b", "a"], "remove_duplicates(['b', 'a', 'b'])")


def test_factorial_0():
    eq(factorial(0), 1, "factorial(0)")


def test_factorial_1():
    eq(factorial(5), 120, "factorial(5)")


def test_factorial_2():
    eq(factorial(1), 1, "factorial(1)")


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


def test_second_0():
    eq(second_largest([5, 5, 3, 1]), 3, "second_largest([5, 5, 3, 1])")


def test_second_1():
    eq(second_largest([1, 2]), 1, "second_largest([1, 2])")
