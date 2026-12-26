"""Utility helpers for the flatten feature and its neighbours (generated fixture module).

Each function is self-contained and documented; the tests in test_solution.py cover all of them."""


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
            out.extend(item)
        else:
            out.append(item)
    return out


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


def days_in_month(year, month):
    """Return the number of days in the given month of the given year.

    Parameters
    ----------
    year
        Input value `year` for days_in_month; see the examples below for the accepted shapes.
    month
        Input value `month` for days_in_month; see the examples below for the accepted shapes.

    Returns
    -------
    The result of days_in_month for the given input.

    Examples
    --------
    See test_solution.py: the tests named test_leapyear_* exercise days_in_month on typical and edge-case inputs.

    Notes
    -----
    days_in_month is a small, dependency-free helper kept in this module for the utilities that call it.
    It must not mutate its inputs. Keep the behaviour stable: other helpers in this module rely on it.
    """
    if month == 2:
        leap = (year % 4 == 0 and year % 100 != 0) or year % 400 == 0
        return 29 if leap else 28
    if month in (4, 6, 9, 11):
        return 30
    return 31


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
