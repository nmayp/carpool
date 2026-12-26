from solution import parse_kv


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


def test_0():
    eq(parse_kv("a=1;b=2"), {"a": "1", "b": "2"}, "parse_kv('a=1;b=2')")


def test_1():
    eq(parse_kv(""), {}, "parse_kv('')")


def test_2():
    eq(parse_kv("x=y"), {"x": "y"}, "parse_kv('x=y')")
