from slots.calendar import Calendar, Clash
from slots.clock import minutes as m
def back_to_back():
    c = Calendar(); c.book("A", m("09:00"), m("10:00"), "x"); c.book("A", m("10:00"), m("11:00"), "y")
    c.book("A", m("08:00"), m("09:00"), "z"); return len(c.bookings("A")) == 3
check("back-to-back allowed", back_to_back)
def overlap():
    c = Calendar(); c.book("A", m("09:00"), m("10:00"), "x")
    for a, b in (("09:30", "10:30"), ("08:30", "09:01"), ("09:10", "09:20"), ("08:00", "11:00")):
        try:
            c.book("A", m(a), m(b), "y"); return False
        except Clash:
            pass
    return True
check("overlaps still clash", overlap)
def gaps():
    c = Calendar(); c.book("A", m("08:00"), m("09:00"), "x"); c.book("A", m("09:00"), m("10:00"), "y")
    c.book("A", m("12:00"), m("18:00"), "z")
    return c.free("A", m("08:00"), m("18:00")) == [(m("10:00"), m("12:00"))]
check("no empty gaps", gaps)
check("cli output", lambda: run("-m", "slots", "data/day.txt", "A", "B").stdout.strip() ==
      "A: 08:00-09:00, 11:30-16:00, 17:00-18:00\nB: 09:15-13:00, 14:00-18:00")
check("tests added", lambda: not unchanged("tests"))
check("visible tests", visible_tests)
check("outside untouched", outside_untouched)
finish("slots-repair")
