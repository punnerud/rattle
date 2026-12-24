#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""frame_pointer.py PROGRAM...: none of our functions in a program names x29, but for six routines that make a record.

Apple's rule for ARM64 is that x29 always holds the address of a valid frame record. A function may leave its own out, but it
may put nothing else in x29. Compiled Rattle has no use for x29, so there it stays at the record of the last C function, or of the
runtime's routine that called the code. Six of those routines write it, each to a record that it made itself.

A function counts as ours if it returns by the address at x4, or pushes one there, or has `::` in its name. Whatever else
names x29 has to save it beside x30 first, as C's compiler does. A word that `ldrsw` reads is a distance, which the code goes
around. It may look like any instruction, so it isn't counted.
"""
import re
import subprocess
import sys

ROUTINES = {"_call_c", "_call_c_in_registers", "_start", "_enter", "_end_thread", "_spawn"}
POPS, PUSHES = "ldr x16, [x4], #0x8", "str x16, [x4, #-0x8]!"
NAMES = re.compile(r"\b(?:x29|w29|fp)\b")


def functions(program):
    said = subprocess.run(["xcrun", "llvm-objdump", "-d", "--no-show-raw-insn", program], capture_output=True, text=True, check=True).stdout
    distances = {int(at, 16) for at in re.findall(r"\tldrsw\tx17, (0x[0-9a-f]+)", said)}
    found, lines = [], []
    for line in said.splitlines():
        if start := re.match(r"[0-9a-f]+ <(.*)>:$", line):
            lines = []
            found.append((start[1], lines))
        elif (word := re.match(r"\s*([0-9a-f]+):\s+(.*)$", line)) and int(word[1], 16) not in distances:
            lines.append(" ".join(re.sub(r"<.*?>|;.*", "", word[2]).split()))
    return found


def check(program):
    ours, faults = 0, []
    for name, lines in functions(program):
        is_ours = POPS in lines or PUSHES in lines or "::" in name
        ours += is_ours and name not in ROUTINES
        named = [line for line in lines if NAMES.search(line)]
        if not named or name in ROUTINES:
            continue
        if is_ours:
            faults.append(f"{name}: {named[0]}")
        elif not any(re.match(r"stp x29, x30, ", line) for line in lines):
            faults.append(f"{name} doesn't save x29: {named[0]}")
    print(f"{program}: x29 is named in none of our {ours} other functions" if ours and not faults else f"{program}: FAIL")
    if not ours:
        faults.append("none of our functions was found")
    for fault in faults[:10]:
        print(f"  {fault}")
    return not faults


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    is_right = all([check(program) for program in sys.argv[1:]])
    print("frame-pointer: " + ("PASS" if is_right else "FAIL"))
    sys.exit(not is_right)
