# SPDX-License-Identifier: Apache-2.0
"""Reads the calls out of code in both forms that the encoder writes. Run `python3 tests/calls_test.py`."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import macho  # noqa: E402

RETURN = [0xF8408490, 0xD65F0200]


def short(distance):
    """A call of the place that many bytes from its `bl`."""
    return [0x10000070, macho.PUSH, 0x94000000 | distance // 4 & 0x3FFFFFF]


def long(distance):
    """The same with `--far-calls`: the last word's end is where the distance counts from."""
    return [0x100000D0, 0x98000091, 0x8B110211, macho.PUSH, 0xD63F0220, distance & 0xFFFFFFFF]


class Code:
    def __init__(self, **functions):
        self.words, self.functions = [], {}
        for name, words in functions.items():
            start = 4 * len(self.words)
            self.words += words
            self.functions[name] = (start, 4 * len(self.words))

    def word(self, at):
        return self.words[at // 4]

    function_at = macho.Image.function_at


class Calls(unittest.TestCase):
    def test_a_short_call_returns_after_its_branch(self):
        code = Code(f=short(16) + RETURN + [0], g=RETURN)  # bl at 8, g at 24
        self.assertEqual(macho.calls(code, "f"), [(8, "g")])

    def test_a_short_call_back_and_as_the_last_word(self):
        code = Code(g=RETURN, f=short(-16))  # bl at 16, g at 0
        self.assertEqual(macho.calls(code, "f"), [(16, "g")])

    def test_a_long_call_returns_after_its_distance(self):
        code = Code(f=long(8) + RETURN, g=RETURN)  # the distance at 20, counted from 24, g at 32
        self.assertEqual(macho.calls(code, "f"), [(20, "g")])
        code = Code(g=RETURN, f=long(-32))
        self.assertEqual(macho.calls(code, "f"), [(28, "g")])

    def test_a_branch_that_nothing_was_pushed_for_is_no_call(self):
        code = Code(f=[macho.PROLOGUE, 0x94000002, 0], g=RETURN)
        self.assertEqual(macho.calls(code, "f"), [])


if __name__ == "__main__":
    unittest.main()
