# -*- coding: utf-8 -*-
from collections import Counter
import unittest

from parallel_letter_frequency import calculate


class ParallelLetterFrequencyTest(unittest.TestCase):
    def test_one_letter(self):
        actual = calculate(['a'])
        expected = {'a': 1}
        self.assertDictEqual(actual, expected)

    def test_case_insensitivity(self):
        actual = calculate(['aA'])
        expected = {'a': 2}
        self.assertDictEqual(actual, expected)


    def test_punctuations(self):
        actual = calculate([r'[]\;,', './{}|', ':"<>?'])
        expected = {}
        self.assertDictEqual(actual, expected)

    def test_whitespaces(self):
        actual = calculate(['  ', '\t ', '\n\n'])
        expected = {}
        self.assertDictEqual(actual, expected)


    def test_multiline_text(self):
        text_input = "3 Quotes from Excerism Homepage:\n" + \
                     "\tOne moment you feel like you're\n" + \
                     "getting it. The next moment you're\n" + \
                     "stuck.\n" + \
                     "\tYou know what it’s like to be fluent.\n" + \
                     "Suddenly you’re feeling incompetent\n" + \
                     "and clumsy.\n" + \
                     "\tHaphazard, convoluted code is\n" + \
                     "infuriating, not to mention costly. That\n" + \
                     "slapdash explosion of complexity is an\n" + \
                     "expensive yak shave waiting to\n" + \
                     "happen."
        actual = calculate(text_input.split('\n'))
        expected = Counter([x for x in text_input.lower() if x.isalpha()])
        self.assertDictEqual(actual, expected)


if __name__ == '__main__':
    unittest.main()
