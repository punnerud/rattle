#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""deep_calls.py PROGRAM [--only-c]: reads what deep-calls.crates printed, and checks that the chain has every call and no other.

With --only-c the program followed x29 alone, since its Rattle code keeps no chain at x5. Then the chain has C's functions, and
nothing else in the program."""
from itertools import groupby
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools/trace-back"))
import macho  # noqa: E402

PUSHED = {"ours": {"below": 3001, "above": 10001, "compare": 1, "main": 1}}


def main():
    image = macho.Image(sys.argv[1])
    rows = []
    for line in sys.stdin:
        kind, at = line.split()
        at = int(at, 16)
        inside = image.has(at)
        name = image.name_of(at - 4).rsplit("+", 1)[0] if inside else "outside the program"
        if kind == "r":
            # The word before the place that a call returns to is its `bl`, or a long call's distance, or an adapter's.
            starts = image.function_at(at - 4)
            called = dict(macho.calls(image, starts)).get(at - 4) if starts else None
            rows.append((name, called))
        else:
            rows.append((name, None))
    chain = [(name, called, len(list(same))) for (name, called), same in groupby(rows)]
    for name, called, times in chain:
        print(f"{times:6} {name}" + (f" calling {called}" if called else ""))
    order = [name.split("::")[-1] for name, _, _ in chain]
    if sys.argv[2:] == ["--only-c"]:
        want = ["_by_rattle", "outside the program", "_sort", "outside the program"]
        is_right = order == want
        print("deep_calls: " + ("PASS (only C's own frames: this code keeps no chain at x5)" if is_right else f"FAIL: the chain at x29 isn't {', '.join(want)}"))
        return not is_right
    counts = {}
    for name, _ in rows:
        counts[name.split("::")[-1]] = counts.get(name.split("::")[-1], 0) + 1
    wrong = [f"{n}: {counts.get(n, 0)} frames, not {k}" for n, k in PUSHED["ours"].items() if n in ("below", "above") and counts.get(n) != k]
    want = ["below", "compare", "by_rattle", "outside the program", "sort", "above", "main"]
    left = iter(n.lstrip("_") if n.lstrip("_") in want else n for n in order)
    if not all(any(n == name for n in left) for name in want):
        wrong.append("the order isn't " + ", ".join(want))
    # `below` returns to itself after a call of itself, and so does `above`.
    for name in ("below", "above"):
        if (own := sum(1 for n, c in rows if n.endswith("::" + name) and c and c.endswith("::" + name))) != PUSHED["ours"][name] - 1:
            wrong.append(f"{own} calls of {name} by itself were found in the code, not {PUSHED['ours'][name] - 1}")
    print("deep_calls: " + ("FAIL: " + "; ".join(wrong) if wrong else "PASS"))
    return bool(wrong)


sys.exit(main())
