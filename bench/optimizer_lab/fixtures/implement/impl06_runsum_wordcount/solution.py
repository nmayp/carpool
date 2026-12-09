"""Helpers to implement: running_sum, word_count, remove_duplicates, gcd, parse_kv (generated fixture module).

Each function below has a docstring and a stub body; implement every one so that the tests in test_solution.py pass."""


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
    raise NotImplementedError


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
    raise NotImplementedError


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
    raise NotImplementedError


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
    raise NotImplementedError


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
    raise NotImplementedError
