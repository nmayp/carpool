from solution import factorial, capitalize_words, merge_sorted, median, roman_to_int, remove_duplicates, clamp, is_palindrome, word_count, running_sum


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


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


def test_merge_0():
    eq(merge_sorted([1, 4, 9], [2, 3]), [1, 2, 3, 4, 9], "merge_sorted([1, 4, 9], [2, 3])")


def test_merge_1():
    eq(merge_sorted([], [1]), [1], "merge_sorted([], [1])")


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


def test_dedupe_0():
    eq(remove_duplicates([3, 1, 3, 2, 1]), [3, 1, 2], "remove_duplicates([3, 1, 3, 2, 1])")


def test_dedupe_1():
    eq(remove_duplicates([]), [], "remove_duplicates([])")


def test_dedupe_2():
    eq(remove_duplicates(["b", "a", "b"]), ["b", "a"], "remove_duplicates(['b', 'a', 'b'])")


def test_clamp_0():
    eq(clamp(5, 0, 10), 5, "clamp(5, 0, 10)")


def test_clamp_1():
    eq(clamp(-3, 0, 10), 0, "clamp(-3, 0, 10)")


def test_clamp_2():
    eq(clamp(42, 0, 10), 10, "clamp(42, 0, 10)")


def test_palindrome_0():
    eq(is_palindrome("Never odd or even"), True, "is_palindrome('Never odd or even')")


def test_palindrome_1():
    eq(is_palindrome("abc"), False, "is_palindrome('abc')")


def test_palindrome_2():
    eq(is_palindrome("Aba"), True, "is_palindrome('Aba')")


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
