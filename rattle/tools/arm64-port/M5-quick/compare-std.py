# SPDX-License-Identifier: Apache-2.0
"""Exercise the actual assembler and std, including C-only thread cleanup roots."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from collections import Counter

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "M7-writes"))
from measure import section

root = Path(__file__).resolve().parents[3]
parser = argparse.ArgumentParser()
parser.add_argument("compiler")
parser.add_argument("--atomic", action="store_true")
parser.add_argument("--prove-atomics", action="store_true",
                    help="check emitted atomic operations with AnTT and run the thread probes")
parser.add_argument("--require-quick", action="store_true", help="fail on any fallback note")
parser.add_argument("--native-o3", action="store_true", help="compare whole-program ARM64 O3 with baseline")
parser.add_argument("--keep-encoders", action="store_true",
                    help="preserve five real encoder bodies as calls in a temporary source copy")
args = parser.parse_args()
if args.keep_encoders and not args.native_o3:
    parser.error("--keep-encoders requires --native-o3")
if args.native_o3 and (args.require_quick or args.atomic):
    parser.error("--native-o3 is for the assembler comparison only")
if args.prove_atomics and not args.atomic:
    parser.error("--prove-atomics requires --atomic")
atomic = args.atomic
fixture = Path(__file__).with_name("atomic.crates") if atomic else root / "tools/arm64-port/M7-compact/test.crates"
runtime = root / "compiler/backend/runtime/darwin"
work = Path(tempfile.mkdtemp(prefix="quick-std."))
print(work, flush=True)
subprocess.run([sys.executable, root / "tools/rattle-mac/crates.py", "plan",
                fixture, root / "library", work], check=True)
lines = (work / "rattle.crates").read_text().splitlines()
if args.native_o3:
    sys.path.insert(0, str(root / "tools/arm64-port/M6-native"))
    import assembler
    if args.keep_encoders:
        assembler.keep_encoders(lines, work)
        print("Diagnostic variant with non-inlined encoder calls", flush=True)
roots = [name + "=" + ",".join(rest) for name, *rest in (line.split() for line in lines)]
outputs = []
for mode in ("native" if args.native_o3 else "quick", "baseline"):
    obj = work / (mode + ".o")
    flags = ["--baseline"] if mode == "baseline" else ["--notes"]
    if mode == "native":
        flags.extend(["-O3", "--whole-program"])
    built = subprocess.run([args.compiler, "build", "--unproved", "--threads", "3", "--target", "aarch64-macos",
                    "--crate-name", "atomic" if atomic else "compact", "--output", obj, "--library-crates",
                    "core,os,access,heap,global,alloc,std", *flags, *roots],
                   stdin=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                   env={**os.environ, "RATTLE_NATIVE_TRACE": "1"} if mode == "native" else None)
    (work / (mode + ".log")).write_text(built.stderr)
    if built.returncode:
        sys.stderr.write(built.stderr)
        built.check_returncode()
    if mode == "native":
        selected = re.findall(r"native selection, (\d+) optimized machine functions", built.stderr)
        if len(selected) != 1:
            raise SystemExit("missing native selector report")
        print(selected[0], "native replacements", flush=True)
        names = assembler.diagnostics(built.stderr, int(selected[0]))
        if args.keep_encoders:
            assembler.check_encoders(obj, names, work, runtime)
    if mode == "quick":
        marker = " is left to the baseline generator ("
        counts = Counter(line.split(marker, 1)[1].removesuffix(")")
                         for line in built.stderr.splitlines() if marker in line)
        print(sum(counts.values()), "fallback notes")
        for reason, count in counts.most_common():
            print(f"  {count:4d}  {reason}")
    subprocess.run(["cc", "-arch", "arm64", obj, runtime / "shim.c", runtime / "threads.c",
                    "-o", work / mode], check=True)
    result = subprocess.run([work / mode], check=True, timeout=30, capture_output=True)
    outputs.append((result.stdout, result.stderr))
    size = len(section((work / mode).read_bytes()))
    print(mode, len(roots), "crates passed,", size, "__text bytes", flush=True)
if outputs[0] != outputs[1]:
    raise SystemExit("program output differs")

if atomic:
    notes = (work / "quick.log").read_text()
    assembly = subprocess.check_output(["otool", "-tv", work / "quick.o"], text=True)
    for name, opcode in {"publish": "stlr", "observe": "ldar", "add": "ldaddal",
                         "replace": "swpalh", "attempt": "casalb", "sequential": "swpal"}.items():
        match = re.search(rf"^atomic::{name}:\n((?:[0-9a-f]+[ \t]+[^\n]+\n)+)", assembly, re.M)
        if not match or not re.search(rf"\s{opcode}\s", match[1]) or f"`atomic::{name}` is left" in notes:
            raise SystemExit(f"missing Quick {opcode} in {name}")

    if args.prove_atomics:
        for suite in ("M7-fetch-add", "M7-rmw-sync", "M7-arm-events"):
            # Only this check also reads the executable that was linked from the object.
            linked = ["--linked", work / "quick"] if suite == "M7-arm-events" else []
            subprocess.run([sys.executable, "-B", root / "tools/arm64-port" / suite / "check.py",
                            *linked, work / "quick.o"], check=True)

if args.require_quick and counts:
    raise SystemExit("Quick unexpectedly fell back to baseline")
