# SPDX-License-Identifier: Apache-2.0
"""Check Rattle's LC_DYLD_INFO_ONLY pointer runs on the signed M7 fixture."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from fixup_facts import commands, decode, require, theorem, fixup_source, stream_source, HERE


def reference(exe):
    log = subprocess.check_output(["xcrun", "dyld_info", "-fixups", exe], text=True)
    result = []
    for line in log.splitlines():
        fields = line.split()
        if "rebase" in fields:
            require(len(fields) == 5 and fields[3] == "rebase", "unexpected dyld_info output")
            result.append((int(fields[2], 16), int(fields[4], 16)))
    return sorted(result)


def verify(rows, data):
    config = json.loads((HERE.parent/"M7-steps/antt-project.json").read_text())
    config["mounts"] = {k: str((HERE.parent/"M7-steps"/v).resolve()) for k,v in config["mounts"].items()}
    config["name"] = "Fixups"
    config["mounts"]["DarwinMemory"] = str(HERE.parent/"M7-memory")
    config["mounts"]["DarwinFrame"] = str(HERE.parent/"M7-frame-preservation")
    src = """pub mod Entries
from Fixups.Entries use ordered, ptr, perform, replay, raw, Contents, Pointer
from std.Bool use true
from std.List use List, [], ◌∷◌
from Fixups.Entries use Safe, safe-run, SafeData, safe-data, fixed-entries, child-pointer, caller-pointer, pointer-end, adjust
from DarwinMemory use load, Bytes
from Prim.Native.Nat use ℕ, ◌+◌, ◌≤◌, ◌^◌, ◌%◌
from std.Path use ◌≡◌, refl

pub entries : (m : Bytes) (z : ℕ) → pointer-end + z ≤ 2 ^ 64 → z % 8 ≡ 0 →
    (load 8 (fixed-entries m z) (0x100028000 + z) ≡ 0x100004010 + z)
    × (load 8 (fixed-entries m z) (0x100028010 + z) ≡ 0x100004070 + z)
entries m z fits aligned = (child-pointer m z fits aligned, caller-pointer m z fits aligned)
"""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/"antt-project.json").write_text(json.dumps(config))
        (root/"src").mkdir()
        (root/"src/Entries.antt").write_text(stream_source(data))
        path = root/"src/Lib.antt"
        path.write_text(src + "".join(theorem(f"slot-{i}", row) for i, row in enumerate(rows)))
        cmd = [os.environ["ANTT"], "check", "-j", "1", "--no-cache", "--no-advice", path]
        subprocess.run(cmd, check=True, timeout=180)
        mutants = {}
        for label, index, value in [("wrong-slot", 0, rows[0][0]+8),
                                    ("outside-text", 1, rows[0][3]),
                                    ("past-run", 8, 0),
                                    ("wrong-file", 10, rows[0][10]+8)]:
            row = list(rows[0])
            row[index] = value
            mutants[label] = theorem(label, row)
        variables = [row for row in rows if row[3] != row[11]]
        for label, index, move in [("outside-data", 1, lambda row: row[3]),
                                   ("before-data", 1, lambda row: row[2]-8)]:
            for row in variables[:1]:
                row = list(row)
                row[index] = move(row)
                mutants[label] = theorem(label, row)
        mutants["swapped"] = """
pub swapped : (m : Bytes) (z : ℕ) → pointer-end + z ≤ 2 ^ 64 → z % 8 ≡ 0 →
    load 8 (fixed-entries m z) (0x100028000 + z) ≡ 0x100004070 + z
swapped m z fits aligned = child-pointer m z fits aligned
"""
        mutants["double-slide"] = """
pub double-slide : (m : Bytes) (z : ℕ) → pointer-end + z ≤ 2 ^ 64 → z % 8 ≡ 0 →
    load 8 (adjust (fixed-entries m z) (0x100028010 + z) z) (0x100028010 + z) ≡ 0x100004070 + z
double-slide m z fits aligned = caller-pointer m z fits aligned
"""
        for label, indices in [("duplicate", (0, 0)), ("reversed", (1, 0)),
                               ("late-constant", (-2, -3))]:
            pair = " ∷ ".join(f"ptr {rows[i][0]} {rows[i][1]}" for i in indices)
            mutants[label] = f"""
pub {label} : ordered 0 pointer-end ({pair} ∷ []) ≡ true
{label} = refl
"""
        mutants["unadjusted"] = """
pub unadjusted : (m : Bytes) (lo hi z : ℕ) (ps : List Pointer) →
    ordered lo hi ps ≡ true → hi + z ≤ 2 ^ 64 → Contents m z 0 ps →
    Contents (perform raw m z ps) z z ps
unadjusted m lo hi z ps ok fits words = replay m lo hi z ps ok fits words
"""
        path.write_text(src + "".join(mutants.values()))
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        log = res.stdout + res.stderr
        require(res.returncode == 1 and all(f"in `{name}`" in log for name in mutants), log[:800])


def main(exe):
    subprocess.run(["codesign", "-v", exe], check=True)
    data = exe.read_bytes()
    segments, stream = commands(data)
    rows = decode(stream, segments, data)
    require([row[:2] for row in rows] == reference(exe), "rebase disagreement")
    require({0x100004010, 0x100004070} <= {row[1] for row in rows}, "missing trace targets")
    for bad in (b"\x12"+stream[1:], b"\x11\x22\x80", b"\x11\x21\0\x51\0",
                b"\x11\x22\0\x60\xff\x7f\0", stream.rstrip(b"\0"), stream+b"\x51"):
        try:
            decode(bad, segments, data)
        except ValueError:
            continue
        raise ValueError("bad stream accepted")
    # A different valid text target still violates the specific trace.
    bad = bytearray(data)
    where = rows[-1][10]
    bad[where:where+8] = rows[-2][1].to_bytes(8, "little")
    try:
        fixup_source(bad)
    except ValueError as err:
        require(str(err) == "unexpected __DATA entries", str(err))
    else:
        raise ValueError("wrong caller target accepted")
    verify(rows, data)
    print(f"{len(rows)} rebases match dyld_info and pass AnTT, rejected six streams, wrong caller and the wrong claims")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: check.py SIGNED_TRACE_EXECUTABLE")
    main(Path(sys.argv[1]))
