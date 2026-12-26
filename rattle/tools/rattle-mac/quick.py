# SPDX-License-Identifier: Apache-2.0
"""Whole-source build with native Quick, or with the level after OUTPUT, such as -O3."""
import json
import os
from pathlib import Path
import subprocess
import sys

import c_halves

binary, manifest, threads, output, *level = sys.argv[1:]
plan = json.loads(Path(manifest).read_text())
runtime = Path(__file__).resolve().parents[2] / "compiler/backend/runtime/darwin"
obj = Path(manifest).parent / (plan["program"] + (".o3.o" if level else ".quick.o"))
roots = []
for crate in plan["rattle"]:
    if "," in crate["root"]:
        raise SystemExit("a source path cannot contain a comma here")
    roots.append(crate["name"] + "=" + ",".join([crate["root"], *crate["deps"]]))
subprocess.run([binary, "build", "--unproved", *level, "--threads", threads, "--target", "aarch64-macos",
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
# The runtime's C files, each only if something names one of its functions.
built = {}
for name in c_halves.HALVES:
    built[name] = obj.parent / f"quick-{name}.o"
    subprocess.run(["clang", "-arch", "arm64", "-O2", "-c", runtime / name, "-o", built[name]], check=True)
if entry:
    built["entry.c"] = obj.parent / "quick-entry.o"
    subprocess.run(["clang", "-arch", "arm64", "-O2", "-c", runtime / "entry.c", "-o", built["entry.c"]], check=True)
    entry = [built["entry.c"], "-Wl,-e,_rattle_darwin_main"]
halves = []
for half, symbol, asker in c_halves.need(*(str(built[name]) for name in c_halves.HALVES),
                                         [str(obj), *map(str, objects), *map(str, entry[:1])]):
    print(f"rattle-mac: C half: {half}, asked for by {symbol} in {asker}", file=sys.stderr)
    halves.append(built[half])
large = subprocess.run([Path(__file__).with_name("large-link.sh"), obj, *objects], stdout=subprocess.PIPE, text=True)
if large.returncode:
    raise SystemExit(f"this build can't link this program: build it without {'--native-o3' if level else '--quick'}")
subprocess.run([os.environ.get("CC", "cc"), "-arch", "arm64", "-O2", "-Werror=unguarded-availability-new", *large.stdout.split(), obj,
                *objects, *entry, *halves, "-o", output], check=True)
route = c_halves.route(*(str(built[name]) for name in c_halves.HALVES), output)
print(f"rattle-mac: route: {route}{' own-C' if objects else ''}", file=sys.stderr)
