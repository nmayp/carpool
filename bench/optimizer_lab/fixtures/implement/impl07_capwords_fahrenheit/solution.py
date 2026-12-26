"""Helpers to implement: capitalize_words, celsius_to_fahrenheit, median, roman_to_int, normalize_whitespace (generated fixture module).

Each function below has a docstring and a stub body; implement every one so that the tests in test_solution.py pass."""


import re
VALUES = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}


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
    raise NotImplementedError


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
    raise NotImplementedError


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
