#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""imports.py: `rattle link --executable` refuses a program that dyld wouldn't start, and names what is missing.

RATTLE_BIN is the compiler. It has to have `--allow-missing-imports`, and to run on a Mac."""
import os, subprocess, sys, tempfile
from pathlib import Path

RATTLE = os.environ.get("RATTLE_BIN", "rattle")
DARWIN = Path(__file__).resolve().parents[3] / "compiler/backend/runtime/darwin"
C = {
    "strong": "extern int absent_here(void); int (*used)(void) = absent_here;",
    "second": "extern int absent_here(void), absent_too(void); int (*others[])(void) = {absent_here, absent_too};",
    "weak": "extern int absent_here(void) __attribute__((weak_import)); int (*unused)(void) = absent_here;",
    "present": "#include <stdio.h>\nint (*put)(const char *) = puts;",
    "definition": "int absent_here(void) { return 0; }",
}
# The C files, more options, and what is said of each symbol. No message means that it links and gives 42.
CASES = [
    (["present"], [], []),
    (["weak"], [], []),
    (["strong", "definition"], [], []),
    (["strong"], [], ["strong.o refers to `_absent_here`"]),
    # The first that needs it is named, once.
    (["weak", "second", "strong"], [], ["second.o refers to `_absent_here`", "second.o refers to `_absent_too`"]),
    (["strong"], ["--allow-missing-imports"], None),
]


def main(work):
    def run(*words):
        return subprocess.run([str(it) for it in words], cwd=work, stdin=subprocess.DEVNULL, capture_output=True, text=True)

    def must(*words):
        result = run(*words)
        if result.returncode:
            sys.exit(f"{words}: {result.stderr}")

    for name, text in C.items():
        (work / f"{name}.c").write_text(text)
        must("cc", "-arch", "arm64", "-c", f"{name}.c")
    for name in ("shim", "threads"):
        must("cc", "-arch", "arm64", "-O2", "-c", DARWIN / f"{name}.c")
    (work / "main.rt").write_text("fn main() -> u8 { 42 }\n")
    target = ["--target", "aarch64-macos", "--crate-name", "app"]
    must(RATTLE, "object", *target, "--baseline", "--output", "app.rto", "main.rt")
    faults = 0
    for index, (files, options, messages) in enumerate(CASES):
        native = [word for name in ["shim", "threads", *files] for word in ("--native-object", f"{name}.o")]
        out = work / f"case-{index}"
        linked = run(RATTLE, "link", *target, "--unproved", "--executable", *options, *native, "--output", out, "app.rto")
        if messages:
            said = [line for line in linked.stderr.splitlines() if line.startswith("error: ")]
            right = linked.returncode == 1 and not out.exists() and len(said) == len(messages)
            right = right and all(line.startswith(f"error: {it}, which no object defines") for line, it in zip(said, messages))
        else:
            status = run(out).returncode if linked.returncode == 0 else None
            # dyld stops a program that lacks a symbol.
            right = status == 42 if messages == [] else status is not None and status < 0
        if not right:
            faults += 1
            print(f"FAULT {files} {options}: exit {linked.returncode}, {linked.stderr!r}")
    print(f"imports: {len(CASES)} links, {faults} faults")
    return faults


with tempfile.TemporaryDirectory() as folder:
    sys.exit(bool(main(Path(folder))))
