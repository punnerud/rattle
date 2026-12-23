# SPDX-License-Identifier: Apache-2.0
"""Reproduce the driver's signed image using fresh Darwin objects and the retained .rto files."""
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from prelude import digest
from retained import objects

DARWIN = Path(__file__).resolve().parents[3] / "compiler/backend/runtime/darwin"
RUNTIME = ("shim", "threads")


def oldest_macos():
    """The macOS that build.sh and rattle-prove build the runtime for: 13.0, or a later one that is asked for."""
    asked = os.environ.get("MACOSX_DEPLOYMENT_TARGET", "")
    return asked if re.match(r"(1[3-9]|[2-9][0-9])(\.|$)", asked) else "13.0"


def parameters(lines):
    """Only these numeric arguments can be passed from a proof-driver manifest."""
    if len(lines) % 2:
        raise ValueError("missing validation linker option value")
    for flag, value in zip(lines[::2], lines[1::2]):
        if (flag not in ("--stack-size", "--table-space") or not re.fullmatch(r"\+?[0-9]+", value)
                or int(value) >= 2**64):
            raise ValueError("invalid validation linker option")
    return lines


def snapshot(proof):
    crates, runtime = objects(proof)
    return {
        "objects_tsv": digest(proof / "objects.tsv"),
        "objects": [{"crate": name, "sha256": digest(folder / f"{name}.rto")}
                    for name, folder in crates.items()],
        "sources": {path.name: digest(path) for path in sorted(DARWIN.glob("*.[ch]"))},
        "runtime": {name: digest(runtime / f"{name}.o") for name in RUNTIME},
    }


def reproduce(work, proof, compiler, executable, options):
    """Check linker consistency, assuming the compiler, clang and C sources."""
    options = parameters(options)
    inputs = snapshot(proof)
    crates, _ = objects(proof)
    paths = [(folder / f"{name}.rto").resolve(strict=True) for name, folder in crates.items()]
    with TemporaryDirectory(dir=work) as temp:
        fresh = Path(temp)
        native = []
        for name in RUNTIME:
            obj = fresh / f"{name}.o"
            subprocess.run(["clang", "-arch", "arm64", "-Wall", "-Werror", "-O2", "-c", DARWIN / f"{name}.c", "-o", obj],
                           env=dict(os.environ, MACOSX_DEPLOYMENT_TARGET=oldest_macos()), check=True)
            if digest(obj) != inputs["runtime"][name]:
                raise ValueError(f"cached {name}.o differs from a fresh build of the Darwin runtime")
            native.extend(["--native-object", obj])
        # Keep the same basename even if it coincides with a runtime filename.
        target = fresh / "image" / executable.name
        target.parent.mkdir()
        subprocess.run([compiler, "link", "--unproved", "--crate-name", next(reversed(crates)),
                        "--output", target, "--threads", "1", "--target", "aarch64-macos",
                        "--executable", *native, *options, *paths], check=True)
        if target.read_bytes() != executable.read_bytes():
            raise ValueError("relinked image differs from the signed executable")
        if inputs != snapshot(proof):
            raise ValueError("link inputs changed while reproducing the signed executable")
        return {"inputs": inputs, "options": options, "sha256": digest(target)}
