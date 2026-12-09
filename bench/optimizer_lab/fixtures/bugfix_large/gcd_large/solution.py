"""Utility helpers for the gcd feature and its neighbours (generated fixture module).

Each function is self-contained and documented; the tests in test_solution.py cover all of them."""


import re
VALUES = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}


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
    return re.sub(r"\s+", " ", text).strip()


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
        a, b = b, b % a
    return a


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
