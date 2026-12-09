"""Helpers to implement: normalize_whitespace, chunk, fizzbuzz, merge_sorted, rotate (generated fixture module).

Each function below has a docstring and a stub body; implement every one so that the tests in test_solution.py pass."""


import re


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
    raise NotImplementedError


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
    raise NotImplementedError
