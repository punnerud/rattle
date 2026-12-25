#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""std_specs.py [--write]: what library/std/macos/specs, which is trusted, says other than Linux's specs.

Each file of the Mac's is held against the Linux file that it stands for, with the systems' names made one and the
comments dropped. std_specs.txt, beside this file, keeps the lines that differ, so that a change of either is seen and
read. --write writes it again. Allows.antt has its own check, std_allows.py."""
import difflib
import os
import re
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
SPECS = os.path.join(HERE, "../../library/std/specs")
MAC = os.path.join(HERE, "../../library/std/macos/specs")
STANDS_FOR = {"System/Macos.antt": "System/Linux.antt"}


def lines(path):
    with open(path) as f:
        return [re.sub("(?i)linux|macos", "SYS", line.rstrip()) for line in f if not re.match(r"\s*(--|$)", line)]


def report():
    out = []
    names = sorted(os.path.relpath(os.path.join(at, n), MAC) for at, _, ns in os.walk(MAC) for n in ns)
    for name in names:
        other = os.path.join(SPECS, STANDS_FOR.get(name, name))
        if name == "Allows.antt":
            continue
        if not os.path.exists(other):
            out.append(f"## {name}: Linux has none")
            continue
        differ = [d for d in difflib.unified_diff(lines(other), lines(os.path.join(MAC, name)), n=0, lineterm="")
                  if d[:1] in "+-" and d[:3] not in ("+++", "---")]
        out.append(f"## {name}: " + (f"{len(differ)} lines differ" if differ else "as Linux's"))
        out += differ
    return "".join(line + "\n" for line in out)


if __name__ == "__main__":
    kept = os.path.join(HERE, "std_specs.txt")
    now = report()
    if "--write" in sys.argv:
        with open(kept, "w") as f:
            f.write(now)
    else:
        with open(kept) as f:
            before = f.read()
        if before != now:
            sys.stdout.writelines(difflib.unified_diff(before.splitlines(True), now.splitlines(True), "std_specs.txt", "now"))
            sys.exit(1)
    print(f"std's specs for a Mac: {now.count('##')} files, {now.count('as Linux')} as Linux's")
