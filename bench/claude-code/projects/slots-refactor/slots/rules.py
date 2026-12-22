from .clock import minutes


class Rules:
    """Opening hours and the longest booking allowed, in minutes."""

    def __init__(self, opens="08:00", closes="18:00", longest=120):
        self.opens, self.closes, self.longest = minutes(opens), minutes(closes), longest

    def check(self, start, end):
        if start < self.opens or end > self.closes:
            raise ValueError("outside opening hours")
        if end - start > self.longest:
            raise ValueError(f"longer than {self.longest} minutes")
