#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""Which of the runtime's two C files, shim.c and threads.c, a Mac program is linked with, and what it got.

    c_halves.py need SHIM.o THREADS.o OBJECT...   one line `HALF SYMBOL OBJECT` for each half that is to be linked:
                                                  a relocation of OBJECT, or of the other half, names SYMBOL, which
                                                  the half defines. No line: the program is linked without C of ours.
    c_halves.py route SHIM.o THREADS.o PROGRAM    reads the finished file: `plain` if it has no symbol that either
                                                  object defines, no thread-local section, and macho_parse.py, the proof's
                                          model of dyld, accepts it; else what it has or how it is refused.

tools/rattle-mac/build.sh and quick.py, tools/arm64-port/P3.9/link.sh and the upstream suite link by this one rule."""
import os
import subprocess
import sys

import macho_parse

HALVES = ("shim.c", "threads.c")


def run(*words):
    return subprocess.run(words, capture_output=True, text=True, check=True).stdout.splitlines()


def defined(obj):
    return set(run("nm", "-gUj", obj))


def named(obj):
    """What the relocations of an object, or of an archive's members, name, in order."""
    names = {}
    for line in run("otool", "-r", "-v", obj):
        fields = line.split()
        if len(fields) >= 7 and fields[3] == "True":
            names.setdefault(fields[6], os.path.basename(obj))
    return names


def need(shim, threads, objects):
    """[(half, symbol, object)] for each half that is to be linked."""
    asked = {}
    for obj in objects:
        for name, where in named(obj).items():
            asked.setdefault(name, where)
    left, found = dict(zip(HALVES, (shim, threads))), []
    while True:
        for half, obj in left.items():
            has = defined(obj)
            symbol = next((name for name in asked if name in has), None)
            if symbol:
                found.append((half, symbol, asked[symbol]))
                del left[half]
                for name, where in named(obj).items():
                    asked.setdefault(name, half)
                break
        else:
            return found


def route(shim, threads, program):
    symbols = {line for line in run("nm", "-j", program)}
    got = [half for half, obj in zip(HALVES, (shim, threads)) if defined(obj) & symbols]
    if any(line.split()[:2] and line.split()[0] == "sectname" and line.split()[1].startswith("__thread_")
           for line in run("otool", "-l", program)):
        got.append("thread-locals")
    if got:
        return " ".join(got)
    refused = macho_parse.refusals(program)
    return f"no-C-half but parse refuses: {'; '.join(refused)}" if refused else "plain"


if __name__ == "__main__":
    if len(sys.argv) < 4 or sys.argv[1] not in ("need", "route"):
        sys.exit(__doc__)
    if sys.argv[1] == "need":
        for line in need(sys.argv[2], sys.argv[3], sys.argv[4:]):
            print(*line)
    else:
        print(route(*sys.argv[2:5]))
