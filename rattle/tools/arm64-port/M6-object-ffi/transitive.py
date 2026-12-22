#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Exercise main → C → exported Rattle function → private Rattle dependency.

Run python3 -B transitive.py /path/to/rattle-aarch64-macos on Apple Silicon.
Use --expect-missing only to reproduce the archive24 reachability bug.
Add --library-crates to exercise a helper named as a library in the source build.
The serialized-bodies control must retain all dependencies. The import-only
case also checks a C call reached via a helper without any Rattle export.
Two module paths then import the same C function, each used in turn.
"""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

RUNTIME = Path(__file__).resolve().parents[3] / "compiler/backend/runtime/darwin"
APP = """unsafe extern "C" { safe fn invoke(seed: u64) -> u64; }
fn main() -> u8 { if invoke(21) == 42 { 42 } else { 1 } }
"""
CLIENT = """#include <stdint.h>
extern uint64_t exported(uint64_t);
uint64_t invoke(uint64_t x) { return exported(x); }
"""
PLAIN = """#[inline(never)]
fn double(x: u64) -> u64 { x * 2 }
#[inline(never)]
#[unsafe(no_mangle)]
pub extern "C" fn exported(x: u64) -> u64 { double(x) }
"""
TYPED = """struct Amount { value: u64 }
#[inline(never)]
fn double(x: Amount) -> u64 { let Amount { value } = x; value * 2 }
#[inline(never)]
#[unsafe(no_mangle)]
pub extern "C" fn exported(x: u64) -> u64 { double(Amount { value: x }) }
"""


IMPORTED = """unsafe extern "C" { safe fn invoke(seed: u64) -> u64; }
#[inline(never)]
pub fn read(x: u64) -> u64 { invoke(x) }
"""
MIXED = """unsafe extern "C" {
    safe fn invoke(seed: u64) -> u64;
    safe fn unrelated(seed: u64) -> u64;
}
#[inline(never)]
pub fn read(x: u64) -> u64 { invoke(x) }
#[inline(never)]
pub fn never(x: u64) -> u64 { unrelated(x) }
"""
SHARED = """mod first {
    unsafe extern "C" { pub safe fn invoke(seed: u64) -> u64; }
}
mod second {
    unsafe extern "C" { pub safe fn invoke(seed: u64) -> u64; }
}
#[inline(never)]
pub fn read(x: u64) -> u64 { LIVE::invoke(x) }
#[inline(never)]
pub fn never(x: u64) -> u64 { DEAD::invoke(x) }
"""
READ = """fn main() -> u8 { if helper::read(21) == 42 { 42 } else { 1 } }
"""
IMPORT_CLIENT = """#include <stdint.h>
uint64_t invoke(uint64_t x) { return x * 2; }
"""


def item_id(name):
    # compiler/base/src/item.rt appends 0xff after each path component.
    value = 0xcbf29ce484222325
    for part in ("helper", name):
        for byte in part.encode() + b"\xff":
            value = ((value ^ byte) * 0x100000001b3) & 0xffffffffffffffff
    return value


def check(compiler, work, expect_missing, library, expect_unused_import):
    def run(*args, status=0):
        result = subprocess.run(args, cwd=work, timeout=60, capture_output=True, text=True,
                                stdin=subprocess.DEVNULL, env={**os.environ, "RATTLE_NATIVE_TRACE": "1"})
        if result.returncode != status or result.stdout:
            raise ValueError((args, result.returncode, result.stdout, result.stderr))
        return result.stderr

    def step(action, crate, out, *args, status=0):
        return run(compiler, action, "--threads", "1", "--target", "aarch64-macos",
                   "--crate-name", crate, "--output", out, *args, status=status)

    def execute(name, trace, dependency):
        if f" helper::{dependency}\n" not in trace or f"native-arm64 missing helper::{dependency}" in trace:
            raise ValueError(f"lost transitive helper in {name}: {trace}")
        run("codesign", "-v", name)
        run(work/name, status=42)

    runtime = ["--unproved", "--executable"]
    for path in (RUNTIME/"shim.c", RUNTIME/"threads.c"):
        obj = path.stem+".o"
        run("cc", "-arch", "arm64", "-O2", "-c", path, "-o", obj)
        runtime.extend(["--native-object", obj])
    flags = ["--whole-program", "-O3", "--notes"]
    cases = [
        ("plain", PLAIN, f"hash: {item_id('double')}"),
        ("typed", TYPED, f"no codegen interface declares the item {item_id('Amount'):016x}"),
        ("import", IMPORTED, f"hash: {item_id('read')}"),
    ]
    extra = ["--library-crates", "helper"] if library else []
    for label, source, error in cases:
        imported = label == "import"
        dependency = "read" if imported else "double"
        (work/"app.rt").write_text(READ if imported else APP)
        (work/"client.c").write_text(IMPORT_CLIENT if imported else CLIENT)
        run("cc", "-arch", "arm64", "-O2", "-c", "client.c", "-o", label+".o")
        native = [*runtime, "--native-object", label+".o"]
        src = label+".rt"
        (work/src).write_text(source)
        # Full serialized summaries provide a control for the source-only path.
        step("interface", "helper", label+".rti", "--codegen-output", label+".rtc", src)
        step("bodies", "helper", label+".rtb", src)
        step("bodies", "app", label+"-app.rtb", "--interface", label+".rti",
             "--codegen-interface", label+".rtc", "app.rt")
        trace = step("object", "app", label+".rto", *flags, label+"-app.rtb", label+".rtb")
        step("link", "app", label+"-merged", *native, label+".rto")
        execute(label+"-merged", trace, dependency)

        out = label+"-direct"
        trace = step("build", "app", out, *flags, *native, *extra, "helper="+src, "app=app.rt,helper",
                     status=1 if expect_missing else 0)
        if expect_missing:
            if error not in trace or (work/out).exists():
                raise ValueError((label, trace))
            print(label, "serialized bodies passed, reproduced missing dependency", error)
        else:
            execute(out, trace, dependency)
            print(label, "serialized bodies and source both returned 42")
            if imported:
                trace = step("build", "app", "missing", *flags, *runtime, *extra, "helper="+src,
                             "app=app.rt,helper", status=1)
                if "refers to `_invoke`, which no object defines" not in trace or (work/"missing").exists():
                    raise ValueError("missing live import did not fail as expected: "+trace)

    # Same import declaration, but nothing reaches read(). Remove the C
    # implementation entirely. Strict linking must no longer require it.
    (work/"unused.rt").write_text("fn main() -> u8 { 42 }\n")
    broken = expect_missing or expect_unused_import
    trace = step("build", "app", "unused", *flags, *runtime, *extra, "helper=import.rt",
                 "app=unused.rt,helper", status=1 if broken else 0)
    if broken:
        if "refers to `_invoke`, which no object defines" not in trace or (work/"unused").exists():
            raise ValueError(trace)
        print("Reproduced unnecessary import of _invoke")
    else:
        run("codesign", "-v", "unused")
        run(work/"unused", status=42)
        print("Unused declaration required no C implementation")

    if expect_missing:
        return  # The old selector already lost read() in the import-only case.
    # A live C call selects the hosted route. The unused declaration in
    # the same crate must still be pruned before strict import resolution.
    (work/"mixed.rt").write_text(MIXED)
    (work/"read.rt").write_text(READ)
    trace = step("build", "app", "mixed", *flags, *runtime, "--native-object", "import.o",
                 *extra, "helper=mixed.rt", "app=read.rt,helper",
                 status=1 if expect_unused_import else 0)
    if expect_unused_import:
        if "refers to `_unrelated`, which no object defines" not in trace or (work/"mixed").exists():
            raise ValueError(trace)
        print("Reproduced unnecessary import of _unrelated beside live _invoke")
    else:
        execute("mixed", trace, "read")
        print("Live and unused imports in the same crate returned 42")

    if expect_unused_import:
        return
    # The C symbol must survive even though one of its adapters does not.
    # Reverse the call sites without changing declaration order.
    for live, dead in [("first", "second"), ("second", "first")]:
        source = SHARED.replace("LIVE::", live+"::").replace("DEAD::", dead+"::")
        (work/"shared.rt").write_text(source)
        inputs = ["helper=shared.rt", "app=read.rt,helper"]
        trace = step("build", "app", live, *flags, *runtime, "--native-object", "import.o",
                     *extra, *inputs)
        if f" helper::{live}::invoke\n" not in trace or f" helper::{dead}::invoke\n" in trace:
            raise ValueError(f"wrong import wrappers retained for {live}: {trace}")
        execute(live, trace, "read")
        missing = live+"-missing"
        trace = step("build", "app", missing, *flags, *runtime, *extra, *inputs, status=1)
        if "refers to `_invoke`, which no object defines" not in trace or (work/missing).exists():
            raise ValueError(f"lost shared C symbol for {live}: {trace}")
    print("Each live wrapper kept the shared symbol and dropped its unused sibling")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--expect-missing", action="store_true", help="require the archive24 failure")
    parser.add_argument("--library-crates", action="store_true", help="mark helper as a library crate")
    parser.add_argument("--expect-unused-import", action="store_true",
                        help="require the historical unresolved unused C import")
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        check(options.compiler.resolve(), Path(temp), options.expect_missing, options.library_crates,
              options.expect_unused_import)
