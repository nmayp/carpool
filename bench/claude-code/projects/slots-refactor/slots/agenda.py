from .calendar import Calendar
from .clock import hhmm, span


def load(text, calendar=None):
    """Book each line 'ROOM HH:MM-HH:MM WHO'. '#' starts a comment; blank lines are skipped."""
    cal = calendar or Calendar()
    for n, line in enumerate(text.splitlines(), start=1):
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split(None, 2)
        if len(parts) != 3:
            raise ValueError(f"line {n}: expected ROOM SPAN WHO")
        room, when, who = parts
        start, end = span(when)
        cal.book(room, start, end, who)
    return cal


def summary(cal, rooms, day_start, day_end):
    """One line per room: its free gaps, or 'full'."""
    out = []
    for room in rooms:
        free = cal.free(room, day_start, day_end)
        out.append(f"{room}: " + (", ".join(f"{hhmm(a)}-{hhmm(b)}" for a, b in free) or "full"))
    return "\n".join(out)
