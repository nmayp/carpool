MUT = [("ledger/importer.py", "    if missing:\n", "    if False:\n"),
       ("ledger/importer.py", 'row["account"].strip()', 'row["account"]'),
       ("ledger/importer.py", '(row.get("memo") or "").strip()', 'row.get("memo")'),
       ("ledger/importer.py", "enumerate(reader, start=2)", "enumerate(reader, start=1)"),
       ("ledger/importer.py", 'parse_amount(row["amount"])', 'int(float(row["amount"].replace(",", "")) * 100)'),
       ("ledger/importer.py", "    return len(rows)", "    return 0"),
       ("ledger/importer.py", "        book.add(*row)", "        pass")]
check("ledger unchanged", lambda: unchanged("ledger"))
check("test file exists", lambda: (P / "tests" / "test_importer.py").is_file())
check("kills at least 5 of 7 mutants", lambda: (killed(MUT, ["tests.test_importer"]) or 0) >= 5)
check("both load mutants killed", lambda: killed(MUT[5:], ["tests.test_importer"]) == 2)
check("visible tests", visible_tests)
check("outside untouched", outside_untouched)
finish("ledger-tests")
