from solution import is_palindrome, word_count, parse_kv, normalize_whitespace, is_prime, flatten, gcd, roman_to_int, count_vowels, chunk


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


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


def test_prime_0():
    eq(is_prime(1), False, "is_prime(1)")


def test_prime_1():
    eq(is_prime(2), True, "is_prime(2)")


def test_prime_2():
    eq(is_prime(9), False, "is_prime(9)")


def test_prime_3():
    eq(is_prime(13), True, "is_prime(13)")


def test_flatten_0():
    eq(flatten([1, [2, [3, [4]]]]), [1, 2, 3, 4], "flatten([1, [2, [3, [4]]]])")


def test_flatten_1():
    eq(flatten([]), [], "flatten([])")


def test_flatten_2():
    eq(flatten([[1], 2]), [1, 2], "flatten([[1], 2])")


def test_gcd_0():
    eq(gcd(12, 18), 6, "gcd(12, 18)")


def test_gcd_1():
    eq(gcd(7, 5), 1, "gcd(7, 5)")


def test_gcd_2():
    eq(gcd(10, 0), 10, "gcd(10, 0)")


def test_roman_0():
    eq(roman_to_int("IV"), 4, "roman_to_int('IV')")


def test_roman_1():
    eq(roman_to_int("MCMXCIV"), 1994, "roman_to_int('MCMXCIV')")


def test_roman_2():
    eq(roman_to_int("III"), 3, "roman_to_int('III')")


def test_vowels_0():
    eq(count_vowels("Ubuntu"), 3, "count_vowels('Ubuntu')")


def test_vowels_1():
    eq(count_vowels("xyz"), 0, "count_vowels('xyz')")


def test_vowels_2():
    eq(count_vowels("AEIOU"), 5, "count_vowels('AEIOU')")


def test_chunk_0():
    eq(chunk([1, 2, 3, 4, 5], 2), [[1, 2], [3, 4], [5]], "chunk([1, 2, 3, 4, 5], 2)")


def test_chunk_1():
    eq(chunk([1, 2], 2), [[1, 2]], "chunk([1, 2], 2)")


def test_chunk_2():
    eq(chunk([], 3), [], "chunk([], 3)")
