from solution import celsius_to_fahrenheit


def eq(got, want, what):
    assert got == want, f"{what} returned {got!r}, expected {want!r}"


def test_0():
    eq(celsius_to_fahrenheit(100), 212, "celsius_to_fahrenheit(100)")


def test_1():
    eq(celsius_to_fahrenheit(0), 32, "celsius_to_fahrenheit(0)")


def test_2():
    eq(celsius_to_fahrenheit(-40), -40, "celsius_to_fahrenheit(-40)")
