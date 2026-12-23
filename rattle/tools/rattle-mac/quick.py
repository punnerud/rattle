# SPDX-License-Identifier: Apache-2.0
"""Whole-source development build using the experimental native Quick compiler."""
import json
import os
from pathlib import Path
import subprocess
import sys

binary, manifest, threads, output = sys.argv[1:]
plan = json.loads(Path(manifest).read_text())
runtime = Path(__file__).resolve().parents[2] / "compiler/backend/runtime/darwin"
obj = Path(manifest).parent / (plan["program"] + ".quick.o")
roots = []
for crate in plan["rattle"]:
    if "," in crate["root"]:
        raise SystemExit("a Quick source path cannot contain a comma")
    roots.append(crate["name"] + "=" + ",".join([crate["root"], *crate["deps"]]))
subprocess.run([binary, "build", "--unproved", "--threads", threads, "--target", "aarch64-macos",
                "--crate-name", plan["program"], "--output", obj, "--library-crates",
                "core,os,access,heap,global,alloc,std", *roots], stdin=subprocess.DEVNULL, check=True)
objects = []
for crate in plan["c"]:
    for source in crate["files"]:
        target = obj.parent / f"quick-c-{len(objects)}.o"
        subprocess.run(["clang", "-arch", "arm64", "-O2", *crate["cflags"],
                        "-c", source, "-o", target], check=True)
        objects.append(target)
# C constructors may change the environment before main, which only this entry point passes on.
entry = [runtime / "entry.c", "-Wl,-e,_rattle_darwin_main"] if objects else []
# As in build.sh: `ld` crashes on 1 GiB of data without this option.
large = ["-Wl,-no_fixup_chains"] if sum(os.path.getsize(o) for o in [obj, *objects]) > 1_000_000_000 else []
subprocess.run([os.environ.get("CC", "cc"), "-arch", "arm64", "-O2", *large, obj, *objects, *entry,
                runtime / "shim.c", runtime / "threads.c", "-o", output], check=True)
