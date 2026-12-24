#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Tests what quick/prove.py says of its work before any of it is run, with no compiler: which crates, theorems and wrong variants.
Given $ANTT, which lays out the tree, it also compares the sources with those in the tree."""
import importlib.util, os, sys, tempfile
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.realpath(__file__))
has_antt = os.path.isfile(os.environ.get("ANTT", ""))
os.environ.setdefault("RATTLE", "/none"); os.environ.setdefault("ANTT", "/none")
with tempfile.TemporaryDirectory() as out:
    sys.argv = ["prove.py", out]
    found = importlib.util.spec_from_file_location("quick_prove", HERE + "/prove.py")
    quick = importlib.util.module_from_spec(found); found.loader.exec_module(quick)
    crates, theorems = quick.crates_needed(), quick.theorems_needed()
    assert len(set(crates)) == len(crates)
    for i, c in enumerate(crates): assert set(quick.below(c)) <= set(crates[:i]), c
    assert [c for c in crates if c in theorems] == theorems and set(quick.GOALS) <= set(theorems)
    names = [name for name, *_ in quick.WRONG]
    assert len(set(names)) == len(names)
    assert [v for v in quick.WRONG if quick.refused_by(v) is None] == quick.WRONG[:1]  # the control, and no other
    for name, file, old, new, where in quick.WRONG:
        root = quick.prove.REPO + "/rattle/"
        over = quick.prove.HERE + "/over/" + file
        text = open(over if os.path.exists(over) else root + file).read()
        for was, now in [(old, new)] if isinstance(old, str) else zip(old, new, strict=True):
            assert was in text and was != now, (name, was)
    if has_antt:
        tree = out + "/tree"
        quick.lay_out_all(tree)
        for c in crates:
            at = f"{tree}/rattle/{quick.CRATES[c][0]}"
            # The build makes the listings' code from line.rt, so only the tree has it.
            for folder in ("specs", "lemmas", "proofs", *["src"] * (c != "table_listings")):
                laid = sorted(os.path.realpath(f"{at}/{folder}/{f}") for f in quick.prove.files(f"{at}/{folder}"))
                assert laid == sorted(map(os.path.realpath, quick.sources(c, folder))), (c, folder)
    print(f"ok: {len(crates)} crates, {len(theorems)} theorems, {len(names) - 1} wrong variants and a control" + ("" if has_antt else ". Not compared with a tree, as there is no $ANTT"))
