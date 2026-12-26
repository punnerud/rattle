#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Tests of show.py on small programs. The printed instructions are compared with lldb's disassembly."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent

CALLS = """fn add(a: u64, b: u64) -> u64 {
    a + b
}

fn sum(n: u64) -> u64 {
    let mut total = 0u64;
    let mut i = 0;
    while i < n {
        total = add(total, i);
        i += 1;
    }
    total
}

fn main() -> u8 {
    sum(10) as u8
}
"""

TYPES = """#[derive(Drop)]
struct Point { x: i32, y: i32 }

#[derive(Drop)]
enum Shape { Dot(Point), Line(Point, Point) }

fn length(s: &Shape) -> i32 {
    match s {
        Shape::Dot(_) => 0,
        Shape::Line(a, b) => (b.x - a.x) + (b.y - a.y),
    }
}

fn main() -> u8 {
    let s = Shape::Line(Point { x: 1, y: -2 }, Point { x: 5, y: 7 });
    length(&s) as u8
}
"""

PLACE = """use std::panic::Location;

#[track_caller]
fn line() -> u32 {
    Location::caller().line()
}

fn ask() -> u32 {
    line()
}

fn main() -> u8 {
    ask() as u8
}
"""

failed = []


def check(name, ok, detail=""):
    print(("ok    " if ok else "FAIL  ") + name)
    if not ok:
        failed.append(name)
        print(detail[:2000])


def show(folder, *args):
    run = subprocess.run([sys.executable, "-B", str(HERE / "show.py"), *args], cwd=folder, capture_output=True, text=True)
    return run.returncode, run.stdout, run.stderr


def printed(text):
    """[(address, instruction name)] of the assembly in an output."""
    return [(int(a, 16), op) for a, op in re.findall(r"(?:^|\| )(1[0-9a-f]{8})  (\S+)", text.split("\nMIR,")[0], re.M)]


def independent(program, function):
    run = subprocess.run(["lldb", "--batch", "-o", f"target create {program}", "-o", f"disassemble -n {function}"],
                         capture_output=True, text=True)
    return [(int(a, 16), op) for a, op in re.findall(r"\[0x([0-9a-f]+)\] <\+\d+>:\s+(\S+)", run.stdout)]


def compare(folder, source, function, extra=()):
    code, out, err = show(folder, source, function, "--work", str(folder / ("work-" + source)), *extra)
    check(f"{source} {function}: shown", code == 0, out + err)
    program = folder / ("work-" + source) / "baseline" / "program"
    ours, theirs = printed(out), independent(program, function.split(" ")[0])
    check(f"{source} {function}: same instructions as lldb ({len(ours)})", bool(ours) and ours == theirs,
          f"ours {ours[:8]}\nlldb {theirs[:8]}")
    return out, program


def main():
    folder = Path(tempfile.mkdtemp(prefix="show-asm-test-", dir=os.environ.get("TMPDIR"))).resolve()
    for name, text in (("calls.rt", CALLS), ("types.rt", TYPES), ("place.rs", PLACE)):
        (folder / name).write_text(text)

    out, program = compare(folder, "calls.rt", "calls::sum")
    check("calls are named", re.search(r"^calls: .*calls::add", out, re.M), out)
    check("the loop's MIR", "loop {" in out and "call calls::add(" in out, out)
    addresses = [a for a, _ in printed(out)]
    back = [int(t, 16) for a, t in re.findall(r"(1[0-9a-f]{8})  b(?:\.\w+)? 0x(1[0-9a-f]+)", out) if int(t, 16) <= int(a, 16)]
    check("the loop jumps back inside the function", any(t in addresses for t in back), out)
    check("nothing mapped is said plainly", "mapped:    nothing." in out, out)

    out, _ = compare(folder, "types.rt", "types::length")
    check("a match, with type names", "switch _" in out and "types::Shape" in out, out)

    code, out, err = show(folder, "calls.rt", "nowhere", "--work", str(folder / "work-calls.rt"))
    check("a function that isn't there", code == 1 and "there is no function `nowhere`" in err, out + err)

    code, out, err = show(folder, str(program), "calls::sum")
    check("a built program alone: assembly only", code == 0 and "generator: not known" in out and "MIR," not in out, out + err)
    code, out, err = show(folder, str(program), "calls::sum", "--source", "calls.rt", "--work", str(folder / "work-match"))
    check("a built program with its source", code == 0 and "the same as a new baseline build" in out and "MIR," in out, out + err)
    (folder / "other").mkdir()
    (folder / "other/calls.rt").write_text(CALLS.replace("i += 1;", "i += 2;"))
    code, out, err = show(folder, str(program), "calls::sum", "--source", "other/calls.rt", "--work", str(folder / "work-other"))
    check("another source isn't shown", code == 0 and "generator: not known" in out and "MIR," not in out, out + err)

    stripped = folder / "stripped"
    shutil.copy(program, stripped)
    subprocess.run(["strip", str(stripped)], check=True, capture_output=True)
    code, out, err = show(folder, str(stripped), "calls::sum")
    check("a stripped program is refused", code == 1 and "no symbols" in err, out + err)

    code, out, err = show(folder, "place.rs", "place::ask", "--work", str(folder / "work-place.rs"))
    noted = "reads as source line 9" in out
    check("a source position: noted on its line, or said to be absent", code == 0 and (noted or "mapped:    nothing." in out), out + err)
    print("      (a position was found)" if noted else "      (no position in this compiler's code)")

    work = folder / "work-o3"
    code, out, err = show(folder, "calls.rt", "calls::main", "--generator", "o3", "--work", str(work))
    if code:
        check("O3: this compiler can't build it, and nothing is shown", not out and "O3 build failed" in err, out + err)
    else:
        check("O3 is marked", "NOT MAPPED" in out and "reads as source" not in out, out)
        code, out, err = show(folder, str(work / "o3/program"), "calls::main", "--source", "calls.rt", "--work",
                              str(folder / "work-o3-program"))
        check("an O3 program gets no source or MIR", code == 0 and "generator: not known" in out and "MIR," not in out, out + err)

    if failed:
        print(f"{len(failed)} failed; the files are in {folder}")
        return 1
    shutil.rmtree(folder)
    print("all passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
