from solution import median, remove_duplicates, rotate, is_palindrome, chunk, word_count, parse_kv, normalize_whitespace, flatten, is_prime


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


def test_median_0():
    eq(median([3, 1, 2]), 2, "median([3, 1, 2])")


def test_median_1():
    eq(median([4, 1, 3, 2]), 2.5, "median([4, 1, 3, 2])")


def test_median_2():
    eq(median([5]), 5, "median([5])")


def test_dedupe_0():
    eq(remove_duplicates([3, 1, 3, 2, 1]), [3, 1, 2], "remove_duplicates([3, 1, 3, 2, 1])")


def test_dedupe_1():
    eq(remove_duplicates([]), [], "remove_duplicates([])")


def test_dedupe_2():
    eq(remove_duplicates(["b", "a", "b"]), ["b", "a"], "remove_duplicates(['b', 'a', 'b'])")


def test_rotate_0():
    eq(rotate([1, 2, 3, 4], 1), [4, 1, 2, 3], "rotate([1, 2, 3, 4], 1)")


def test_rotate_1():
    eq(rotate([1, 2, 3], 3), [1, 2, 3], "rotate([1, 2, 3], 3)")


def test_rotate_2():
    eq(rotate([], 2), [], "rotate([], 2)")


def test_palindrome_0():
    eq(is_palindrome("Never odd or even"), True, "is_palindrome('Never odd or even')")


def test_palindrome_1():
    eq(is_palindrome("abc"), False, "is_palindrome('abc')")


def test_palindrome_2():
    eq(is_palindrome("Aba"), True, "is_palindrome('Aba')")


def test_chunk_0():
    eq(chunk([1, 2, 3, 4, 5], 2), [[1, 2], [3, 4], [5]], "chunk([1, 2, 3, 4, 5], 2)")


def test_chunk_1():
    eq(chunk([1, 2], 2), [[1, 2]], "chunk([1, 2], 2)")


def test_chunk_2():
    eq(chunk([], 3), [], "chunk([], 3)")


def test_wordcount_0():
    eq(word_count("a  b\tc\nd"), 4, "word_count('a  b\\tc\\nd')")


def test_wordcount_1():
    eq(word_count(""), 0, "word_count('')")


def test_wordcount_2():
    eq(word_count("one"), 1, "word_count('one')")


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


def test_flatten_0():
    eq(flatten([1, [2, [3, [4]]]]), [1, 2, 3, 4], "flatten([1, [2, [3, [4]]]])")


def test_flatten_1():
    eq(flatten([]), [], "flatten([])")


def test_flatten_2():
    eq(flatten([[1], 2]), [1, 2], "flatten([[1], 2])")


def test_prime_0():
    eq(is_prime(1), False, "is_prime(1)")


def test_prime_1():
    eq(is_prime(2), True, "is_prime(2)")


def test_prime_2():
    eq(is_prime(9), False, "is_prime(9)")


def test_prime_3():
    eq(is_prime(13), True, "is_prime(13)")
