#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The name of a Rattle item from its symbol in a Mach-O file. As a program, it does this to each line of its input, such
as `nm -j`'s.

They are the same, but for names that Apple's linker would take for its own and drop, which start with `l` or `L`. The
rule is `symbol_prefix` in compiler/backend/macho/src/symbols.rt."""
import re
import sys


def item_name(symbol):
    if "::" in symbol and re.match("_+[lL]", symbol):
        return symbol[1:]
    if re.match(r"runtime\.[lL]", symbol):
        return symbol.removeprefix("runtime.")
    return symbol


if __name__ == "__main__":
    for line in sys.stdin:
        print(item_name(line.rstrip("\n")))
