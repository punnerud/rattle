#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# c-arguments.sh PROGRAM: which routine each adapter jumps to in what run.sh built from c-arguments.crates. A call with
# an argument on C's stack has to go through _call_c, which moves sp for it. All others go through
# _call_c_in_registers, and no word of that writes sp. Not for a compiler with the older encoder, which has neither.
set -euo pipefail
otool -tV "$1" | python3 -I -c '
import re, sys
code, name = {}, None
for line in sys.stdin:
    line = line.rstrip()
    if line.endswith(":") and not line.startswith("0"):
        name = line[:-1]
        code[name] = []
    elif name:
        code[name].append(line.split("\t", 1)[-1])
wanted = {"none": 0, "one": 0, "eight": 0, "nine": 1, "eight_floats": 0, "nine_floats": 1, "mixed": 0, "mixed_and_more": 1}
bad = 0
for end, on_stack in wanted.items():
    found = [n for n in code if re.search(rf"\btakes_{end}\b.*adapter", n)]
    to = {m[1].lstrip("_") for n in found for l in code[n] if (m := re.match(r"b\s+(_+call_c\w*)", l))}
    good = to == {"call_c" if on_stack else "call_c_in_registers"}
    bad += not good
    shown = " ".join(sorted(to)) or "no routine"
    print(("ok " if good else "BAD"), f"takes_{end}: {shown}")
short = code.get("_call_c_in_registers", [])
writes = [l for l in short if re.match(r"(mov|add|sub)\s+sp,|.*\[sp.*\]!|.*\[sp\],", l)]
print(("ok " if short and not writes else "BAD"), f"_call_c_in_registers: {len(short)} words, writes of sp: {writes}")
sys.exit(bool(bad or not short or writes))'
