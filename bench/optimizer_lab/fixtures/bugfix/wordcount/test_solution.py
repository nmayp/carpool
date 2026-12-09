from solution import word_count


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


def test_0():
    eq(word_count("a  b\tc\nd"), 4, "word_count('a  b\\tc\\nd')")


def test_1():
    eq(word_count(""), 0, "word_count('')")


def test_2():
    eq(word_count("one"), 1, "word_count('one')")
