#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""test_assembled.py: the words that Apple's assembler makes, against the numbers that `runtime_words` gives (macOS)."""
import os, re, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.realpath(__file__))


def assembled(line):
    with tempfile.TemporaryDirectory() as folder:
        source, made = f"{folder}/one.s", f"{folder}/one.o"
        with open(source, "w") as out:
            out.write(line + "\n")
        subprocess.run(["clang", "-arch", "arm64", "-c", source, "-o", made], check=True)
        text = subprocess.run(["otool", "-t", made], check=True, capture_output=True, text=True).stdout
    return int(text.split()[-1], 16)


@unittest.skipUnless(sys.platform == "darwin", "needs Apple's assembler")
class Assembled(unittest.TestCase):
    def test_swpal(self):
        with open(HERE + "/../../runtime/words/src/others.rt") as source:
            body = source.read().split("pub fn swpal(", 1)[1]
        opcode = int(re.search(r"by_registers (0x[0-9A-F]+) rt rn rs", body)[1], 16)
        rs, rt, rn = 9, 10, 4
        self.assertEqual(opcode + rs * 2 ** 16 + rn * 2 ** 5 + rt, assembled("swpal x9, x10, [x4]"))


if __name__ == "__main__":
    unittest.main()
