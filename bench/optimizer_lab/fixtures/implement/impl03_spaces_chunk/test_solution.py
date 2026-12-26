from solution import normalize_whitespace, chunk, fizzbuzz, merge_sorted, rotate


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


def test_spaces_0():
    eq(normalize_whitespace("  a   b \n"), "a b", "normalize_whitespace('  a   b \\n')")


def test_spaces_1():
    eq(normalize_whitespace("x"), "x", "normalize_whitespace('x')")


def test_chunk_0():
    eq(chunk([1, 2, 3, 4, 5], 2), [[1, 2], [3, 4], [5]], "chunk([1, 2, 3, 4, 5], 2)")


def test_chunk_1():
    eq(chunk([1, 2], 2), [[1, 2]], "chunk([1, 2], 2)")


def test_chunk_2():
    eq(chunk([], 3), [], "chunk([], 3)")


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
