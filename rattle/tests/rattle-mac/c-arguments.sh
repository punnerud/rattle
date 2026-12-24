#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# c-arguments.sh PROGRAM: which routine each adapter jumps to in what run.sh built from c-arguments.crates. A call with
# an argument on C's stack has to go through _call_c, which moves sp for it. All others go through
# _call_c_in_registers, and no word of that writes sp. Not for a compiler with the older encoder, which has neither.
set -euo pipefail
{ nm "$1"; echo ----; otool -tV "$1"; } | python3 -I -c '
import re, sys
names, code, name = {}, {}, None
symbols, words = sys.stdin.read().split("\n----\n")
for line in symbols.splitlines():
    if m := re.match(r"([0-9a-f]{16}) [tT] (.*)", line): names[int(m[1], 16)] = m[2].lstrip("_")
for line in words.splitlines():
    if line.endswith(":") and not re.match(r"[0-9a-f]{16}\s", line):
        name = line[:-1]
        code[name] = []
    elif name and (m := re.match(r"([0-9a-f]{16})\s+(.*)", line)):
        code[name].append((int(m[1], 16), m[2].replace("\t", " ")))

def jumps(lines):
    """Where a routine jumps outside itself: by a `b`, or by x16, which a distance beside the jump is added to."""
    said, base = dict(lines), None
    for at, line in lines:
        if m := re.match(r"b (?:0x)?(\w+)", line): yield names.get(int(m[1], 16)) if line[2:4] == "0x" else m[1].lstrip("_")
        if m := re.match(r"adr x16, #(-?\w+)", line): base = at + int(m[1], 0)
        if m := re.match(r"ldrsw x17, 0x(\w+)", line):
            word = re.match(r"(?:udf #|\.long )0x(\w+)", said.get(int(m[1], 16), ""))
            distance = int(word[1], 16) if word else 0
            yield names.get((base or 0) + distance - (distance >> 31 << 32))

wanted = {"none": 0, "one": 0, "eight": 0, "nine": 1, "eight_floats": 0, "nine_floats": 1, "mixed": 0, "mixed_and_more": 1}
bad = 0
for end, on_stack in wanted.items():
    to = {n for n in jumps(code.get(f"calls::takes_{end}::adapter", [])) if n and n.startswith("call_c")}
    good = to == {"call_c" if on_stack else "call_c_in_registers"}
    bad += not good
    shown = " ".join(sorted(to)) or "no routine"
    print(("ok " if good else "BAD"), f"takes_{end}: {shown}")
short = [l for _, l in code.get("_call_c_in_registers", [])]
while short and short[-1] == "udf #0x0": short.pop()
sp = re.compile(r"(mov|add|sub) sp,|.*\[sp.*\]!|.*\[sp\],")
writes = [l for l in short if sp.match(l)]
seen = any(sp.match(l) for _, l in code.get("_call_c", []))  # the pattern finds the writes that are there
good = bool(short) and not writes and seen
print(("ok " if good else "BAD"), f"_call_c_in_registers: {len(short)} words, writes of sp: {writes}, and _call_c has some: {seen}")
sys.exit(bool(bad or not good))'
