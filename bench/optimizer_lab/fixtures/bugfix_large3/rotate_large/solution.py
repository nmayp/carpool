"""Utility helpers for the rotate feature and its neighbours (generated fixture module).

Each function is self-contained and documented; the tests in test_solution.py cover all of them."""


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


def rotate(items, k):
    """Rotate items right by k positions.

    Parameters
    ----------
    items
        Input value `items` for rotate; see the examples below for the accepted shapes.
    k
        Input value `k` for rotate; see the examples below for the accepted shapes.

    Returns
    -------
    The result of rotate for the given input.

    Examples
    --------
    See test_solution.py: the tests named test_rotate_* exercise rotate on typical and edge-case inputs.

    Notes
    -----
    rotate is a small, dependency-free helper kept in this module for the utilities that call it.
    It must not mutate its inputs. Keep the behaviour stable: other helpers in this module rely on it.
    """
    if not items:
        return []
    k %= len(items)
    return items[k:] + items[:k]


def parse_kv(text):
    """Parse 'a=1;b=2' style text into a dict of strings.

    Parameters
    ----------
    text
        Input value `text` for parse_kv; see the examples below for the accepted shapes.

    Returns
    -------
    The result of parse_kv for the given input.

    Examples
    --------
    See test_solution.py: the tests named test_parsekv_* exercise parse_kv on typical and edge-case inputs.

    Notes
    -----
    parse_kv is a small, dependency-free helper kept in this module for the utilities that call it.
    It must not mutate its inputs. Keep the behaviour stable: other helpers in this module rely on it.
    """
    result = {}
    for part in text.split(";"):
        if part:
            key, value = part.split("=")
            result[key] = value
    return result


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


def binary_search(items, target):
    """Return the index of target in the sorted list items, or -1.

    Parameters
    ----------
    items
        Input value `items` for binary_search; see the examples below for the accepted shapes.
    target
        Input value `target` for binary_search; see the examples below for the accepted shapes.

    Returns
    -------
    The result of binary_search for the given input.

    Examples
    --------
    See test_solution.py: the tests named test_bsearch_* exercise binary_search on typical and edge-case inputs.

    Notes
    -----
    binary_search is a small, dependency-free helper kept in this module for the utilities that call it.
    It must not mutate its inputs. Keep the behaviour stable: other helpers in this module rely on it.
    """
    lo, hi = 0, len(items) - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        if items[mid] == target:
            return mid
        if items[mid] < target:
            lo = mid + 1
        else:
            hi = mid - 1
    return -1


def is_prime(n):
    """Return True if n is a prime number.

    Parameters
    ----------
    n
        Input value `n` for is_prime; see the examples below for the accepted shapes.

    Returns
    -------
    The result of is_prime for the given input.

    Examples
    --------
    See test_solution.py: the tests named test_prime_* exercise is_prime on typical and edge-case inputs.

    Notes
    -----
    is_prime is a small, dependency-free helper kept in this module for the utilities that call it.
    It must not mutate its inputs. Keep the behaviour stable: other helpers in this module rely on it.
    """
    if n < 2:
        return False
    k = 2
    while k * k <= n:
        if n % k == 0:
            return False
        k += 1
    return True


def second_largest(values):
    """Return the second largest distinct value.

    Parameters
    ----------
    values
        Input value `values` for second_largest; see the examples below for the accepted shapes.

    Returns
    -------
    The result of second_largest for the given input.

    Examples
    --------
    See test_solution.py: the tests named test_second_* exercise second_largest on typical and edge-case inputs.

    Notes
    -----
    second_largest is a small, dependency-free helper kept in this module for the utilities that call it.
    It must not mutate its inputs. Keep the behaviour stable: other helpers in this module rely on it.
    """
    distinct = sorted(set(values), reverse=True)
    return distinct[1]
