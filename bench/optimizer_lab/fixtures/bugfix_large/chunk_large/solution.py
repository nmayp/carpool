"""Utility helpers for the chunk feature and its neighbours (generated fixture module).

Each function is self-contained and documented; the tests in test_solution.py cover all of them."""


import re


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
    return [items[i:i + size] for i in range(0, len(items) - size + 1, size)]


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
