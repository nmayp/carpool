# These tests are auto-generated with test data from:
# File last updated on 2026-02-19

import unittest

from game_of_life import (
    tick,
)


class GameOfLifeTest(unittest.TestCase):

    def test_empty_matrix(self):
        matrix = []
        expected = []
        self.assertEqual(tick(matrix), expected)

    def test_live_cells_with_zero_live_neighbors_die(self):
        matrix = [
            [0, 0, 0],
            [0, 1, 0],
            [0, 0, 0],
        ]
        expected = [
            [0, 0, 0],
            [0, 0, 0],
            [0, 0, 0],
        ]
        self.assertEqual(tick(matrix), expected)


    def test_live_cells_with_two_live_neighbors_stay_alive(self):
        matrix = [
            [1, 0, 1],
            [1, 0, 1],
            [1, 0, 1],
        ]
        expected = [
            [0, 0, 0],
            [1, 0, 1],
            [0, 0, 0],
        ]
        self.assertEqual(tick(matrix), expected)

    def test_live_cells_with_three_live_neighbors_stay_alive(self):
        matrix = [
            [0, 1, 0],
            [1, 0, 0],
            [1, 1, 0],
        ]
        expected = [
            [0, 0, 0],
            [1, 0, 0],
            [1, 1, 0],
        ]
        self.assertEqual(tick(matrix), expected)


    def test_live_cells_with_four_or_more_neighbors_die(self):
        matrix = [
            [1, 1, 1],
            [1, 1, 1],
            [1, 1, 1],
        ]
        expected = [
            [1, 0, 1],
            [0, 0, 0],
            [1, 0, 1],
        ]
        self.assertEqual(tick(matrix), expected)

    def test_bigger_matrix(self):
        matrix = [
            [1, 1, 0, 1, 1, 0, 0, 0],
            [1, 0, 1, 1, 0, 0, 0, 0],
            [1, 1, 1, 0, 0, 1, 1, 1],
            [0, 0, 0, 0, 0, 1, 1, 0],
            [1, 0, 0, 0, 1, 1, 0, 0],
            [1, 1, 0, 0, 0, 1, 1, 1],
            [0, 0, 1, 0, 1, 0, 0, 1],
            [1, 0, 0, 0, 0, 0, 1, 1],
        ]
        expected = [
            [1, 1, 0, 1, 1, 0, 0, 0],
            [0, 0, 0, 0, 0, 1, 1, 0],
            [1, 0, 1, 1, 1, 1, 0, 1],
            [1, 0, 0, 0, 0, 0, 0, 1],
            [1, 1, 0, 0, 1, 0, 0, 1],
            [1, 1, 0, 1, 0, 0, 0, 1],
            [1, 0, 0, 0, 0, 0, 0, 0],
            [0, 0, 0, 0, 0, 0, 1, 1],
        ]
        self.assertEqual(tick(matrix), expected)
