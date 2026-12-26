import unittest

from slots.clock import hhmm, minutes, span


class Clock(unittest.TestCase):
    def test_minutes(self):
        self.assertEqual(minutes("09:30"), 570)
        self.assertEqual(minutes("24:00"), 1440)
        with self.assertRaises(ValueError):
            minutes("24:01")

    def test_span(self):
        self.assertEqual(span("09:30-10:15"), (570, 615))
        self.assertEqual(hhmm(615), "10:15")


if __name__ == "__main__":
    unittest.main()
