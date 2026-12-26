from dataclasses import dataclass

from .clock import hhmm


@dataclass(frozen=True)
class Booking:
    room: str
    start: int
    end: int
    who: str


class Clash(ValueError):
    pass


class Calendar:
    def __init__(self, rules=None):
        self.rules = rules
        self._by_room = {}

    def book(self, room, start, end, who):
        """Book [start, end) in the room; a booking that overlaps another raises Clash."""
        if self.rules:
            self.rules.check(start, end)
        for b in self._by_room.get(room, []):
            if start <= b.end and b.start <= end:
                raise Clash(f"{room} is taken {hhmm(b.start)}-{hhmm(b.end)} by {b.who}")
        booking = Booking(room, start, end, who)
        self._by_room.setdefault(room, []).append(booking)
        self._by_room[room].sort(key=lambda b: b.start)
        return booking

    def cancel(self, room, start):
        rows = self._by_room.get(room, [])
        for i, b in enumerate(rows):
            if b.start == start:
                return rows.pop(i)
        raise KeyError(f"no booking in {room} at {hhmm(start)}")

    def bookings(self, room):
        return list(self._by_room.get(room, []))

    def free(self, room, day_start, day_end):
        """The gaps between the room's bookings inside [day_start, day_end), as (start, end) pairs."""
        gaps, at = [], day_start
        for b in self._by_room.get(room, []):
            if b.end <= day_start or b.start >= day_end:
                continue
            if b.start >= at:
                gaps.append((at, b.start))
            at = max(at, b.end)
        if at < day_end:
            gaps.append((at, day_end))
        return gaps
