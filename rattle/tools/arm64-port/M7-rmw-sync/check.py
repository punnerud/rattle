# SPDX-License-Identifier: Apache-2.0
"""Run the view proof with optional Quick instruction and pthread checks."""
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "M7-writes"))
from measure import section

# The corresponding M5-quick/atomic.rt functions and instruction indices.
SITES = {"publish": ("publish", 1), "observe": ("observe", 1),
         "atomic": ("add", 1), "bits": ("attempt", 5)}


def extract(obj):
    code = section(obj.read_bytes())
    symbols = subprocess.check_output(["nm", "-n", obj], text=True)
    entries = [(int(a, 16), name) for a, name in re.findall(
        r"^([0-9a-fA-F]+) [tT] (.+)$", symbols, re.M)]
    words = {}
    for model, (symbol, index) in SITES.items():
        start, = (a for a, name in entries if name == "atomic::" + symbol)
        end = min((a for a, _ in entries if a > start), default=len(code))
        pc = start + 4 * index
        if pc % 4 or pc + 4 > end:
            raise ValueError(f"review {symbol} layout")
        words[model], = struct.unpack_from("<I", code, pc)
    return words


def probe(work, words):
    assembly = work / "words.s"
    assembly.write_text(f"""
.text
.p2align 2
.globl _release64
_release64:
    mov x6, x1
    .long 0x{words["publish"]:08x}
    ret
.globl _acquire64
_acquire64:
    .long 0x{words["observe"]:08x}
    mov x0, x6
    ret
.globl _increment32
_increment32:
    mov w6, #1
    .long 0x{words["atomic"]:08x}
    mov w0, w16
    ret
.globl _compare8
_compare8:
    mov w16, w1
    mov w3, #17
    .long 0x{words["bits"]:08x}
    mov w0, w16
    ret
""")
    exe = work / "probe"
    subprocess.run(["clang", "-O2", "-arch", "arm64", "-Wall", "-Werror",
                    HERE / "probe.c", assembly, "-o", exe], check=True)
    subprocess.run([exe], timeout=30, check=True)


def main():
    if len(sys.argv) > 2:
        raise SystemExit("usage: check.py [quick.o]")
    os.nice(10)
    project = json.loads((HERE / "antt-project.json").read_text())
    project["mounts"] = {k: str((HERE / v).resolve()) for k, v in project["mounts"].items()}
    source = (HERE / "src/Lib.antt").read_text()
    words = extract(Path(sys.argv[1])) if len(sys.argv) == 2 else {}
    for name, word in words.items():
        source += f"\npub emitted-{name} : {word} ≡ {name}\nemitted-{name} = refl\n"

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "antt-project.json").write_text(json.dumps(project))
        (root / "src").mkdir()

        def check(text, failure=None):
            (root / "src/Lib.antt").write_text(text)
            run = subprocess.run([os.environ["ANTT"], "check", "-j", "1", "--no-cache", "src"],
                                 cwd=root, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            if failure is None:
                if run.returncode or "0 rejected, 0 with holes" not in run.stdout:
                    raise RuntimeError(run.stdout)
                print(run.stdout.splitlines()[0], flush=True)
            elif run.returncode != 1 or f"in `{failure}`" not in run.stdout:
                raise RuntimeError(f"expected rejection in {failure}: {run.stdout[:1000]}")
            else:
                print("Rejected mutation in", failure, flush=True)

        check(source)
        for old, new, failure in [
            ("release publish", "release 0xF9000006", "handoff"),
            ("acquire observe", "acquire 0xF9400006", "handoff"),
            ("receive add_acquire local prior", "receive false local prior", "history"),
            ("commit add_release prior", "commit false prior", "history"),
            ("prior.value + 1", "prior.value + 2", "history"),
            ("bits / 4194304", "0x08B0FC03 / 4194304", "cas_miss"),
            ("bits / 32768", "0x08F07C03 / 32768", "cas_hit"),
            ("        previous\n\npub cas_hit", "        (commit false previous local 17)\n\npub cas_hit", "cas_miss"),
            ("stlr first initial 1", "stlr first marked 1", "same_flag"),
            ("sampled ≤ last", "last ≤ sampled", "latest"),
        ]:
            if source.count(old) != 1:
                raise RuntimeError(old)
            check(source.replace(old, new), failure)
        for name, word in words.items():
            check(source.replace(f"{word} ≡ {name}", f"{word ^ 1} ≡ {name}"), "emitted-" + name)
        if words:
            probe(root, words)


if __name__ == "__main__":
    main()
