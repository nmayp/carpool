"""Helpers to implement: median, roman_to_int, normalize_whitespace, chunk, fizzbuzz (generated fixture module).

Each function below has a docstring and a stub body; implement every one so that the tests in test_solution.py pass."""


import re
VALUES = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}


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
    raise NotImplementedError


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
    raise NotImplementedError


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
    raise NotImplementedError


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
    raise NotImplementedError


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
    raise NotImplementedError
