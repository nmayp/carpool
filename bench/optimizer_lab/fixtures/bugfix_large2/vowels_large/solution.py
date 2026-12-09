"""Utility helpers for the vowels feature and its neighbours (generated fixture module).

Each function is self-contained and documented; the tests in test_solution.py cover all of them."""


VALUES = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}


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
    return sum(1 for ch in text.lower() if ch in "aeio")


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
