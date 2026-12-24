# SPDX-License-Identifier: Apache-2.0
"""Check the successful baseline trace's scalar allocation phases."""
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent / "M7-writes"))
from measure import section
from liveness import proof, nested
from frames import frame_proof, link_proof, branch_proof

# Each None denotes an instruction whose allocation fields AnTT checks.
prefix = [0xa9bf7bfd, 0x910003fd, None, 0xeb1b00df, 0x5400004a]
suffix = [0x910003bf, 0xa8c17bfd, 0xd65f03c0]
templates = {
    "mylib::next.thunk": (prefix + [0x14000067, 0x910000df, 0xaa0003e6, 0xd3401cc6,
                                    None, None, 0xb10004c6, None, None] + suffix, [9, 12]),
    "app::main.thunk": (prefix + [0x1400004f, 0x910000df, 0xd2800520, 0x97ffffe0,
                                  0xd3401cc6, None, None] + suffix, [10]),
}


def extract(path):
    syms = subprocess.check_output(["nm", path], text=True)
    layout = subprocess.check_output(["otool", "-l", path], text=True)
    base = int(re.search(r"sectname __text\s+segname __TEXT\s+addr (0x\w+)", layout)[1], 16)
    code = section(path.read_bytes())
    offsets = []
    control = []
    phases = []
    sequences = []
    for name, (template, starts) in templates.items():
        address, = re.findall(r"^([0-9a-f]+) [tT] " + re.escape(name) + "$", syms, re.M)
        offset = int(address, 16) - base
        if offset < 0 or offset % 4:
            raise ValueError(name)
        offsets.append(offset)
        words = struct.unpack_from(f"<{len(template)}I", code, offset)
        if any(t is not None and w != t for t, w in zip(template, words)):
            raise ValueError(f"review surrounding code for {name}")
        control.append(words[-1] if name == "mylib::next.thunk" else words[8])
        sequences.append(tuple(words[i] for i in (0, 1, 2, 6, -3, -2)))
        for i in starts:
            phases.append((words[2], words[i], words[i+1]))
    return phases, sequences, (offsets[1] + 32, offsets[0], control[1], control[0]), base


phases = [(0xd10183a6, 0xf81e83a6, 0xf85e83a6),
          (0xd10183a6, 0xf81e03a6, 0xf85e03a6),
          (0xd10143a6, 0xf81e83a6, 0xf85e83a6)]
sequences = [(*prefix[:2], sub, 0x910000df, *suffix[:2]) for sub in (phases[0][0], phases[2][0])]
trace = (0x90, 0x10, 0x97ffffe0, 0xd65f03c0)
bases = [0x100004000]
if sys.argv[1:]:
    actual = [extract(Path(arg)) for arg in sys.argv[1:]]
    if any(plan[:3] != actual[0][:3] for plan in actual):
        raise ValueError("allocation changed across artifacts")
    phases, sequences, trace, _ = actual[0]
    bases = [plan[3] for plan in actual]

os.chdir(here)
antt = Path(os.getenv("ANTT", "../../../build/cargo-mac/release/antt")).resolve()
cmd = [antt, "check", "-j", "1", "--no-cache", "src"]
project = json.loads(Path("antt-project.json").read_text())
project["mounts"] = {k: str(Path(v).resolve()) for k, v in project["mounts"].items()}
body = Path("src/Lib.antt").read_text()
for i, (sub, st, ld) in enumerate(phases):
    body += f"""
pub phase-{i} : (validate {sub} {st} {ld} ≡ true) × (registers {st} 2 ≡ 6)
phase-{i} = (refl, refl)

pub bytes-{i} : (m : Bytes) (sp value : ℕ) → local {sub} + 16 ≤ sp →
    value < 256 ^ 8 → Effects m sp {st} {ld} value
bytes-{i} m sp value room fits = effects m sp {sub} {st} {ld} value phase-{i}.0 room fits
"""
sub, st, ld = phases[0]
other, second, read = phases[1]
if sub != other:
    raise ValueError("callee frame changed between spills")
body += f"""
pub callee : (m : Bytes) (sp x y : ℕ) → local {sub} + 16 ≤ sp →
    x < 256 ^ 8 → y < 256 ^ 8 → Both m sp {st} {ld} {second} {read} x y
callee m sp x y room lo hi =
    successive m sp {sub} {st} {ld} {second} {read} x y phase-0.0 phase-1.0 omega room lo hi
"""
body += proof(phases, templates) + nested(phases) + frame_proof(phases, sequences) + link_proof(phases)
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    (root / "antt-project.json").write_text(json.dumps(project))
    (root / "src").mkdir()
    file = root / "src/Lib.antt"
    file.write_text(body)
    subprocess.run(cmd, cwd=root, check=True)
    for label, old, new, theorem in [
        ("recover FP as LR", "load 8 during (fp child inner + 8)", "load 8 during (fp child inner)", "recover_link"),
        ("scale STP by four", "8 * (128 - imm7 s.push)", "4 * (128 - imm7 s.push)", "geometry"),
        ("scale LDP by four", " + 8 * imm7 s.pop", " + 4 * imm7 s.pop", "geometry"),
        ("restore LR as FP", "restored = load 8 during (fp child inner)", "restored = load 8 during (fp child inner + 8)", "unwind"),
        ("wrong parent push", f"parent = record {{ push = {sequences[1][0]};",
         f"parent = record {{ push = {sequences[1][0] ^ 32768};", "parent-shape"),
        ("erase nested depth", "32 + depth + 16 + distance word", "32 + 16 + distance word", "physical"),
        ("reuse caller SP", "let during = written (written m inner", "let during = written (written m sp", "nested"),
        ("write into callee after return", "let final = written during sp", "let final = written during inner", "nested"),
        ("short write", "store 8 m (at_word", "store 4 m (at_word", "effects"),
        ("overwrite input", "sp next y in", "sp st y in", "successive"),
        ("same slot", f"{second} {read}", f"{st} {ld}", "callee"),
    ]:
        if label == "same slot":
            # Keep the second pair locally valid, but alias the first.
            altered = body.replace(old, new).replace(
                f"registers {second} 2", f"registers {st} 2")
        else:
            if body.count(old) != 1:
                raise ValueError("review mutation")
            altered = body.replace(old, new)
        file.write_text(altered)
        run = subprocess.run(cmd, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if run.returncode != 1 or f"in `{theorem}`" not in run.stdout:
            raise ValueError(f"{label}: {run.stdout[:500]}")
        print("Rejected", label)
    for label, position, target in [
        ("destroy argument before MOV", 0, "0"),
        ("destroy X6 before ADDS", 4, "6"),
        ("destroy saved input before LDUR", 3, f"(tag (frame {phases[2][0]}) {st})"),
        ("destroy X6 at return", 10, "6"),
    ]:
        broken = body + f"""
pub clobber : (state : Map) (x : ℕ) →
    agree live-{position} state (λ k. cond (eqb k {target}) x (state k))
clobber state x = dead_write live-{position} state {target} x refl
"""
        file.write_text(broken)
        run = subprocess.run(cmd, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if run.returncode != 1 or "in `clobber`" not in run.stdout:
            raise ValueError(f"{label}: {run.stdout[:500]}")
        print("Rejected", label)
    for label, words in [
        ("reload before store", (sub, ld, st)),
        ("misaligned frame", (sub ^ (8 << 10), st, ld)),
        ("alias frame pointer", (sub, 0xf80003a6, 0xf84003a6)),
        ("past frame", (sub, 0xf81003a6, 0xf85003a6)),
        ("different reload", (sub, st, ld ^ (8 << 12))),
        ("wrong register", (sub, st ^ 1, ld ^ 1)),
    ]:
        a, b, c = words
        file.write_text(body.replace(f"validate {sub} {st} {ld}", f"validate {a} {b} {c}", 1)
                        .replace(f"registers {st} 2", f"registers {b} 2", 1))
        run = subprocess.run(cmd, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if run.returncode != 1 or "in `phase-0`" not in run.stdout:
            raise ValueError(f"{label}: {run.stdout[:500]}")
        print("Rejected", label)
    steps = here.parent / "M7-steps"
    config = json.loads((steps/"antt-project.json").read_text())
    project["mounts"].update({k: str((steps/v).resolve()) for k, v in config["mounts"].items()})
    project["mounts"]["A64Steps"] = str(steps)
    project["native-extensions"] = config["native-extensions"]
    (root / "antt-project.json").write_text(json.dumps(project))
    imports = "from A64Steps use State, execute, resume, target26, at\nfrom std.Option use some\n"
    full = imports + body
    pc, entry, bl, ret = trace
    for i, base in enumerate(sorted(set(bases))):
        absolute = (base + pc, base + entry, bl, ret)
        full += branch_proof(phases, absolute).replace("return_to_caller", f"return_to_caller-{i}")
    file.write_text(full)
    subprocess.run(cmd, cwd=root, check=True)
    for label, old, new in [
        ("lose BL link", "((s.pc + 4) % (2 ^ 64)) in", "(s.pc % (2 ^ 64)) in"),
        ("replace RET with NOP", f"resume leaving {ret}", "resume leaving 0xD503201F"),
    ]:
        mutated = full.replace(old, new, 1)
        file.write_text(mutated)
        run = subprocess.run(cmd, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if run.returncode != 1 or "in `return_to_caller-0`" not in run.stdout:
            raise ValueError(f"{label}: {run.stdout[:500]}")
        print("Rejected", label)
print(f"Validated {len(phases)} phases from {len(sys.argv)-1} native files")
