#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""call_kinds.py [--seen NAME]... [--beside OTHER]... [--far] [--far-in CRATE] PROGRAM...: calls link and returns are RET in all ARM64 code of each program.

A call pushes its return address and then goes there with a plain branch (B, BR) or a linking one (BL, BLR). A return
pops the address into x16 and goes there with BR or RET. The processor predicts a RET by the last linking branch, so RET
after plain calls, or a linking call that no RET answers, gives the right result far more slowly. No proof can tell, so
this counts. All that is in one program calls the rest, so there may be none of the plain kind, whichever part of the
compiler wrote a function, and in the runtime's own routines. C's functions, which return by x30, aren't counted.

A call that reaches further than 128 MiB has its distance as its last word, after the BLR. So it links to that word and
pushes the address after it. Its return is predicted wrong once, and those around it right.

--seen NAME: a function with a call or a return must have this in its name, so that the count did cover it.
--beside OTHER: functions with a call or a return must have another size there, under the same name. So another part of
the compiler wrote them than the one that wrote OTHER, and the count covered it.
--far: there must be calls with their distance as the last word. Without it there may be none.
--far-in CRATE: in each function of this crate, no call may be a BL, and some must have their distance as the last word.
"""
import argparse
import bisect
import collections
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools/trace-back"))
from macho import Image, signed  # noqa: E402

PUSH = 0xF81F8C90  # str x16, [x4, #-8]!
POP = 0xF8408490  # ldr x16, [x4], #8
BR_X16, RET_X16, BLR_X17 = 0xD61F0200, 0xD65F0200, 0xD63F0220
PLAIN, LINKING = "plain", "linking"


def branch(word):
    """The kind of a branch that always goes, or None."""
    if word >> 26 == 0b000101 or word & 0xFFFFFC1F == 0xD61F0000:  # b, br
        return PLAIN
    if word >> 26 == 0b100101 or word & 0xFFFFFC1F == 0xD63F0000:  # bl, blr
        return LINKING
    return None


def pushed_address(words, i):
    """Where the address that words[i] pushes leads, as an index, if an `adr x16` before it gave one just past here."""
    for at in range(i - 1, max(i - 6, -1), -1):
        if words[at] & 0x9F00001F == 0x10000010:
            bytes_on = signed((words[at] >> 5 & 0x7FFFF) << 2 | words[at] >> 29 & 3, 21)
            to = at + bytes_on // 4
            return to if bytes_on % 4 == 0 and i < to <= i + 4 else None
    return None


def count(words):
    """[(index, "call" or "return", kind)], and what is wrong with single calls."""
    found, wrong, far = [], [], 0
    for i, word in enumerate(words):
        if word == PUSH:
            back = pushed_address(words, i)
            if back is None:
                continue  # it pushes a value
            at = next((k for k in range(i + 1, min(back, len(words))) if branch(words[k])), None)
            if at is None:
                wrong.append((i, "pushes the address of what follows, and no branch comes before that"))
                continue
            found.append((at, "call", branch(words[at])))
            if words[at] == BLR_X17 and back == at + 2:
                far += 1
            elif found[-1][2] == LINKING and back != at + 1:
                wrong.append((at, "links to another address than the one that it pushed"))
        elif word == POP and i + 1 < len(words) and words[i + 1] in (BR_X16, RET_X16):
            found.append((i + 1, "return", LINKING if words[i + 1] == RET_X16 else PLAIN))
    return found, wrong, far


def sizes(image):
    """How far each name of the code is from the next one."""
    places = sorted({at for at, _ in image.names if image.has(at)}) + [image.start + image.length]
    return {name: places[bisect.bisect_right(places, at)] - at for at, name in image.names if image.has(at)}


def check(path, seen, others=(), wants_far=False, far_in=()):
    image = Image(path)
    words = struct.unpack_from(f"<{image.length // 4}I", image.data, image.offset)
    found, wrong, far = count(words)
    names = [(at, name) for at, name in image.names if image.has(at)]
    places = [at for at, _ in names]

    def name_of(index):
        k = bisect.bisect_right(places, image.start + 4 * index) - 1
        return names[k][1] if k >= 0 else "?"

    groups = collections.defaultdict(list)
    for index, what, kind in found:
        groups[what, kind].append(index)
    print(f"{path}: " + ", ".join(f"{len(groups.get((what, kind), []))} {kind} {what}s"
                                  for what in ("call", "return") for kind in (PLAIN, LINKING))
          + f", {far} calls with their distance")
    faults = [f"{name_of(i)}: {why}" for i, why in wrong]
    if not any(what == "call" for what, _ in groups) or not any(what == "return" for what, _ in groups):
        faults.append("it has no calls, or no returns, that this knows")
    if bool(far) != wants_far:
        faults.append("no call has its distance as the last word" if wants_far else "calls have their distance as the last word, and nobody asked for that")
    for (what, kind), indexes in groups.items():
        if kind == PLAIN:
            inside = list(dict.fromkeys(name_of(i) for i in indexes))
            faults.append(f"{len(indexes)} plain {what}s, in " + ", ".join(inside[:8])
                          + (f" and {len(inside) - 8} more" if len(inside) > 8 else ""))
    for crate in far_in:
        ours = [i for i, what, _ in found if what == "call" and name_of(i).startswith(crate + "::")]
        short = [i for i in ours if words[i] >> 26 == 0b100101]
        if short or not any(words[i] == BLR_X17 for i in ours):
            faults.append(f"{len(short)} of the {len(ours)} calls in {crate} are BL" if short else f"no call was found in {crate}")
    covered = {name_of(i) for i, _, _ in found}
    faults += [f"nothing was counted in a function named {name}" for name in seen if not any(name in n for n in covered)]
    for other in map(Image, others):
        here, there = sizes(image), sizes(other)
        both = covered & set(here) & set(there)
        changed = sum(here[name] != there[name] for name in both)
        print(f"  {changed} of {len(both)} functions with calls or returns have another size in the other program")
        if not changed:
            faults.append("so nothing shows that another part of the compiler wrote any")
    for fault in faults:
        print(f"  {fault}")
    return not faults


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--seen", action="append", default=[])
    parser.add_argument("--beside", action="append", default=[])
    parser.add_argument("--far", action="store_true")
    parser.add_argument("--far-in", action="append", default=[])
    parser.add_argument("programs", nargs="+")
    asked = parser.parse_args()
    are_right = [check(path, asked.seen, asked.beside, asked.far, asked.far_in) for path in asked.programs]
    print("call-kinds: " + ("PASS" if all(are_right) else "FAIL"))
    return 0 if all(are_right) else 1


if __name__ == "__main__":
    sys.exit(main())
