from solution import count_vowels, clamp, flatten, is_palindrome, running_sum


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


def test_vowels_0():
    eq(count_vowels("Ubuntu"), 3, "count_vowels('Ubuntu')")


def test_vowels_1():
    eq(count_vowels("xyz"), 0, "count_vowels('xyz')")


def test_vowels_2():
    eq(count_vowels("AEIOU"), 5, "count_vowels('AEIOU')")


def test_clamp_0():
    eq(clamp(5, 0, 10), 5, "clamp(5, 0, 10)")


def test_clamp_1():
    eq(clamp(-3, 0, 10), 0, "clamp(-3, 0, 10)")


def test_clamp_2():
    eq(clamp(42, 0, 10), 10, "clamp(42, 0, 10)")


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
