#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""mount-names.py: after bootstrap/mounts/generate.sh, fails if a module that build/mounts links in names a type that the
generated `Rattle.CRATE.types` doesn't have. It reads text and runs no antt, so it says nothing else about these modules."""
import os, re, sys

RATTLE = os.path.realpath(os.path.join(os.path.dirname(__file__), "../.."))
MOUNTS = f"{RATTLE}/build/mounts"


def read(path):
    with open(path, encoding="utf-8") as f: return re.sub(r"(?m)--.*$", "", f.read())


def declared(path):
    """The names that a types module declares: its records, data types, their constructors and its constants."""
    names, data = set(), False
    for line in read(path).splitlines():
        if m := re.match(r"(?:pub |abbrev )*(data |record )?([\w-]+)(?=\s|:|\(|$)", line):
            if m[2] not in ("from", "use"): names.add(m[2]); data = m[1] == "data "
        elif data and (m := re.match(r"  ([\w-]+(?: [\w-]+)*)\s*:", line)): names.update(m[1].split())
    return names


def named(text):
    """Each (crate, name) that a module takes from a types module."""
    # An import is its line and the indented lines after it.
    for m in re.finditer(r"(?m)^(?:pub )?from Rattle\.(\w+)\.types use\b(.*(?:\n[ \t]+\S.*)*)", text):
        for item in re.sub(r"[()]", " ", m[2]).split(","):
            if item.split(): yield m[1], item.split()[0]
    for m in re.finditer(r"(?m)^(?:pub )?use Rattle\.(\w+)\.types(?: as (\w+))?", text):
        for name in re.findall(re.escape(m[2] or f"Rattle.{m[1]}.types") + r"\.([\w-]+)", text[m.end():]): yield m[1], name


def main():
    if not os.path.isdir(MOUNTS): sys.exit("mount-names: there is no build/mounts; run bootstrap/mounts/generate.sh first")
    have = {c: declared(p) for c in os.listdir(MOUNTS) if os.path.isfile(p := f"{MOUNTS}/{c}/src/types.antt")}
    looked, missing = 0, {}
    for folder, _, files in os.walk(MOUNTS):
        for path in (os.path.join(folder, f) for f in files if f.endswith(".antt")):
            for crate, name in named(read(path)):
                looked += 1
                if name not in have.get(crate, ()): missing.setdefault((crate, name), set()).add(os.path.relpath(os.path.realpath(path), RATTLE))
    for (crate, name), paths in sorted(missing.items()):
        print(f"Rattle.{crate}.types has no {name}, named by {', '.join(sorted(paths))}. Add it to bootstrap/mounts/sources or stand-ins/{crate}/types.antt")
    print(f"mount-names: looked at {looked} names; {len(missing)} missing")
    sys.exit(bool(missing) or not looked)


main()
