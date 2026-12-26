"""Utility helpers for the spaces feature and its neighbours (generated fixture module).

Each function is self-contained and documented; the tests in test_solution.py cover all of them."""


import re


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
    return list(dict.fromkeys(items))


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


def normalize_whitespace(text):
    """Collapse runs of whitespace to one space and strip both ends.

    Parameters
    ----------
    text
        Input value `text` for normalize_whitespace; see the examples below for the accepted shapes.

    Returns
    -------
    The result of normalize_whitespace for the given input.

    Examples
    --------
    See test_solution.py: the tests named test_spaces_* exercise normalize_whitespace on typical and edge-case inputs.

    Notes
    -----
    normalize_whitespace is a small, dependency-free helper kept in this module for the utilities that call it.
    It must not mutate its inputs. Keep the behaviour stable: other helpers in this module rely on it.
    """
    return re.sub(r"\s+", " ", text)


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
    for v in values:
        total += v
        out.append(total)
    return out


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


def flatten(items):
    """Flatten arbitrarily nested lists into one flat list.

    Parameters
    ----------
    items
        Input value `items` for flatten; see the examples below for the accepted shapes.

    Returns
    -------
    The result of flatten for the given input.

    Examples
    --------
    See test_solution.py: the tests named test_flatten_* exercise flatten on typical and edge-case inputs.

    Notes
    -----
    flatten is a small, dependency-free helper kept in this module for the utilities that call it.
    It must not mutate its inputs. Keep the behaviour stable: other helpers in this module rely on it.
    """
    out = []
    for item in items:
        if isinstance(item, list):
            out.extend(flatten(item))
        else:
            out.append(item)
    return out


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
