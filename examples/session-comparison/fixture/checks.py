import unittest

from labels import label
from pages import page_count
from tags import parse_tags
from unique import unique


class Behavior(unittest.TestCase):
    def test_labels(self):
        self.assertEqual(label("  summer plans  "), "summer-plans")
        self.assertEqual(label("already-good"), "already-good")

    def test_pages(self):
        self.assertEqual(page_count(13, 5), 3)
        self.assertEqual(page_count(10, 5), 2)
        self.assertEqual(page_count(0, 5), 0)

    def test_tags(self):
        self.assertEqual(parse_tags("one, , two,,"), ["one", "two"])
        self.assertEqual(parse_tags(""), [])

    def test_unique(self):
        self.assertEqual(unique(["b", "a", "b", "c"]), ["b", "a", "c"])
        self.assertEqual(unique([]), [])
