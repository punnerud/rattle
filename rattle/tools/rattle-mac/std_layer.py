#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""std_layer.py [--list]: keeps std one library with a layer for each system (library/std/README.md).

It fails where
- a file under std/macos is a changed copy of a shared one and std/macos/copies doesn't name it: that list is what has
  yet to move into the layer, and it only gets shorter;
- the list names a file that is no copy any more;
- the std that a Mac's proofs are built on declares a C function: only a module that std/macos/unproved leaves out
  of it may (its functions would be foreign and unsafe to a proof);
- a shared file that has moved names a system (os::linux, os::macos, specs.linux, specs.macos) or gives a constant of
  a system's (a flag, an error or signal number) a value of its own;
- std/macos defines allowances by the names of calls of its own: the prelude's `call_named`, `calls_named` and
  `call_on` check a name against the target's table.
`--list` writes the list from what is there."""
import os
import re
import sys
import tempfile

import lay_std

STD = os.path.join(os.path.dirname(os.path.realpath(__file__)), "../../library/std")
OVER = os.path.join(STD, "macos")
LIST = os.path.join(OVER, "copies")
NAMES = re.compile(r"\bos::(linux|macos)\b|\bspecs\.(linux|macos)\.")
NUMBERS = re.compile(r"^\s*(pub(\([a-z]+\))? )?const (E(PERM|NOENT|INTR|IO|BADF|AGAIN|NOMEM|ACCES|BUSY|EXIST|XDEV|NOTDIR|ISDIR|INVAL|NOSPC|PIPE|NOSYS|"
                     r"NOTSUP|OPNOTSUPP|OVERFLOW|LOOP|NAMETOOLONG|INPROGRESS|ISCONN|AFNOSUPPORT|ADDRNOTAVAIL)|O_\w+|F_\w+|SIG\w+|SO_\w+|SOL_\w+|AF_\w+|AT_\w+|MSG_\w+|"
                     r"WOULD_BLOCK)\s*:[^=]*=\s*-?(0[xob])?[0-9]")
ALLOWANCES = re.compile(r"^(abbrev )?(pub )?(call_named|calls_named|call_on|IsKnownCall\w*)\b", re.M)


# The layer itself: each system's std has its own, under one name.
LAYER = {"specs/System/Sys.antt", "specs/System/Offered.antt", "specs/Lemmas/Offered.antt", "proofs/System/Sys.antt",
         "proofs/System/SysCalls.antt"}


def under(folder):
    for at, _, names in os.walk(folder):
        for name in names:
            yield os.path.relpath(os.path.join(at, name), folder)


def main():
    copies = sorted(f for f in under(OVER) if f.split("/")[0] in ("src", "specs", "proofs")
                    and f not in LAYER and os.path.exists(os.path.join(STD, f)))
    if sys.argv[1:] == ["--list"]:
        with open(LIST, "w") as out:
            out.write("".join(f + "\n" for f in copies))
        return 0
    listed = open(LIST).read().split()
    faults = [f"std/macos/{f} is a copy of std/{f}: move what differs into the layer" for f in copies if f not in listed]
    faults += [f"std/macos/copies names {f}, which is no copy: take the line out" for f in listed if f not in copies]
    # Not yet moved: a shared file that a copy stands for, and what std/macos leaves out of the Mac's std.
    elsewhere = set(copies) | set(open(os.path.join(OVER, "absent")).read().split())
    looked = 0
    for f in under(os.path.join(STD, "src")):
        f = "src/" + f
        if f in elsewhere or f.startswith(("src/os/linux", "src/sys/", "src/sys.")):
            continue
        looked += 1
        for number, line in enumerate(open(os.path.join(STD, f)), 1):
            code = line.split("//")[0]
            if NAMES.search(code) or NUMBERS.search(code):
                faults.append(f"std/{f}:{number}: a shared file names a system's: {line.strip()[:80]}")
    for f in under(OVER):
        if f.endswith(".antt") and ALLOWANCES.search(open(os.path.join(OVER, f)).read()):
            faults.append(f"std/macos/{f} defines the prelude's allowances by name again: a Mac's build mounts "
                          "logic/macos/system, and the prelude's check macOS's names")
    with tempfile.TemporaryDirectory() as laid:
        lay_std.lay(os.path.join(laid, "std"), os.path.dirname(STD), proved=True)
        for at, _, names in os.walk(os.path.join(laid, "std/std/src")):
            for name in names:
                path = os.path.join(at, name)
                code = "\n".join(line.split("//")[0] for line in open(path))
                if name.endswith((".rt", ".rs")) and re.search(r'\bextern\s+"C"', code):
                    faults.append(f"{os.path.relpath(path, os.path.join(laid, 'std'))}: C in the proved std of a Mac, "
                                  "outside the modules that std/macos/unproved names")
    for fault in faults:
        print(fault)
    print(f"std's layer: {looked} shared source files name no system, {len(copies)} copies have yet to move")
    return 1 if faults else 0


if __name__ == "__main__":
    sys.exit(main())
