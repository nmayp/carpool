from solution import running_sum, word_count, remove_duplicates, gcd, parse_kv


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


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


def test_gcd_0():
    eq(gcd(12, 18), 6, "gcd(12, 18)")


def test_gcd_1():
    eq(gcd(7, 5), 1, "gcd(7, 5)")


def test_gcd_2():
    eq(gcd(10, 0), 10, "gcd(10, 0)")


def test_parsekv_0():
    eq(parse_kv("a=1;b=2"), {"a": "1", "b": "2"}, "parse_kv('a=1;b=2')")


def test_parsekv_1():
    eq(parse_kv(""), {}, "parse_kv('')")


def test_parsekv_2():
    eq(parse_kv("x=y"), {"x": "y"}, "parse_kv('x=y')")
