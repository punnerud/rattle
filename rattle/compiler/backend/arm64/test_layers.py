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

libraries = [("std", "s"), ("RattleLists", "l"), ("Arm64", "m"), ("X86", "x")]
sizes = layers.split(libraries, 1)
assert sizes == {"base": 1, "front": 2, "whole": 4}
assert layers.words("o", "front", libraries, sizes) == ["--logic-hashes", "o/hashes-front", "--logic", "std=s", "--logic", "RattleLists=l"]
with tempfile.TemporaryDirectory() as at:
    def layer(text, crate="mine"):
        open(at + "/BUILD.bazel", "w").write(text)
        return layers.layer_of(crate, ["core"], at + "/BUILD.bazel")
    assert layer('x(\n    logic = "//compiler:front_logic",\n)') == "front"
    for other in ('x(\n    logic = "//compiler:backend_logic",\n)', "x()", 'x(\n    logic = "//compiler:new",\n)'): assert layer(other) == "whole"
    assert layer("x()", "core") == "base" and layers.layer_of("mine", [], at + "/none") == "whole"
    # Each layer starts from nothing, or with copies from the one below, and what is there already stays.
    lines, steps = [f"{name} hash\n" for name, _ in libraries], []
    def step(layer, words, end):
        steps.append((layer, len(words) // 2 - 1, os.path.exists(f"{at}/{end}")))
        os.makedirs(f"{at}/{end}", exist_ok=True); open(f"{at}/{end}/{layer}", "w").write(layer)
    layers.check(at, libraries, sizes, lines, step, copies=False)
    assert steps == [("base", 1, False), ("front", 2, False), ("whole", 4, False)]
    for layer in layers.LAYERS: shutil.rmtree(layers.folder(at, layer))
    steps.clear()
    layers.check(at, libraries, sizes, lines, step, copies=True)
    assert steps == [("base", 1, False), ("front", 2, True), ("whole", 4, True)]
    assert open(at + "/hashes-front").read() == "".join(lines[:2])
    was = {layer: sorted(os.listdir(layers.folder(at, layer))) for layer in layers.LAYERS}
    assert was == {"base": ["base"], "front": ["base", "front"], "whole": ["base", "front", "whole"]}
    layers.check(at, libraries, sizes, lines, lambda *_: None, copies=True)
    assert was == {layer: sorted(os.listdir(layers.folder(at, layer))) for layer in layers.LAYERS}
print("ok")
