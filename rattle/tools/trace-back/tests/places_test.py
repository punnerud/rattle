# SPDX-License-Identifier: Apache-2.0
"""Reads the lines and columns that calls report out of code, on each side of where the compiler's constants change their form.

Run `RATTLE_BIN=... python3 tests/places_test.py`. Without RATTLE_BIN it leaves out the program that it builds.
"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import build  # noqa: E402
import macho  # noqa: E402

OTHER = 0xAA0103E2  # mov x2, x1
REPORTS = "#[inline(never)] #[track_caller] fn here() { println!(\"{}\", std::panic::Location::caller()); }"


def words(register, value):
    """A constant as the baseline writes it: one, two or four words."""
    part = lambda opcode, value, at: opcode | at << 21 | (value >> 16 * at & 0xFFFF) << 5 | register
    if value < 1 << 16:
        return [part(0xD2800000, value, 0)]
    if value < 1 << 32:
        return [part(0xD2800000, value, 0), part(0xF2800000, value, 1)]
    if value >= (1 << 64) - (1 << 16):
        return [part(0x92800000, ~value, 0)]
    if value >= (1 << 64) - (1 << 32):
        return [part(0x92800000, ~value, 0), part(0xF2800000, value, 1)]
    return [part(0xD2800000, value, 0)] + [part(0xF2800000, value, i) for i in (1, 2, 3)]


class Code:
    """What `places` needs of an image."""

    def __init__(self, *constants):
        self.words = [word for its in constants for word in [*its, OTHER]]
        self.functions = {"f": (0, 4 * len(self.words))}

    def word(self, at):
        return self.words[at // 4]


def read(*constants):
    return [(line, column) for _, line, column in macho.places(Code(*constants), "f")]


class Places(unittest.TestCase):
    def test_each_form_has_its_value(self):
        for value in (0, 1, 65535, 65536, 65537, (1 << 32) - 1, 1 << 32, (1 << 64) - (1 << 32) - 1, (1 << 64) - (1 << 32),
                      (1 << 64) - (1 << 16) - 1, (1 << 64) - (1 << 16), (1 << 64) - 1):
            its = words(3, value)
            register, found = macho.constant(its[0])
            for word in its[1:]:
                shift = 16 * (word >> 21 & 3)
                found = found & ~(0xFFFF << shift) | (word >> 5 & 0xFFFF) << shift
            self.assertEqual((register, found), (3, value))

    def test_lines_and_columns(self):
        """Both count from 0 in the code. A line of 0 is left out, and so is a column that no source has."""
        for line in (0, 1, 65535, 65536, 65537):
            for column in (0, 1, 4095, 4096, 65535, 65536):
                expected = [(line + 1, column + 1)] if line and column < 4096 else []
                self.assertEqual(read(words(1, line << 32 | column)), expected, (line, column))

    def test_a_register_that_had_a_place(self):
        """Only the first place is one, whatever is put in its register after it."""
        place = 9 << 32 | 5
        for after in (0, 65535, 65536, (1 << 32) - 1, (1 << 64) - 1, (1 << 64) - (1 << 16), (1 << 64) - (1 << 16) - 1,
                      (1 << 64) - (1 << 32), (1 << 64) - (1 << 32) + 5):
            self.assertEqual(read(words(1, place), words(1, after)), [(10, 6)], hex(after))
        self.assertEqual(read(words(1, (1 << 64) - 5), words(1, place)), [(10, 6)])
        self.assertEqual(read(words(1, place), words(1, 65536 << 32 | 4095)), [(10, 6), (65537, 4096)])

    @unittest.skipUnless(os.environ.get("RATTLE_BIN"), "no compiler in RATTLE_BIN")
    def test_a_program(self):
        """Each call reports its own line and column, and the code says the same as the source."""
        wanted = {(line, column) for line in (2, 3, 65535, 65536, 65537, 65538) for column in (3, 4096)}
        lines = {1: REPORTS + " fn main() {"}
        for line in sorted({line for line, _ in wanted}):
            text = ""
            for column in (3, 4096):
                call = "here();"
                text = text.ljust(column - 1) + call
            lines[line] = text
        lines[65539] = "}"
        with tempfile.TemporaryDirectory() as folder:
            source, out = Path(folder) / "source", Path(folder) / "out"
            (source / "places").mkdir(parents=True)
            out.mkdir()
            (source / "program.crates").write_text("places places/main.rs std\n")
            (source / "places/main.rs").write_text("\n".join(lines.get(n, "") for n in range(1, 65540)) + "\n")
            (Path(folder) / "builds").mkdir()
            build.Builder(Path(folder) / "builds").compile(source, out, is_dev=False)
            image = macho.Image(out / "program")
            ran = subprocess.run(["/bin/sh", "-c", 'ulimit -v 450000000 || exit 9; exec "$1"', "sh", out / "program"], capture_output=True, text=True, timeout=60)
            said = {tuple(map(int, line.rsplit(":", 2)[1:])) for line in ran.stdout.splitlines()}
            name = next(n for n in image.functions if n.endswith("main") and "places" in n)
            found = {(line, column) for _, line, column in macho.places(image, name)}
        self.assertEqual((ran.returncode, said), (0, wanted), ran.stderr)
        self.assertEqual(found, wanted)


if __name__ == "__main__":
    unittest.main()
