from solution import fizzbuzz, merge_sorted, rotate, count_vowels, clamp


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


def test_fizzbuzz_0():
    eq(fizzbuzz(15), "FizzBuzz", "fizzbuzz(15)")


def test_fizzbuzz_1():
    eq(fizzbuzz(9), "Fizz", "fizzbuzz(9)")


def test_fizzbuzz_2():
    eq(fizzbuzz(10), "Buzz", "fizzbuzz(10)")


def test_fizzbuzz_3():
    eq(fizzbuzz(7), "7", "fizzbuzz(7)")


def test_merge_0():
    eq(merge_sorted([1, 4, 9], [2, 3]), [1, 2, 3, 4, 9], "merge_sorted([1, 4, 9], [2, 3])")


def test_merge_1():
    eq(merge_sorted([], [1]), [1], "merge_sorted([], [1])")


def test_rotate_0():
    eq(rotate([1, 2, 3, 4], 1), [4, 1, 2, 3], "rotate([1, 2, 3, 4], 1)")


def test_rotate_1():
    eq(rotate([1, 2, 3], 3), [1, 2, 3], "rotate([1, 2, 3], 3)")


def test_rotate_2():
    eq(rotate([], 2), [], "rotate([], 2)")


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
