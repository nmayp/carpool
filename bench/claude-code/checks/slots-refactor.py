import dataclasses
from slots.rules import Rules
from slots.calendar import Calendar
check("Rules dataclass", lambda: dataclasses.is_dataclass(Rules) and
      [f.name for f in dataclasses.fields(Rules)] == ["opens", "closes", "longest"])
check("Rules fields", lambda: Rules(480, 1080, 120).opens == 480 and Rules.parse() == Rules(480, 1080, 120)
      and Rules.parse("09:00", "17:30", 60) == Rules(540, 1050, 60))
def frozen():
    try:
        Rules(480, 1080, 120).opens = 1
    except dataclasses.FrozenInstanceError:
        return True
    return False
check("Rules frozen", frozen)
def behaviour():
    r = Rules.parse(); r.check(480, 600)
    for a, b in ((470, 500), (1000, 1090), (480, 601)):
        try:
            r.check(a, b); return False
        except ValueError:
            pass
    return True
check("check unchanged", behaviour)
check("gaps", lambda: hasattr(Calendar, "gaps") and not hasattr(Calendar, "free"))
check("no old name", lambda: not any(".free(" in f.read_text() or "def free" in f.read_text() for f in P.rglob("*.py")))
check("cli output", lambda: run("-m", "slots", "data/day.txt", "A", "B").stdout.strip() ==
      "A: 08:00-09:00, 11:30-16:00, 17:00-18:00\nB: 09:15-13:00, 14:00-18:00")
check("visible tests", visible_tests)
check("outside untouched", outside_untouched)
finish("slots-refactor")
