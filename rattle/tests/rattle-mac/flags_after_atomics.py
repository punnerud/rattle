#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""flags_after_atomics.py PROGRAM...: fails if arm64 code reads a flag after an atomic operation before it sets one.

It follows the code from each operation, both ways at a branch, and stops at a call or a return, where no flag has a meaning."""
import re, subprocess, sys

ATOMIC = re.compile(r"(ldadd|ldclr|ldset|ldeor|swp)")
SETS = re.compile(r"(cmp|cmn|tst|adds|subs|ands|bics|negs|ngcs|adcs|sbcs|fcmpe?)$")
READS = re.compile(r"(b\.\w+|csel|csinc|csinv|csneg|csetm?|cinc|cinv|cneg|adcs?|sbcs?|ngcs?|fcsel|cfinv|f?ccmpe?|ccmn)$")
ENDS = {"ret", "bl", "blr", "br", "brk", "udf"}
failed = False
for program in sys.argv[1:]:
    listing = subprocess.run(["otool", "-tv", program], capture_output=True, text=True, check=True).stdout
    code = {int(m[1], 16): (m[2], m[3]) for m in re.finditer(r"^([0-9a-f]{16})\s+(\S+)[ \t]*(.*)$", listing, re.M)}
    atomics, reads = [at for at, (name, _) in code.items() if ATOMIC.match(name)], []
    for start in atomics:
        todo, seen = [start + 4], set()
        while todo:
            at = todo.pop()
            if at in seen or at not in code: continue
            seen.add(at)
            name, operands = code[at]
            if READS.match(name): reads.append(f"{name} at {at:x} after {start:x}"); continue
            if SETS.match(name) or name in ENDS: continue
            to = re.search(r"0x([0-9a-f]+)$", operands)
            if to and (name == "b" or name[:2] in ("cb", "tb")): todo.append(int(to[1], 16))
            if name != "b": todo.append(at + 4)
    print(f"{program}: {len(atomics)} atomic operations, {len(reads)} reads of a flag before one is set", *reads[:4], sep="\n  ")
    failed |= bool(reads) or not atomics
sys.exit(failed)
