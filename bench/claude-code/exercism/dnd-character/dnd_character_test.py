# These tests are auto-generated with test data from:
# File last updated on 2023-12-27

import unittest

from dnd_character import (
    Character,
    modifier,
)


class DndCharacterTest(unittest.TestCase):
    def test_ability_modifier_for_score_3_is_n4(self):
        self.assertEqual(modifier(3), -4)

    def test_ability_modifier_for_score_4_is_n3(self):
        self.assertEqual(modifier(4), -3)


    def test_ability_modifier_for_score_6_is_n2(self):
        self.assertEqual(modifier(6), -2)

    def test_ability_modifier_for_score_7_is_n2(self):
        self.assertEqual(modifier(7), -2)


    def test_ability_modifier_for_score_9_is_n1(self):
        self.assertEqual(modifier(9), -1)

    def test_ability_modifier_for_score_10_is_0(self):
        self.assertEqual(modifier(10), 0)


    def test_ability_modifier_for_score_12_is_1(self):
        self.assertEqual(modifier(12), 1)

    def test_ability_modifier_for_score_13_is_1(self):
        self.assertEqual(modifier(13), 1)


    def test_ability_modifier_for_score_15_is_2(self):
        self.assertEqual(modifier(15), 2)

    def test_ability_modifier_for_score_16_is_3(self):
        self.assertEqual(modifier(16), 3)


    def test_ability_modifier_for_score_18_is_4(self):
        self.assertEqual(modifier(18), 4)

    def test_random_ability_is_within_range(self):
        score = Character().ability()
        self.assertIs(score >= 3 and score <= 18, True)


    def test_each_ability_is_only_calculated_once(self):
        Char = Character()
        self.assertIs(Char.strength == Char.strength, True)
        self.assertIs(Char.dexterity == Char.dexterity, True)
        self.assertIs(Char.constitution == Char.constitution, True)
        self.assertIs(Char.intelligence == Char.intelligence, True)
        self.assertIs(Char.wisdom == Char.wisdom, True)
        self.assertIs(Char.charisma == Char.charisma, True)
