"""Tie a results page to the script that recomputes it. Standard library only, Python 3.9 or later.

A check prints each figure the way its page does and calls want(text): if the text is not on the page, the page and
the data disagree. Every other figure on a strict page must be declared: an input (a model, a price, a rule's
threshold, another test's result) with given(), or a result the saved data cannot recompute with unchecked(), which
is printed with its reason. A figure on a strict page that is none of these fails the check. A figure is a percent,
a dollar amount, a decimal, or a count such as "9 of 10" or "154 / 155".
"""
import re
from pathlib import Path

FIGURE = re.compile(r"[−-]?\$?\d[\d,]*(?:\.\d+)?%|[−-]?\$\d[\d,]*(?:\.\d+)?|(?<![\w.$])\d+\.\d+(?![\w.])"
                    r"|\b\d+ (?:of|/) \d+\b")


class Page:
    def __init__(self, path, strict=True):
        self.path = Path(path)
        root = Path(__file__).resolve().parents[1]
        self.name = str(self.path.resolve().relative_to(root)) if root in self.path.resolve().parents else self.path.name
        self.text = self.path.read_text(encoding="utf-8")
        self.strict = strict
        self.checked, self.inputs, self.open = [], [], []
        self.missing, self.notes = [], []

    def _spans(self, text):
        return [(m.start(), m.start() + len(text)) for m in re.finditer(re.escape(text), self.text)]

    def want(self, text):
        """A recomputed figure, printed as the page prints it."""
        at = self._spans(text)
        self.checked += at
        if not at:
            self.missing.append(text)
        return bool(at)

    def given(self, text):
        """A figure that is an input here, not a result of this test."""
        at = self._spans(text)
        self.inputs += at
        if not at:
            self.missing.append(text)

    def unchecked(self, text, why):
        """A result on the page that the saved data cannot recompute."""
        at = self._spans(text)
        self.open += at
        if not at:
            self.missing.append(text)
        self.notes.append(f"{text!r}: {why}")

    def uncovered(self):
        spans = self.checked + self.inputs + self.open
        out = []
        for m in FIGURE.finditer(self.text):
            if not any(a <= m.start() and m.end() <= b for a, b in spans):
                out.append(f"line {self.text.count(chr(10), 0, m.start()) + 1}: {m.group()}")
        return out

    def report(self):
        """Print what was checked; return the problems."""
        bad = [f"{self.name} does not say: {t!r}" for t in self.missing]
        left = self.uncovered() if self.strict else []
        bad += [f"{self.name}, a figure no check covers, {x}" for x in left]
        n = len({a for a, _ in self.checked})
        print(f"{self.name}: {n} recomputed figures found on the page" + ("" if not self.missing else f", {len(self.missing)} missing")
              + (f"; every other figure declared ({len(self.inputs)} inputs, {len(self.open)} not checked)" if self.strict and not left else ""))
        for note in self.notes:
            print(f"  not checked, {note}")
        return bad
