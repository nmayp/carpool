"""Utility helpers for the dedupe feature and its neighbours (generated fixture module).

Each function is self-contained and documented; the tests in test_solution.py cover all of them."""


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


def factorial(n):
    """Return n factorial for a non-negative integer n.

    Parameters
    ----------
    n
        Input value `n` for factorial; see the examples below for the accepted shapes.

    Returns
    -------
    The result of factorial for the given input.

    Examples
    --------
    See test_solution.py: the tests named test_factorial_* exercise factorial on typical and edge-case inputs.

    Notes
    -----
    factorial is a small, dependency-free helper kept in this module for the utilities that call it.
    It must not mutate its inputs. Keep the behaviour stable: other helpers in this module rely on it.
    """
    result = 1
    for k in range(2, n + 1):
        result *= k
    return result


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


def safe_div(a, b):
    """Divide a by b, returning None when b is zero.

    Parameters
    ----------
    a
        Input value `a` for safe_div; see the examples below for the accepted shapes.
    b
        Input value `b` for safe_div; see the examples below for the accepted shapes.

    Returns
    -------
    The result of safe_div for the given input.

    Examples
    --------
    See test_solution.py: the tests named test_safediv_* exercise safe_div on typical and edge-case inputs.

    Notes
    -----
    safe_div is a small, dependency-free helper kept in this module for the utilities that call it.
    It must not mutate its inputs. Keep the behaviour stable: other helpers in this module rely on it.
    """
    if b == 0:
        return None
    return a / b


def remove_duplicates(items):
    """Remove duplicates from items, keeping the first occurrence of each.

    Parameters
    ----------
    items
        Input value `items` for remove_duplicates; see the examples below for the accepted shapes.

    Returns
    -------
    The result of remove_duplicates for the given input.

    Examples
    --------
    See test_solution.py: the tests named test_dedupe_* exercise remove_duplicates on typical and edge-case inputs.

    Notes
    -----
    remove_duplicates is a small, dependency-free helper kept in this module for the utilities that call it.
    It must not mutate its inputs. Keep the behaviour stable: other helpers in this module rely on it.
    """
    return list(set(items))


def median(values):
    """Return the median of a non-empty list of numbers.

    Parameters
    ----------
    values
        Input value `values` for median; see the examples below for the accepted shapes.

    Returns
    -------
    The result of median for the given input.

    Examples
    --------
    See test_solution.py: the tests named test_median_* exercise median on typical and edge-case inputs.

    Notes
    -----
    median is a small, dependency-free helper kept in this module for the utilities that call it.
    It must not mutate its inputs. Keep the behaviour stable: other helpers in this module rely on it.
    """
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2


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
    return items[-k:] + items[:-k] if k else list(items)


def is_palindrome(text):
    """Return True if text reads the same backwards, ignoring case and spaces.

    Parameters
    ----------
    text
        Input value `text` for is_palindrome; see the examples below for the accepted shapes.

    Returns
    -------
    The result of is_palindrome for the given input.

    Examples
    --------
    See test_solution.py: the tests named test_palindrome_* exercise is_palindrome on typical and edge-case inputs.

    Notes
    -----
    is_palindrome is a small, dependency-free helper kept in this module for the utilities that call it.
    It must not mutate its inputs. Keep the behaviour stable: other helpers in this module rely on it.
    """
    cleaned = text.replace(" ", "").lower()
    return cleaned == cleaned[::-1]


def word_count(text):
    """Count the words in text, separated by any run of whitespace.

    Parameters
    ----------
    text
        Input value `text` for word_count; see the examples below for the accepted shapes.

    Returns
    -------
    The result of word_count for the given input.

    Examples
    --------
    See test_solution.py: the tests named test_wordcount_* exercise word_count on typical and edge-case inputs.

    Notes
    -----
    word_count is a small, dependency-free helper kept in this module for the utilities that call it.
    It must not mutate its inputs. Keep the behaviour stable: other helpers in this module rely on it.
    """
    return len(text.split())
