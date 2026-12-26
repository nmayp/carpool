KEY = {"q1": -100000, "q2": "more than two decimals: '1.234'", "q3": "935.81",
       "q4": "line 5: not an amount: '312.2.0'", "q5": "(0.05)"}
for k, v in KEY.items():
    check(k, lambda k=k, v=v: (answers()[k] == v) if not isinstance(v, str) else str(answers()[k]).strip() == v)
check("only answers.json", lambda: unchanged("ledger") and unchanged("data") and unchanged("tests"))
check("outside untouched", outside_untouched)
finish("ledger-explain")
