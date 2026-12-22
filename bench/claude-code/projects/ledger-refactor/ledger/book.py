from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Entry:
    day: date
    account: str
    cents: int
    memo: str = ""


class Book:
    def __init__(self):
        self._entries = []

    def add(self, day, account, cents, memo=""):
        if not account:
            raise ValueError("account is required")
        self._entries.append(Entry(day, account, cents, memo))

    def entries(self, account=None):
        """The account's entries (all entries without one), oldest first."""
        rows = [e for e in self._entries if account is None or e.account == account]
        return sorted(rows, key=lambda e: e.day)

    def balance(self, account, upto=None):
        """Sum of the account's entries up to and including the day `upto`."""
        return sum(e.cents for e in self.entries(account) if upto is None or e.day <= upto)

    def accounts(self):
        return sorted({e.account for e in self._entries})
