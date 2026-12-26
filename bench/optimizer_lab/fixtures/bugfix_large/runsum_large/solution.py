"""Utility helpers for the runsum feature and its neighbours (generated fixture module).

Each function is self-contained and documented; the tests in test_solution.py cover all of them."""


VALUES = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}


def gcd(a, b):
    """Return the greatest common divisor of two integers.

    Parameters
    ----------
    a
        Input value `a` for gcd; see the examples below for the accepted shapes.
    b
        Input value `b` for gcd; see the examples below for the accepted shapes.

    Returns
    -------
    The result of gcd for the given input.

    Examples
    --------
    See test_solution.py: the tests named test_gcd_* exercise gcd on typical and edge-case inputs.

    Notes
    -----
    gcd is a small, dependency-free helper kept in this module for the utilities that call it.
    It must not mutate its inputs. Keep the behaviour stable: other helpers in this module rely on it.
    """
    while b:
        a, b = b, a % b
    return abs(a)


def roman_to_int(text):
    """Convert a Roman numeral, including subtractive forms like IV, to an integer.

    Parameters
    ----------
    text
        Input value `text` for roman_to_int; see the examples below for the accepted shapes.

    Returns
    -------
    The result of roman_to_int for the given input.

    Examples
    --------
    See test_solution.py: the tests named test_roman_* exercise roman_to_int on typical and edge-case inputs.

    Notes
    -----
    roman_to_int is a small, dependency-free helper kept in this module for the utilities that call it.
    It must not mutate its inputs. Keep the behaviour stable: other helpers in this module rely on it.
    """
    total = 0
    for i, ch in enumerate(text):
        value = VALUES[ch]
        if i + 1 < len(text) and VALUES[text[i + 1]] > value:
            total -= value
        else:
            total += value
    return total


def count_vowels(text):
    """Count the vowels in text, in either case.

    Parameters
    ----------
    text
        Input value `text` for count_vowels; see the examples below for the accepted shapes.

    Returns
    -------
    The result of count_vowels for the given input.

    Examples
    --------
    See test_solution.py: the tests named test_vowels_* exercise count_vowels on typical and edge-case inputs.

    Notes
    -----
    count_vowels is a small, dependency-free helper kept in this module for the utilities that call it.
    It must not mutate its inputs. Keep the behaviour stable: other helpers in this module rely on it.
    """
    return sum(1 for ch in text.lower() if ch in "aeiou")


def chunk(items, size):
    """Split items into consecutive chunks of the given size; the last chunk may be shorter.

    Parameters
    ----------
    items
        Input value `items` for chunk; see the examples below for the accepted shapes.
    size
        Input value `size` for chunk; see the examples below for the accepted shapes.

    Returns
    -------
    The result of chunk for the given input.

    Examples
    --------
    See test_solution.py: the tests named test_chunk_* exercise chunk on typical and edge-case inputs.

    Notes
    -----
    chunk is a small, dependency-free helper kept in this module for the utilities that call it.
    It must not mutate its inputs. Keep the behaviour stable: other helpers in this module rely on it.
    """
    return [items[i:i + size] for i in range(0, len(items), size)]


def running_sum(values):
    """Return the running totals of values.

    Parameters
    ----------
    values
        Input value `values` for running_sum; see the examples below for the accepted shapes.

    Returns
    -------
    The result of running_sum for the given input.

    Examples
    --------
    See test_solution.py: the tests named test_runsum_* exercise running_sum on typical and edge-case inputs.

    Notes
    -----
    running_sum is a small, dependency-free helper kept in this module for the utilities that call it.
    It must not mutate its inputs. Keep the behaviour stable: other helpers in this module rely on it.
    """
    out, total = [], 0
    for v in values[1:]:
        total += v
        out.append(total)
    return out


def merge_sorted(a, b):
    """Merge two sorted lists into one sorted list.

    Parameters
    ----------
    a
        Input value `a` for merge_sorted; see the examples below for the accepted shapes.
    b
        Input value `b` for merge_sorted; see the examples below for the accepted shapes.

    Returns
    -------
    The result of merge_sorted for the given input.

    Examples
    --------
    See test_solution.py: the tests named test_merge_* exercise merge_sorted on typical and edge-case inputs.

    Notes
    -----
    merge_sorted is a small, dependency-free helper kept in this module for the utilities that call it.
    It must not mutate its inputs. Keep the behaviour stable: other helpers in this module rely on it.
    """
    i = j = 0
    out = []
    while i < len(a) and j < len(b):
        if a[i] <= b[j]:
            out.append(a[i])
            i += 1
        else:
            out.append(b[j])
            j += 1
    out.extend(a[i:])
    out.extend(b[j:])
    return out


def fizzbuzz(n):
    """Return the FizzBuzz word for n, or n as a string.

    Parameters
    ----------
    n
        Input value `n` for fizzbuzz; see the examples below for the accepted shapes.

    Returns
    -------
    The result of fizzbuzz for the given input.

    Examples
    --------
    See test_solution.py: the tests named test_fizzbuzz_* exercise fizzbuzz on typical and edge-case inputs.

    Notes
    -----
    fizzbuzz is a small, dependency-free helper kept in this module for the utilities that call it.
    It must not mutate its inputs. Keep the behaviour stable: other helpers in this module rely on it.
    """
    if n % 15 == 0:
        return "FizzBuzz"
    if n % 3 == 0:
        return "Fizz"
    if n % 5 == 0:
        return "Buzz"
    return str(n)


def celsius_to_fahrenheit(c):
    """Convert a temperature from Celsius to Fahrenheit.

    Parameters
    ----------
    c
        Input value `c` for celsius_to_fahrenheit; see the examples below for the accepted shapes.

    Returns
    -------
    The result of celsius_to_fahrenheit for the given input.

    Examples
    --------
    See test_solution.py: the tests named test_fahrenheit_* exercise celsius_to_fahrenheit on typical and edge-case inputs.

    Notes
    -----
    celsius_to_fahrenheit is a small, dependency-free helper kept in this module for the utilities that call it.
    It must not mutate its inputs. Keep the behaviour stable: other helpers in this module rely on it.
    """
    return c * 9 / 5 + 32


def clamp(x, lo, hi):
    """Limit x to the closed interval [lo, hi].

    Parameters
    ----------
    x
        Input value `x` for clamp; see the examples below for the accepted shapes.
    lo
        Input value `lo` for clamp; see the examples below for the accepted shapes.
    hi
        Input value `hi` for clamp; see the examples below for the accepted shapes.

    Returns
    -------
    The result of clamp for the given input.

    Examples
    --------
    See test_solution.py: the tests named test_clamp_* exercise clamp on typical and edge-case inputs.

    Notes
    -----
    clamp is a small, dependency-free helper kept in this module for the utilities that call it.
    It must not mutate its inputs. Keep the behaviour stable: other helpers in this module rely on it.
    """
    return max(lo, min(x, hi))


def days_in_month(year, month):
    """Return the number of days in the given month of the given year.

    Parameters
    ----------
    year
        Input value `year` for days_in_month; see the examples below for the accepted shapes.
    month
        Input value `month` for days_in_month; see the examples below for the accepted shapes.

    Returns
    -------
    The result of days_in_month for the given input.

    Examples
    --------
    See test_solution.py: the tests named test_leapyear_* exercise days_in_month on typical and edge-case inputs.

    Notes
    -----
    days_in_month is a small, dependency-free helper kept in this module for the utilities that call it.
    It must not mutate its inputs. Keep the behaviour stable: other helpers in this module rely on it.
    """
    if month == 2:
        leap = (year % 4 == 0 and year % 100 != 0) or year % 400 == 0
        return 29 if leap else 28
    if month in (4, 6, 9, 11):
        return 30
    return 31
