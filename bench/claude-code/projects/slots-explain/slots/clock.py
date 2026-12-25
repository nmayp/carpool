import re

_HM = re.compile(r"^(\d{1,2}):(\d{2})$")


def minutes(text):
    """'09:30' -> 570. Hours 0-24 and minutes 0-59; '24:00' is the end of the day."""
    m = _HM.match(text.strip())
    if not m:
        raise ValueError(f"not a time: {text!r}")
    h, mi = int(m.group(1)), int(m.group(2))
    if h > 24 or mi > 59 or (h == 24 and mi):
        raise ValueError(f"not a time: {text!r}")
    return h * 60 + mi


def hhmm(total):
    return f"{total // 60:02d}:{total % 60:02d}"


def span(text):
    """'09:30-10:15' -> (570, 615). The end must be after the start."""
    start, sep, end = text.partition("-")
    if not sep:
        raise ValueError(f"not a span: {text!r}")
    a, b = minutes(start), minutes(end)
    if b <= a:
        raise ValueError(f"end before start: {text!r}")
    return a, b
