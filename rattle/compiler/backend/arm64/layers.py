# SPDX-License-Identifier: Apache-2.0
"""For prove.py: the logic in layers, and steps side by side.

A step reads only the layer of its crate, so an edit to the ARM64 model leaves the steps of the library and of most
of the compiler as they were. The layers are upstream's: `linux_logic` in bazel/BUILD.bazel, then `front_logic` and
the whole in compiler/BUILD.bazel. Each layer is checked from nothing, unless COPY_LAYERS=1: then it starts from a
copy of the one below, as `checked_logic` in bazel/proofs.bzl does. A crate in too low a layer is refused, since it
can't import what it needs."""
import os, re, subprocess, sys, threading

LAYERS = ("base", "front", "whole")
COPIES = os.environ.get("COPY_LAYERS") == "1"
# The first library about a processor ends `front`.
PROCESSORS = ("Arm64", "X86")


def split(libraries, base):
    """How many of the libraries each layer has. `base` counts those of bazel's own lists."""
    front = next(i for i, (name, _) in enumerate(libraries) if name in PROCESSORS)
    assert base <= front
    return dict(zip(LAYERS, (base, front, len(libraries))))


def layer_of(crate, library, build):
    """The layer that the crate's own BUILD.bazel names. What we don't know gets the whole."""
    if crate in library: return "base"
    named = re.findall(r'\n    logic = "([^"]*)"', open(build).read()) if os.path.exists(build) else []
    return "front" if named == ["//compiler:front_logic"] else "whole"


def folder(out, layer): return f"{out}/logic-{layer}"


def words(out, layer, libraries, sizes):
    """The options that name a layer's libraries."""
    named = [w for name, at in libraries[:sizes[layer]] for w in ("--logic", f"{name}={at}")]
    return ["--logic-hashes", f"{out}/hashes-{layer}", *named]


def check(out, libraries, sizes, lines, step, copies=COPIES):
    """Checks each layer, with `copies` over a copy of the one below. `lines` has each library's line for the list of hashes."""
    below = None
    for layer in LAYERS:
        open(f"{out}/hashes-{layer}", "w").write("".join(lines[:sizes[layer]]))
        to = folder(out, layer)
        # A layer that is there stays: the compiler refuses it if it was made from other files.
        if copies and below and not os.path.exists(to): subprocess.run(["cp", "-cR" if sys.platform == "darwin" else "-R", below, to], check=True)
        step(layer, words(out, layer, libraries, sizes), os.path.basename(to))
        below = to


def together(tasks, jobs):
    """Runs tasks, each (name, names that it waits for, function), at most `jobs` at once.

    The first in the list that is ready goes first, so with one job it is the list's own order. After a failure
    nothing new starts, and the error of the first failed task in the list is raised."""
    names = [name for name, _, _ in tasks]
    assert len(set(names)) == len(names)
    for i, (name, waits, _) in enumerate(tasks):
        missing = set(waits) - set(names[:i])
        assert not missing, f"{name} waits for {missing}, not before it"
    waiting, done, failed, change = list(tasks), set(), {}, threading.Condition()

    def worker():
        while True:
            with change:
                while True:
                    if failed or not waiting: return
                    ready = next((t for t in waiting if done.issuperset(t[1])), None)
                    if ready: break
                    change.wait()
                waiting.remove(ready)
            name, _, do = ready
            try: do()
            except BaseException as error:
                with change: failed[name] = error; change.notify_all()
                return
            with change: done.add(name); change.notify_all()

    workers = [threading.Thread(target=worker) for _ in range(jobs)]
    for w in workers: w.start()
    for w in workers: w.join()
    for name in names:
        if name in failed: raise failed[name]
    assert len(done) == len(tasks)
