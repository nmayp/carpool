"""Tie a results page to the script that recomputes it. Standard library only, Python 3.9 or later.

A check prints each figure the way its page does and calls want(text): if the text is not on the page, the page and
the data disagree. Every other figure on a strict page must be declared: an input (a model, a price, a rule's
threshold, another test's result) with given(), or a result the saved data cannot recompute with unchecked(), which
is printed with its reason. A figure on a strict page that is none of these fails the check. A figure is a percent,
a dollar amount, a decimal, a count such as "9 of 10" or "154 / 155", or any other number written in digits outside
code, links, dates, commit ids and names such as "step 2"."""
import re
from pathlib import Path

FIGURE = re.compile(r"[−-]?\$?\d[\d,]*(?:\.\d+)?%|[−-]?\$\d[\d,]*(?:\.\d+)?|(?<![\w.$])\d+\.\d+(?![\w.])"
                    r"|\b\d+ (?:of|/) \d+\b"
                    # a size such as 25.7k, 600k or 1M
                    r"|(?<![\w.$/#:,+−-])\d+(?:\.\d+)?[kM](?![\w%/:–-]|[.,]\d)"
                    # a range of whole numbers, such as 2-3 or 7–14 (not part of a word, a version or a name)
                    r"|(?<![\w.$/#:,+−-])\d+[-–]\d+(?![\w%/:–-]|[.,]\d)"
                    # a whole number: a count, a size or a rate, written alone (not part of a word, a version, a time
                    # such as 4:30, or a figure above); a comma or a full stop after it ends a clause
                    r"|(?<![\w.$/#:+−-])\d{1,3}(?:,\d{3})+(?![\w%/:–-]|[.,]\d)|(?<![\w.$/#:,+−–-])\d+(?![\w%/:–-]|[.,]\d)")
# Not figures: code (commands and file names), link targets, dates, commit ids, names such as "step 2", "chat 36" or
# "Deviation 1", an exit status, and the number of an item in a numbered list.
_NOT = re.compile(r"```.*?```|`[^`\n]*`|\]\([^)]*\)|\b\d{4}-\d{2}-\d{2}\b|\b(?=[0-9a-f]*[a-f])(?=[0-9a-f]*\d)[0-9a-f]{7,40}\b"
                  r"|\b(?:[Ss]teps? \d+(?: and \d+)?|chat \d+|Deviation \d+|exits? [01])\b"
                  r"|^[ \t]*\d+\.(?= )", re.S | re.M)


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
        masked = _NOT.sub(lambda m: " " * len(m.group()), self.text)
        for m in FIGURE.finditer(masked):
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
