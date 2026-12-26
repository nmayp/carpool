import unittest

from ledger.money import format_cents, parse_amount


class Money(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_amount("1,234.50"), 123450)
        self.assertEqual(parse_amount("(12.00)"), -1200)
        self.assertEqual(parse_amount("$5"), 500)

    def test_format(self):
        self.assertEqual(format_cents(123450), "1,234.50")
        self.assertEqual(format_cents(-1200), "(12.00)")


if __name__ == "__main__":
    unittest.main()
