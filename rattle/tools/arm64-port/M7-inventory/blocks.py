#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""blocks.py FILE...: what keeps whole functions from the proved encoders of Quick and O3.

A function falls back when one of its lines has no words there. This groups the forms that arm64/performs and arm64/quick have
no words for yet, and says how many functions of an object have each group, how many have no other, and which order of adding
them opens most functions soonest. It judges the words that today's compiler writes, so it is an estimate: a proved encoder
may write the same line in other words."""
import collections, os, re, sys
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import a64, words as W


def group(f):
    h = f.split()[0].split(".")[0]
    if h in ("DMB", "ISB") or h.startswith(("LDADDAL", "SWPAL", "CASAL", "LDAR", "STLR")): return "atomics"
    if re.match(r"(LD|ST)\w* Q", f): return "128-bit moves"
    if re.match(r"F|[SU]CVTF", f) and not re.search(r"\d[BHSD]", f): return "floats, with FMOV"
    if re.search(r"\b\d+[BHSD]\b|[BHSD]\[i\]", f): return "vectors"
    if h in ("UDIV", "SDIV", "MSUB"): return "division"
    if h in ("MADD", "UMULH", "SMULH", "UMADDL", "SMADDL"): return "multiplication"
    if h in ("LSLV", "LSRV", "ASRV", "RORV", "EXTR") or h in ("UBFM", "SBFM") and "low bits" not in f: return "shifts"
    if h in ("CLZ", "RBIT", "REV", "CNT"): return "bit counts, byte order"
    if h in ("ADC", "ADCS", "SBC", "SBCS", "CCMP"): return "128-bit integers"
    if h == "ADD" and ("LSL #n" in f or "UXTX #n" in f or "SXTX" in f): return "LEA with an index"
    return None


for path in sys.argv[1:] or sys.exit(__doc__):
    known, sets = {}, []
    for name, _, own, kind in W.functions(path):
        if kind == "table" or W.origin(name) != "generated": continue
        for w in own:
            if w not in known: d = a64.decode(w); known[w] = d and group(d[0])
        sets.append({known[w] for w in own} - {None})
    share = lambda test: f"{100 * sum(map(test, sets)) / len(sets):5.1f} %"
    print(f"{path}: {len(sets)} functions, {share(lambda s: not s)} have none of these")
    every, done = set().union(*sets), set()
    for g in sorted(every, key=lambda g: -sum(g in s for s in sets)): print(f"  {g:24} {share(lambda s: g in s)} have it, {share(lambda s: s == {g})} no other")
    while every - done:
        best = max(every - done, key=lambda g: (sum(s <= done | {g} for s in sets), sum(g in s for s in sets))); done.add(best)
        print(f"  + {best:22} {share(lambda s: s <= done)}")
