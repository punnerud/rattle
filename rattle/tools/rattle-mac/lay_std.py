#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""lay_std.py [--proved] OUT [LIBRARY]: lays the standard library that a Mac program is built with in the folder OUT, as links.

That is LIBRARY (this tree's `library` by default) with each file under `std/macos/` in front of the file at the same
path in `std/`, and without the files that `std/macos/absent` names. A Linux build takes `library` as it is. Only the
links that differ are changed, so that whoever goes by a file's time sees what is new.

With `--proved`, for the std that proofs are built on, the modules whose files `std/macos/unproved` names are empty.
It is the same source with those out: a program that uses one gets no verdict (rattle-prove says which), and builds
without a proof."""
import os
import sys

BESIDE = {"absent", "copies", "unproved", "left_out.rt", "generate-macos.sh", "generate-errors.py"}  # of std/macos itself, not of std


def files(folder, skipping=()):
    for at, folders, names in os.walk(folder):
        folders[:] = [f for f in folders if os.path.relpath(os.path.join(at, f), folder) not in skipping]
        for name in names:
            yield os.path.relpath(os.path.join(at, name), folder)


def wanted(library, proved=False):
    over = os.path.join(library, "std", "macos")
    absent = set(open(os.path.join(over, "absent")).read().split())
    links = {f: os.path.join(library, f) for f in files(library, ("std/macos",))}
    for f in absent:  # upstream's or ours, or the list is out of date
        if links.pop("std/" + f, None) is None:
            sys.exit(f"std/macos/absent names std/{f}, which std doesn't have")
    for f in files(over):
        if f not in BESIDE:
            links["std/" + f] = os.path.join(over, f)
    for f in open(os.path.join(over, "unproved")).read().split() if proved else ():
        if "std/" + f not in links:
            sys.exit(f"std/macos/unproved names std/{f}, which std doesn't have")
        links["std/" + f] = os.path.join(over, "left_out.rt")
    return links


def lay(out, library, proved=False):
    links = wanted(os.path.realpath(library), proved)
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
    words = [w for w in sys.argv[1:] if w != "--proved"]
    if len(words) not in (1, 2):
        sys.exit(__doc__)
    here = os.path.dirname(os.path.realpath(__file__))
    lay(os.path.abspath(words[0]), words[1] if len(words) == 2 else os.path.join(here, "../../library"),
        "--proved" in sys.argv)
