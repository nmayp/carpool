"""Amounts are integer cents."""
import re

_AMOUNT = re.compile(r"^\(?-?\$?[\d,]*\.?\d*\)?$")


def parse_amount(text):
    """'1,234.50' -> 123450; '(12.00)' and '-12' -> negative; '$5' -> 500."""
    s = text.strip()
    if not s or not _AMOUNT.match(s):
        raise ValueError(f"not an amount: {text!r}")
    negative = (s.startswith("(") and s.endswith(")")) or s.lstrip("(").startswith("-")
    s = s.strip("()").lstrip("-").lstrip("$").replace(",", "")
    if s.count(".") > 1 or s in ("", "."):
        raise ValueError(f"not an amount: {text!r}")
    whole, _, frac = s.partition(".")
    if len(frac) > 2:
        raise ValueError(f"more than two decimals: {text!r}")
    cents = int(whole or "0") * 100 + int((frac + "00")[:2])
    return -cents if negative else cents


def format_cents(cents):
    """123450 -> '1,234.50'; -1200 -> '(12.00)'."""
    whole, frac = divmod(abs(cents), 100)
    text = f"{whole:,}.{frac:02d}"
    return f"({text})" if cents < 0 else text
