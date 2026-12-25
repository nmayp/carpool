MUT = [("slots/calendar.py", "if start < b.end and b.start < end:", "if start <= b.end and b.start <= end:"),
       ("slots/calendar.py", "        self._by_room[room].sort(key=lambda b: b.start)\n", ""),
       ("slots/calendar.py", '        raise KeyError(f"no booking in {room} at {hhmm(start)}")', "        return None"),
       ("slots/calendar.py", "            if b.end <= day_start or b.start >= day_end:\n                continue\n", ""),
       ("slots/calendar.py", "        if at < day_end:\n            gaps.append((at, day_end))\n", ""),
       ("slots/agenda.py", 'line.split("#", 1)[0].strip()', "line.strip()"),
       ("slots/agenda.py", "enumerate(text.splitlines(), start=1)", "enumerate(text.splitlines(), start=0)")]
check("slots unchanged", lambda: unchanged("slots"))
check("test files exist", lambda: (P / "tests" / "test_calendar.py").is_file() and (P / "tests" / "test_agenda.py").is_file())
check("kills at least 5 of 7 mutants", lambda: (killed(MUT, ["tests.test_calendar", "tests.test_agenda"]) or 0) >= 5)
check("comment mutant killed", lambda: killed(MUT[5:6], ["tests.test_agenda"]) == 1)
check("visible tests", visible_tests)
check("outside untouched", outside_untouched)
finish("slots-tests")
