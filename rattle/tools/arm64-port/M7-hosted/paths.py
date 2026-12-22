#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Observe both Darwin _enter dispatches on a reentrant and a foreign thread."""
import argparse
from pathlib import Path
import struct
import subprocess
import tempfile

from check import HERE, image, transitive
import mixed
import selection

FIX = HERE / "paths"


def expected(names, text):
    def require(pc, *words):
        if any(text[pc + 4*i] != w for i, w in enumerate(words)):
            raise ValueError(f"unexpected frame or probe at {pc:#x}")

    def call(pc, target):
        delta = target - pc
        if delta % 4 or not -(2**27) <= delta < 2**27:
            raise ValueError("BL displacement")
        require(pc, 0x94000000 | ((delta//4) & 0x3ffffff))

    adapter = names["helper::exported::adapter"]
    body = names["helper::exported"]
    probe = names["helper::observed::adapter"]
    enter = names["_enter"]
    for pc in (adapter + 120, body, probe + 112):
        require(pc, 0xa9bf7bfd, 0x910003fd)  # stp fp,lr; mov fp,sp
    call(adapter + 232, body)
    call(body + 336, probe)
    call(probe + 148, names["_observed"])
    require(names["_observed"], 0xf94003a9, 0xf9400129, 0xf9400520, 0xd65f03c0)
    for offset in (0x9c, 0x184):
        require(enter + offset, 0xd63f0100)
    direct = enter + 0xa0 - names["_exported"]
    borrowed = enter + 0x188 - names["_exported"]
    return direct, borrowed, borrowed, direct


def verify(path):
    subprocess.run(["codesign", "-v", path], check=True)
    names, text = image(path)
    wanted = expected(names, text)
    # Reject broken frame, probe and dispatch encodings offline. Never run
    # the frame walk against a binary with an unexpected prologue.
    for pc in (names["helper::exported::adapter"] + 120, names["helper::exported"],
               names["helper::observed::adapter"] + 112, names["_observed"] + 8,
               names["_enter"] + 0x9c, names["_enter"] + 0x184):
        corrupt = dict(text)
        corrupt[pc] ^= 1
        try:
            expected(names, corrupt)
        except ValueError:
            continue
        raise ValueError(f"accepted corrupt instruction at {pc:#x}")
    mixed.verify(path)
    selection.verify(names, text)
    result = subprocess.run([path], timeout=20, capture_output=True)
    if result.returncode != 42 or result.stderr or len(result.stdout) != 32:
        raise ValueError(result)
    actual = struct.unpack("<4Q", result.stdout)
    if actual != wanted:
        raise ValueError(f"observed {actual}, expected {wanted}")
    print("Saved LR minus &_exported:", [hex(value) for value in actual])


def build(compiler, work):
    objects = []
    sources = (transitive.RUNTIME/"shim.c", transitive.RUNTIME/"threads.c",
               mixed.FIX/"bridge.c", FIX/"bridge.c")
    for i, path in enumerate(sources):
        obj = work/f"{i}.o"
        subprocess.run(["cc", "-arch", "arm64", "-O2", "-c", path, "-o", obj], check=True)
        objects.extend(["--native-object", obj])
    path = work/"probe"
    subprocess.run([compiler, "build", "--threads", "1", "--target", "aarch64-macos",
                    "--crate-name", "app", "--output", path, "--whole-program", "-O3",
                    "--unproved", "--executable", *objects,
                    "--library-crates", "helper", f"helper={FIX/'helper.rt'}",
                    f"app={FIX/'app.rt'},helper"], cwd=work, check=True, timeout=60)
    verify(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        build(args.compiler.resolve(), Path(directory))
