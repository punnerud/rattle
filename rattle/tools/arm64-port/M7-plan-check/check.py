# SPDX-License-Identifier: Apache-2.0
"""Validate the Darwin GPR fixture and reject invalid plans."""
import json
import os
import re
import sys
from pathlib import Path
import subprocess
import tempfile

os.chdir(Path(__file__).resolve().parent)
os.nice(10)
antt = Path(os.getenv("ANTT", "../../../build/cargo-mac/release/antt")).resolve()
command = [antt, "check", "-j", "1", "--no-cache", "src"]
subprocess.run(command, check=True)
model = Path("src/Lib.antt").read_text()
project = json.loads(Path("antt-project.json").read_text())
project["mounts"] = {k: str(Path(v).resolve()) for k, v in project["mounts"].items()}

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    (root / "src").mkdir()
    (root / "antt-project.json").write_text(json.dumps(project))
    for old, new in [
        ("unique r j && unique s j", "unique r j"),
        ("ltb (r j) 31", "ltb (r j) 32"),
        ("eqb (sp % 16) 0", "eqb (sp % 8) 0"),
    ]:
        if model.count(old) != 1:
            raise ValueError("review mutation")
        (root / "src/Lib.antt").write_text(model.replace(old, new))
        bad = subprocess.run(command, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if bad.returncode != 1 or "in `checked`" not in bad.stdout:
            raise ValueError(bad.stdout[:500])
        print("Rejected weakened check:", new)

    runtime = Path("../../../compiler/backend/runtime/src/macos_arm64")
    source = (runtime/"routines.rt").read_text()
    words = (runtime/"words.rt").read_text()
    frame, = map(int, re.findall(r"pub const FRAME_BYTES: i64 = (\d+);", source))
    fp, = map(int, re.findall(r"pub const FP: u32 = (\d+);", words))
    lr, = map(int, re.findall(r"pub const LR: u32 = (\d+);", words))
    if frame != 192 or "const SAVED_Q: i64 = 64;" not in source:
        raise ValueError("review frame")
    for marker in ("stp_pre(FP, LR, SP, -FRAME_BYTES)", "ldp_post(FP, LR, SP, FRAME_BYTES)"):
        if marker not in source:
            raise ValueError(marker)

    def extract(name, pair, single):
        body = source.split("pub fn " + name + "(", 1)[1].split("\n}", 1)[0]
        entries = [(fp, 0), (lr, 8)]
        for a, b, byte in re.findall(r"runtime_words::" + pair + r"\((\d+), (\d+), SP, (\d+)\)", body):
            entries.extend([(int(a), int(byte)), (int(b), int(byte)+8)])
        for a, byte in re.findall(r"runtime_words::" + single + r"\((\d+), SP, (\d+)\)", body):
            entries.append((int(a), int(byte)))
        if len(entries) != 7 or any(b % 8 or b >= 64 for _, b in entries):
            raise ValueError("review GPR slots")
        return entries

    plan = extract("open_frame", "stp", "str_x")
    if plan != extract("close_frame", "ldp", "ldr_x"):
        raise ValueError("spills and reloads disagree")
    if len(sys.argv) == 2:
        if plan != [(29, 0), (30, 8), (0, 16), (1, 24), (2, 32), (4, 40), (5, 48)]:
            raise ValueError("review native fixture offsets")
        # The native checker also validates the adjacent SIMD area and instruction order.
        subprocess.run([sys.executable, "-B", "../M7-darwin/native.py", sys.argv[1]], check=True)

    def mapping(values):
        expr = "0"
        for i, value in reversed(list(enumerate(values))):
            expr = f"cond (eqb i {i}) {value} ({expr})"
        return f"(λ i. {expr})"

    cases = model.replace("use ◌≡◌", "use refl, ◌≡◌").replace("false, not", "false, cond, not")
    regs = [reg for reg, byte in plan]
    slots = [byte // 8 for reg, byte in plan]
    for name, sp, r, s, result in [
        ("wrapper", 4096, regs, slots, "true"),
        ("collision", 4096, regs, [slots[1], *slots[1:]], "false"),
        ("duplicate", 4096, [regs[1], *regs[1:]], slots, "false"),
        ("past", 4096, regs, [frame // 8, *slots[1:]], "false"),
        ("small", frame - 16, regs, slots, "false"),
        ("unaligned", 4095, regs, slots, "false"),
        ("wide", 2**64, regs, slots, "false"),
        ("special", 4096, [31, *regs[1:]], slots, "false"),
    ]:
        cases += f"\npub {name} : check {sp} {frame//16} {len(r)} {mapping(r)} {mapping(s)} ≡ {result}\n{name} = refl\n"
    (root / "src/Lib.antt").write_text(cases)
    subprocess.run(command, cwd=root, check=True)
    print("Validated the 7-register Darwin layout and rejected 7 invalid plans")
