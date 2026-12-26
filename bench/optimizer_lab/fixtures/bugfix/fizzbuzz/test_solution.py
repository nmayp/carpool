from solution import fizzbuzz


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


def test_0():
    eq(fizzbuzz(15), "FizzBuzz", "fizzbuzz(15)")


def test_1():
    eq(fizzbuzz(9), "Fizz", "fizzbuzz(9)")


def test_2():
    eq(fizzbuzz(10), "Buzz", "fizzbuzz(10)")


def test_3():
    eq(fizzbuzz(7), "7", "fizzbuzz(7)")
