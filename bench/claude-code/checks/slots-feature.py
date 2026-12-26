from slots.calendar import Calendar, Clash, Booking
from slots.rules import Rules
from slots.clock import minutes as m
def cal(rules=None):
    c = Calendar(rules); c.book("A", m("09:00"), m("10:00"), "Ada"); c.book("A", m("11:00"), m("12:00"), "Bob")
    return c
def basic():
    c = cal(); b = c.move("A", m("09:00"), m("09:30"))
    return (b == Booking("A", m("09:30"), m("10:30"), "Ada") and
            [(x.start, x.who) for x in c.bookings("A")] == [(m("09:30"), "Ada"), (m("11:00"), "Bob")])
check("move keeps length and person", basic)
def own():
    c = cal(); c.move("A", m("09:00"), m("08:30")); return c.bookings("A")[0].start == m("08:30")
check("may overlap its own old time", own)
def clash():
    c = cal(); before = c.bookings("A")
    try:
        c.move("A", m("09:00"), m("10:30")); return False
    except Clash:
        return c.bookings("A") == before
check("clash leaves calendar unchanged", clash)
def rules():
    c = cal(Rules()); before = c.bookings("A")
    try:
        c.move("A", m("09:00"), m("17:30")); return False
    except ValueError:
        return c.bookings("A") == before
check("rules apply and failure leaves calendar unchanged", rules)
def missing():
    try:
        cal().move("A", m("09:15"), m("13:00")); return False
    except KeyError:
        return True
check("missing booking raises KeyError", missing)
def find():
    c = cal(); c.book("B", m("09:00"), m("10:00"), "Ada"); c.book("C", m("08:00"), m("08:30"), "Ada")
    return [(b.room, b.start) for b in c.find("Ada")] == [("C", m("08:00")), ("A", m("09:00")), ("B", m("09:00"))] and c.find("Zed") == []
check("find", find)
check("visible tests", visible_tests)
check("outside untouched", outside_untouched)
finish("slots-feature")
