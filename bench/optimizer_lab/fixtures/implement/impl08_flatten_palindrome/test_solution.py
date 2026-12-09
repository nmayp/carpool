from solution import flatten, is_palindrome, running_sum, word_count, remove_duplicates


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


def test_flatten_0():
    eq(flatten([1, [2, [3, [4]]]]), [1, 2, 3, 4], "flatten([1, [2, [3, [4]]]])")


def test_flatten_1():
    eq(flatten([]), [], "flatten([])")


def test_flatten_2():
    eq(flatten([[1], 2]), [1, 2], "flatten([[1], 2])")


def test_palindrome_0():
    eq(is_palindrome("Never odd or even"), True, "is_palindrome('Never odd or even')")


def test_palindrome_1():
    eq(is_palindrome("abc"), False, "is_palindrome('abc')")


def test_palindrome_2():
    eq(is_palindrome("Aba"), True, "is_palindrome('Aba')")


def test_runsum_0():
    eq(running_sum([1, 2, 3]), [1, 3, 6], "running_sum([1, 2, 3])")


def test_runsum_1():
    eq(running_sum([]), [], "running_sum([])")


def test_runsum_2():
    eq(running_sum([5]), [5], "running_sum([5])")


def test_wordcount_0():
    eq(word_count("a  b\tc\nd"), 4, "word_count('a  b\\tc\\nd')")


def test_wordcount_1():
    eq(word_count(""), 0, "word_count('')")


def test_wordcount_2():
    eq(word_count("one"), 1, "word_count('one')")


def test_dedupe_0():
    eq(remove_duplicates([3, 1, 3, 2, 1]), [3, 1, 2], "remove_duplicates([3, 1, 3, 2, 1])")


def test_dedupe_1():
    eq(remove_duplicates([]), [], "remove_duplicates([])")


def test_dedupe_2():
    eq(remove_duplicates(["b", "a", "b"]), ["b", "a"], "remove_duplicates(['b', 'a', 'b'])")
