# SPDX-License-Identifier: Apache-2.0
"""Check a source-level correspondence and reject broken AnTT models."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

here = Path(__file__).resolve().parent
os.chdir(here)
os.nice(10)
antt = Path(os.getenv("ANTT", "../../../build/cargo-mac/release/antt")).resolve()
model = Path("src/Lib.antt").read_text()
source = Path("../../../compiler/backend/runtime/src/macos_arm64/routines.rt").read_text()


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def body(name):
    text = source.split("pub fn " + name + "(", 1)[1].split("\n}", 1)[0]
    return " ".join(re.split(r"(?m)^\{$|\{$", text, maxsplit=1)[1].split())


def layout(opening):
    name = "open_frame" if opening else "close_frame"
    pair, single = ("stp", "str_x") if opening else ("ldp", "ldr_x")
    text = body(name)
    prefix = ("w.put(runtime_words::stp_pre(FP, LR, SP, -FRAME_BYTES)); w.put(runtime_words::mov_sp(FP, SP));"
              if opening else "w.put(runtime_words::mov_reg(6, 0));")
    suffix = "" if opening else " w.put(runtime_words::ldp_post(FP, LR, SP, FRAME_BYTES)); w.put(runtime_words::RET);"
    pattern = (re.escape(prefix)
               + 2 * rf" w\.put\(runtime_words::{pair}\((\d+), (\d+), SP, (\d+)\)\);"
               + rf" w\.put\(runtime_words::{single}\((\d+), SP, (\d+)\)\);"
               + re.escape(f" for pair in 0..4u32 {{ w.put(runtime_words::{pair}_q(2 * pair, 2 * pair + 1, SP, SAVED_Q + 32 * pair as i64)); }}{suffix}"))
    match = re.fullmatch(pattern, text)
    require(match, f"review {name} sequence")
    first, second, a, third, fourth, b, fifth, c = map(int, match.groups())
    slots = {"fp": 0, "lr": 8, f"x{first}": a, f"x{second}": a+8,
             f"x{third}": b, f"x{fourth}": b+8, f"x{fifth}": c}
    for i in range(8):
        slots[f"q{i}_lo"] = 64 + 16*i
        slots[f"q{i}_hi"] = 72 + 16*i
    return slots


require("pub const FRAME_BYTES: i64 = 192;" in source.splitlines() and
        "const SAVED_Q: i64 = 64;" in source.splitlines(),
        "review layout constants")
require("frame = 192" in model.splitlines() and "q_offset i = 64 + 16 * i" in model.splitlines(),
        "review model offsets")
slots = {r: int(n) for r, n in re.findall(r"^slot (\w+) = (\d+)$", model, re.M)}
require(len(slots) == 23 and layout(True) == slots == layout(False), "source/slot mismatch")
require("open_frame(&mut w); w.put(runtime_words::movz(6, number as u32, 0)); "
        "w.call(Target::Foreign(LINUX_CALL)); close_frame(&mut w);" in body("system_call"),
        "review Darwin call boundary")

command = [antt, "check", "-j", "1", "--no-cache", "src"]
subprocess.run(command, check=True)
project = json.loads(Path("antt-project.json").read_text())
project["mounts"] = {name: str(Path(value).resolve()) for name, value in project["mounts"].items()}
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    (root/"src").mkdir()
    (root/"antt-project.json").write_text(json.dumps(project))
    for old, new, lemma in [
        ("slot q7_hi = 184", "slot q7_hi = 176", "saved_word"),
        ("frame = 192", "frame = 200", "stack"),
        ("after (kept x0)", "after (kept x1)", "across_call"),
    ]:
        require(model.count(old) == 1, "review mutation")
        (root/"src/Lib.antt").write_text(model.replace(old, new))
        run = subprocess.run(command, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        require(run.returncode == 1 and f"in `{lemma}`" in run.stdout, run.stdout[:500])
        print("Rejected", new, "in", lemma)
