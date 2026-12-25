# These tests are auto-generated with test data from:
# File last updated on 2024-03-05

import unittest

from change import (
    find_fewest_coins,
)


class ChangeTest(unittest.TestCase):
    def test_change_for_1_cent(self):
        self.assertEqual(find_fewest_coins([1, 5, 10, 25], 1), [1])

    def test_single_coin_change(self):
        self.assertEqual(find_fewest_coins([1, 5, 10, 25, 100], 25), [25])


    def test_change_with_lilliputian_coins(self):
        self.assertEqual(find_fewest_coins([1, 4, 15, 20, 50], 23), [4, 4, 15])

    def test_change_with_lower_elbonia_coins(self):
        self.assertEqual(find_fewest_coins([1, 5, 10, 21, 25], 63), [21, 21, 21])


    def test_possible_change_without_unit_coins_available(self):
        self.assertEqual(find_fewest_coins([2, 5, 10, 20, 50], 21), [2, 2, 2, 5, 10])

    def test_another_possible_change_without_unit_coins_available(self):
        self.assertEqual(find_fewest_coins([4, 5], 27), [4, 4, 4, 5, 5, 5])


    def test_no_coins_make_0_change(self):
        self.assertEqual(find_fewest_coins([1, 5, 10, 21, 25], 0), [])

    def test_error_testing_for_change_smaller_than_the_smallest_of_coins(self):
        with self.assertRaises(ValueError) as err:
            find_fewest_coins([5, 10], 3)
        self.assertEqual(type(err.exception), ValueError)
        self.assertEqual(err.exception.args[0], "can't make target with given coins")


    def test_cannot_find_negative_change_values(self):
        with self.assertRaises(ValueError) as err:
            find_fewest_coins([1, 2, 5], -5)
        self.assertEqual(type(err.exception), ValueError)
        self.assertEqual(err.exception.args[0], "target can't be negative")
