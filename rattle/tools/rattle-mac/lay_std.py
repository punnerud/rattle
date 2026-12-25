#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""lay_std.py OUT [LIBRARY]: lays the standard library that a Mac program is built with in the folder OUT, as links.

That is LIBRARY (this tree's `library` by default) with each file under `std/macos/` in front of the file at the same
path in `std/`, and without the files that `std/macos/absent` names. A Linux build takes `library` as it is. Only the
links that differ are changed, so that whoever goes by a file's time sees what is new."""
import os
import sys

BESIDE = {"absent", "generate-macos.sh", "generate-errors.py"}  # of std/macos itself, not of std


def files(folder, skipping=()):
    for at, folders, names in os.walk(folder):
        folders[:] = [f for f in folders if os.path.relpath(os.path.join(at, f), folder) not in skipping]
        for name in names:
            yield os.path.relpath(os.path.join(at, name), folder)


def wanted(library):
    over = os.path.join(library, "std", "macos")
    absent = set(open(os.path.join(over, "absent")).read().split())
    links = {f: os.path.join(library, f) for f in files(library, ("std/macos",))}
    for f in absent:  # upstream's or ours, or the list is out of date
        if links.pop("std/" + f, None) is None:
            sys.exit(f"std/macos/absent names std/{f}, which std doesn't have")
    for f in files(over):
        if f not in BESIDE:
            links["std/" + f] = os.path.join(over, f)
    return links


def lay(out, library):
    links = wanted(os.path.realpath(library))
    for at, folders, names in os.walk(out, topdown=False):
        for name in folders + names:
            path = os.path.join(at, name)
            rel = os.path.relpath(path, out)
            if os.path.islink(path):
                if links.get(rel) == os.readlink(path):
                    del links[rel]
                else:
                    os.remove(path)
            elif os.path.isdir(path):
                if not os.listdir(path):
                    os.rmdir(path)
            else:
                sys.exit(f"{path} is not a link, and is not from here")
    for rel, target in links.items():
        os.makedirs(os.path.dirname(os.path.join(out, rel)), exist_ok=True)
        os.symlink(target, os.path.join(out, rel))


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    here = os.path.dirname(os.path.realpath(__file__))
    lay(os.path.abspath(sys.argv[1]), sys.argv[2] if len(sys.argv) == 3 else os.path.join(here, "../../library"))
