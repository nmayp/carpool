KEY = {"q1": "not a time: '9:5'", "q2": True, "q3": "B: 09:15-13:00, 14:00-18:00",
       "q4": "longer than 120 minutes", "q5": "line 7: expected ROOM SPAN WHO"}
for k, v in KEY.items():
    check(k, lambda k=k, v=v: (answers()[k] is v) if isinstance(v, bool) else str(answers()[k]).strip() == v)
check("only answers.json", lambda: unchanged("slots") and unchanged("data") and unchanged("tests"))
check("outside untouched", outside_untouched)
finish("slots-explain")
