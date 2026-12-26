"""Utility helpers for the second feature and its neighbours (generated fixture module).

Each function is self-contained and documented; the tests in test_solution.py cover all of them."""


VALUES = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}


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


def capitalize_words(text):
    """Capitalize every word of text.

    Parameters
    ----------
    text
        Input value `text` for capitalize_words; see the examples below for the accepted shapes.

    Returns
    -------
    The result of capitalize_words for the given input.

    Examples
    --------
    See test_solution.py: the tests named test_capwords_* exercise capitalize_words on typical and edge-case inputs.

    Notes
    -----
    capitalize_words is a small, dependency-free helper kept in this module for the utilities that call it.
    It must not mutate its inputs. Keep the behaviour stable: other helpers in this module rely on it.
    """
    return " ".join(word.capitalize() for word in text.split(" "))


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
    ordered = sorted(values, reverse=True)
    return ordered[1]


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
