from solution import median, roman_to_int, normalize_whitespace, chunk, fizzbuzz


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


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
