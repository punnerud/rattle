#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""retry_loop.py PROGRAM [COUNT]: checks how each retry loop first reads its word.

The baseline writes fetch_and, fetch_or and fetch_xor as a loop around casal. The proof of the generator
counts the load before that loop as an atomic access, so it has to be an acquire (ldar, ldarh or ldarb).
A run can't show the difference, so the test reads the instructions. With COUNT, that many loops must be
there.
"""

import re
import subprocess
import sys

LINE = re.compile(r"^([0-9a-f]{16})\t(\S+)(?:\t(.*))?$")


def instructions(program):
    text = subprocess.run(["otool", "-tv", program], check=True, capture_output=True, text=True).stdout
    found = [LINE.match(line) for line in text.splitlines()]
    return [(int(m[1], 16), m[2], (m[3] or "").split(";")[0].strip()) for m in found if m]


def loops(code):
    """Gives the load before each loop that ends in b.ne and has one casal."""
    at = {address: i for i, (address, _, _) in enumerate(code)}
    for end, (address, name, operands) in enumerate(code):
        start = at.get(int(operands, 16)) if name == "b.ne" else None
        if start is None or start >= end or end - start > 24:
            continue
        if sum(it[1].startswith("casal") for it in code[start:end]) == 1:
            yield code[start - 1]


def main():
    found = list(loops(instructions(sys.argv[1])))
    plain = [it for it in found if it[1] not in ("ldar", "ldarh", "ldarb")]
    for address, name, operands in plain:
        print("FAIL: at %#x, a retry loop's first load isn't an acquire: %s %s" % (address, name, operands))
    is_short = not found or (len(sys.argv) > 2 and len(found) != int(sys.argv[2]))
    if is_short:
        print("FAIL: found %d retry loops" % len(found))
    if plain or is_short:
        return 1
    print("PASS: %d retry loops start with an acquire" % len(found))
    return 0


sys.exit(main())
