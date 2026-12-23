#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Tests how layers.py orders steps and chooses layers. It runs no compiler."""
import os, shutil, sys, tempfile, threading, time
sys.dont_write_bytecode = True
import layers


def order(jobs, failing=()):
    """Runs five steps, and returns those that ran, the most at once, and the error."""
    log, live, lock = [], [0, 0], threading.Lock()
    def step(name):
        def run():
            with lock: live[0] += 1; live[1] = max(live)
            time.sleep(0.02)
            with lock: live[0] -= 1; log.append(name)
            if name in failing: raise ValueError(name)
        return run
    waits = {"a": [], "b": ["a"], "c": ["a"], "d": ["b", "c"], "e": []}
    try: layers.together([(n, w, step(n)) for n, w in waits.items()], jobs)
    except ValueError as error: return log, live[1], str(error)
    return log, live[1], None


assert order(1) == (list("abcde"), 1, None)
for jobs in (2, 3, 8):
    log, most, error = order(jobs)
    assert sorted(log) == list("abcde") and most <= jobs and error is None
    assert log.index("a") < min(log.index("b"), log.index("c")) and log.index("d") > max(log.index("b"), log.index("c"))
    log, _, error = order(jobs, {"b"})
    assert "d" not in log and error == "b"
assert order(8, {"b", "c"})[2] == "b"  # the first in the list, whichever failed first
try: layers.together([("a", ["b"], None), ("b", [], None)], 1)
except AssertionError: pass
else: raise SystemExit("a step before what it waits for was taken")

libraries = [("std", "s"), ("RattleLists", "l"), ("X86", "x"), ("RattleX86Words", "w"), ("Arm64", "m")]
sizes = layers.split(libraries, 1)
assert sizes == {"base": 1, "front": 2, "backend": 4, "whole": 5}
assert layers.words("o", "front", libraries, sizes) == ["--logic-hashes", "o/hashes-front", "--logic", "std=s", "--logic", "RattleLists=l"]
with tempfile.TemporaryDirectory() as at:
    def layer(text, crate="mine", reads_model=False):
        open(at + "/BUILD.bazel", "w").write(text)
        return layers.layer_of(crate, ["core"], at + "/BUILD.bazel", reads_model)
    assert layer('x(\n    logic = "//compiler:front_logic",\n)') == "front"
    named = 'x(\n    logic = "//compiler:%s",\n)'
    assert layer(named % "backend_logic") == layer("x()") == "backend" and layer(named % "new") == "whole"
    for text in ("x()", named % "front_logic", named % "backend_logic"): assert layer(text, reads_model=True) == "whole"
    assert layer("x()", "core") == "base" and layers.layer_of("mine", [], at + "/none", False) == "whole"
    # Each layer starts from nothing, or with copies from the one below, and what is there already stays.
    lines, steps = [f"{name} hash\n" for name, _ in libraries], []
    def step(layer, words, end):
        steps.append((layer, len(words) // 2 - 1, os.path.exists(f"{at}/{end}")))
        os.makedirs(f"{at}/{end}", exist_ok=True); open(f"{at}/{end}/{layer}", "w").write(layer)
    layers.check(at, libraries, sizes, lines, step, copies=False)
    assert steps == [("base", 1, False), ("front", 2, False), ("backend", 4, False), ("whole", 5, False)]
    for layer in layers.LAYERS: shutil.rmtree(layers.folder(at, layer))
    steps.clear()
    layers.check(at, libraries, sizes, lines, step, copies=True)
    assert steps == [("base", 1, False), ("front", 2, True), ("backend", 4, True), ("whole", 5, True)]
    assert open(at + "/hashes-front").read() == "".join(lines[:2])
    was = {layer: sorted(os.listdir(layers.folder(at, layer))) for layer in layers.LAYERS}
    assert was == {"base": ["base"], "front": ["base", "front"], "backend": ["backend", "base", "front"], "whole": ["backend", "base", "front", "whole"]}
    layers.check(at, libraries, sizes, lines, lambda *_: None, copies=True)
    assert was == {layer: sorted(os.listdir(layers.folder(at, layer))) for layer in layers.LAYERS}
with tempfile.TemporaryDirectory() as at:
    tree, links = at + "/tree", {"a": "/x", "b/c/d": "/y", "b/c/e": "/z", "f/g": "/w"}
    def there():
        found = {}
        for folder, folders, names in os.walk(tree):
            for n in folders + names:
                p = os.path.join(folder, n)
                if os.path.islink(p): found[os.path.relpath(p, tree)] = os.readlink(p)
                elif not os.path.isdir(p): found[os.path.relpath(p, tree)] = "a file"
        return found
    layers.link(tree, links); assert there() == links
    was = os.lstat(tree + "/b/c/d").st_ino
    os.remove(tree + "/a"); os.symlink("/other", tree + "/a"); os.remove(tree + "/b/c/e"); open(tree + "/b/c/e", "w").write("changed")
    os.makedirs(tree + "/new/x"); open(tree + "/new/x/y", "w"); os.symlink("/v", tree + "/b/more")
    del links["f/g"]; links["f"] = "/w"  # a folder becomes a link
    layers.link(tree, links); assert there() == links and not os.path.exists(tree + "/new")
    assert os.lstat(tree + "/b/c/d").st_ino == was
    del links["f"]; links["f/h"] = "/w"; layers.link(tree, links); assert there() == links
assert layers.outermost(["a/b", "a", "ab", "a/b/c", "c/d"]) == ["a", "ab", "c/d"]
print("ok")
