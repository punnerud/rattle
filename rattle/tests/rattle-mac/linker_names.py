#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""linker_names.py OBJECT PROGRAM: PROGRAM has each name that OBJECT defines, and no two things in OBJECT share one.
linker_names.py --rule WORK: the same of the rule itself, for every short name."""
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools/rattle-mac"))
from symbol_names import item_name

C_NAME = re.compile("[A-Za-z_][A-Za-z0-9_]*")


def symbols(path):
    """{symbol: the letters that nm gives it}"""
    found = {}
    for line in subprocess.run(["nm", path], check=True, capture_output=True, text=True).stdout.splitlines():
        kind, name = line[17:].split(" ", 1)
        found.setdefault(name, set()).add(kind)
    return found


def check_program(object, program):
    here, there = symbols(object), symbols(program)
    # An exported function has a symbol of its own and the one that C knows, and the linker may drop the first.
    exported = {name[1:] for name, kinds in here.items() if "T" in kinds}
    kept = {name for name, kinds in here.items() if kinds != {"U"}} - exported
    lost = sorted(kept - there.keys())
    if lost:
        yield f"{len(lost)} names are lost, such as {', '.join(lost[:5])}"
    items = {item_name(name) for name in there}
    for name in ("lists::value", "lists::cell", "lists::TABLE", "Large::value", "Large::cell", "Large::TABLE", "_lists::value",
                 "names::main", "_lists_twice", "_Large_twice", "lseek"):
        if name not in items:
            yield f"the program has no {name}"
    shared = sorted(name for name, kinds in here.items() if len(kinds) > 1 and kinds & {"T", "U"})
    if shared:
        yield f"these are both the object's own and C's: {', '.join(shared[:5])}"


def check_rule(work):
    from macho_link import build_driver
    build_driver(work, Path(__file__).parent / "linker-names/rule.rt")
    rows = [line.split(" ") for line in subprocess.run([work / "driver"], check=True, capture_output=True, text=True).stdout.splitlines()]
    if len(rows) != 2 * sum(6 ** it for it in range(1, 7)):
        yield f"the driver printed {len(rows)} names"
    for name, is_foreign, symbol in rows:
        if item_name(symbol) != name:  # So no two names have one symbol.
            yield f"{name} has the symbol {symbol}, which is read as {item_name(symbol)}"
        if symbol != name and C_NAME.fullmatch(symbol):
            yield f"{name} has the symbol {symbol}, which C can have"
        if symbol[0] in "lL" and (is_foreign == "false" or "::" in name):
            yield f"{name} keeps a symbol that the linker drops"


if sys.argv[1] == "--rule":
    faults, said = list(check_rule(Path(sys.argv[2]))), "every short name keeps a symbol of its own"
else:
    faults, said = list(check_program(*sys.argv[1:])), f"{sys.argv[2]}: no name is lost or shared"
if faults:
    sys.exit("\n  ".join([f"linker_names: {len(faults)} faults:", *faults[:10]]))
print(said)
