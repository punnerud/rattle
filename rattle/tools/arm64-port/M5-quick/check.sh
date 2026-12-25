#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -eu
bin=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
cd "$(dirname "$0")"
root=$(cd ../../.. && pwd)
work=$(mktemp -d "${TMPDIR:-/tmp}/m5.XXXXXXXX")
echo "Output $work"
runtime=$root/compiler/backend/runtime/darwin
"${ANTT:-$root/build/cargo-mac/release/antt}" check -j 1 --no-cache src
for test in wide vectors scalar-test table counts words calls memory constant compare narrow; do
    for mode in baseline quick; do
        out="$work/$test-$mode"
        set --
        if [ "$mode" = baseline ]; then set -- --baseline; else set -- --notes; fi
        "$bin" build --unproved --threads 3 --target aarch64-macos --crate-name app \
            --output "$out.o" --library-crates core core="$root/library/core/src/lib.rt" \
            app="$PWD/$test.rt,core" "$@" </dev/null
        cc -arch arm64 "$out.o" "$runtime/shim.c" "$runtime/threads.c" -o "$out"
        rc=0
        perl -e 'alarm 30; exec @ARGV or die $!' "$out" > "$out.stdout" 2> "$out.stderr" || rc=$?
        echo "$test $mode exit $rc"
        [ "$rc" = 42 ] || exit 1
    done
    for stream in stdout stderr; do
        cmp "$work/$test-baseline.$stream" "$work/$test-quick.$stream"
    done
done
# A fallback-only build passes the exit checks but lacks the two-word leaf.
python3 -B - "$work" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, "../M7-writes")
from measure import section
for mode in ("baseline", "quick"):
    text = section((Path(sys.argv[1]) / f"constant-{mode}.o").read_bytes())
    if (text[:8] == bytes.fromhex("460580d2 c0035fd6")) != (mode == "quick"):
        raise SystemExit(f"unexpected {mode} entry sequence")
PY
# Confirm the arithmetic examples also reached the flat ARM64 encoder.
python3 - "$work/words-quick.o" <<'PY'
import re
import subprocess
import sys
assembly = subprocess.check_output(["otool", "-tv", sys.argv[1]], text=True)
for name, op in (("combine", "eor"), ("mix", "orr"), ("product", "mul"), ("signed", "sxtb"),
                 ("shifts", "lsr"), ("shifts", "lsl"), ("negative", "asr"),
                 ("times", "mul"), ("rotate", "ror"),
                 *((f"{name}_{kind}{bits}", rf"cset\s+w\d+, {cond}")
                   for name in ("less", "below")
                   for kind, cond in (("i", "lt"), ("u", "lo"))
                   for bits in (8, 16)),
                 *((f"{name}{width}", op + r"\s+[wx]\d+, [wx]\d+, [wx]\d+")
                   for name, op in (("left", "lsl"), ("right", "lsr"), ("signed_right", "asr"))
                   for width in (32, 64))):
    match = re.search(rf"^app::{name}:\n((?:[0-9a-f]+\s+[^\n]+\n)+)", assembly, re.M)
    if not match:
        raise SystemExit(f"missing {name}")
    body = match[1].split("\tret")[0]
    if not re.search(rf"\s{op}\s", body) or "stp\tx29" in body:
        raise SystemExit(f"{name} did not use the expected Quick leaf lowering")
PY
# Check the first operation in each memory leaf so fallback cannot hide a gap.
python3 - "$work/memory-quick.o" <<'PY'
import re
import subprocess
import sys
assembly = subprocess.check_output(["otool", "-tv", sys.argv[1]], text=True)
for name, suffix, register in (("byte", "b", "w"), ("half", "h", "w"),
                               ("word", "", "w"), ("wide", "", "x")):
    for prefix, op in (("", "ldr"), ("put_", "str")):
        label = prefix + name
        if not re.search(rf"^app::{label}:\n[0-9a-f]+\s+{op}{suffix}\s+{register}\d+,", assembly, re.M):
            raise SystemExit(f"missing native memory operation in {label}")
PY
# Verify that the scaled memory and control-flow cases also avoided fallback.
python3 - "$work/memory-quick.o" <<'PY'
import re
import subprocess
import sys
assembly = subprocess.check_output(["otool", "-tv", sys.argv[1]], text=True)
for name, pattern in (
    ("literal_u8", r"strb\s+w16, \[x17, xzr\]"),
    ("literal_u16", r"strh\s+w\d+, \[x\d+, x\d+, lsl #1\]"),
    ("literal_u32", r"str\s+w16, \[x17, xzr\]"),
    ("literal_u64", r"str\s+x16, \[x17, xzr\]"),
    ("pick", r"ldr\s+x\d+, \[x\d+, x\d+, lsl #3\]"),
    ("put_index", r"str\s+x\d+, \[x\d+, x\d+, lsl #3\]"),
    ("signed_less", r"cset\s+w\d+, lt"),
    ("lower", r"cset\s+w\d+, ls"),
    ("branch", r"b\.(ls|hi)\s+"),
    ("loop_sum", r"b\.ne\s+"),
):
    match = re.search(rf"^app::{name}:\n((?:[0-9a-f]+[ \t]+[^\n]+\n)+)", assembly, re.M)
    if not match or "stp\tx29" in match[1] or not re.search(pattern, match[1]):
        raise SystemExit(f"expected Quick instructions in {name}")
    if name == "loop_sum":
        jumps = re.findall(r"^([0-9a-f]+)\s+b\.ne\s+0x([0-9a-f]+)", match[1], re.M)
        if not any(int(dest, 16) < int(pc, 16) for pc, dest in jumps):
            raise SystemExit("missing loop back edge")
# Force a spilled value as each comparison operand. This function has a frame.
slots = re.search(r"^app::compare_slots:\n((?:[0-9a-f]+[ \t]+[^\n]+\n)+)", assembly, re.M)
load_slot = r"ldr\s+x16, \[sp[^\]]*\]\n[0-9a-f]+\s+"
for tail in (r"cmp\s+x\d+, x16", r"cmp\s+x16, #0x4"):
    if not slots or not re.search(load_slot + tail, slots[1]):
        raise SystemExit("missing Quick comparison with a spill slot")
PY
# A constant that fits is part of the comparison, and a narrow one takes one MOVZ.
python3 - "$work/compare-quick.o" <<'PY'
import re
import subprocess
import sys
assembly = subprocess.check_output(["otool", "-tv", sys.argv[1]], text=True)
for name, pattern in (
    ("u8_2", r"mov\s+x17, #0x[0-9a-f]+\n[0-9a-f]+\s+cmn\s+w17, w\d+, lsl #24"),
    ("i16_3", r"cmn\s+w\d+, #0x1\n"),
    ("u32_1", r"cmp\s+w\d+, #0x1\n"),
    ("i32_7", r"cmn\s+w\d+, #0x1\n"),
    ("u64_5", r"cmp\s+x\d+, #0xfff, lsl #12"),
    ("i64_7", r"cmn\s+x\d+, #0x1\n"),
):
    body, = re.findall(rf"^app::{name}:\n((?:[0-9a-f]+[ \t]+[^\n]+\n)+)", assembly, re.M)
    if "stp\tx29" in body or not re.search(pattern, body):
        raise SystemExit(f"missing Quick comparison with a constant in {name}")
PY
# A 32-bit operation writes a W register, which clears the high half by itself.
python3 - "$work/narrow-quick.o" <<'PY'
import re
import subprocess
import sys
assembly = subprocess.check_output(["otool", "-tv", sys.argv[1]], text=True)
for name, op in (("add", "add"), ("sub", "sub"), ("and", "and"), ("or", "orr"), ("xor", "eor"),
                 ("mul", "mul"), ("more", "add"), ("less", "sub"), ("mask", "and"), ("low", "mov"), ("flip", "mvn")):
    body, = re.findall(rf"^app::{name}:\n((?:[0-9a-f]+[ \t]+[^\n]+\n)+)", assembly, re.M)
    if "stp\tx29" in body or not re.search(rf"\s{op}\s+w\d+, ", body) or "ubfx" in body or "tst" in body:
        raise SystemExit(f"unexpected 32-bit operation in {name}")
PY
python3 -B check-frames.py "$work"
python3 - "$work/scalar-test-quick.o" <<'PY'
import re
import subprocess
import sys
assembly = subprocess.check_output(["otool", "-tv", sys.argv[1]], text=True)
for name, patterns in {
    "exchange": [r"ldr\s+d\d+, \[x17\]", r"str\s+d\d+, \[x17\]"],
    "convert": [r"scvtf\s+d"],
    "as_int": [r"fcvtzs\s+x", r"fcmeq\s+d25"],
    "fused": [r"fmadd\s+s"],
    "single": [r"fmul\s+s", r"fadd\s+s"],
    "double": [r"fsub\s+d", r"fdiv\s+d"],
    "truncate": [r"fcvt\s+s"],
    "extend": [r"fcvt\s+d"],
    "negative_zero": [r"fmul\s+d"],
    "bits": [r"fmov\s+x"],
    "equal": [r"fcmp\s+d", r"cset\s+w\d+, vc"],
    "less": [r"fcmp\s+d"],
}.items():
    body, = re.findall(rf"^app::{name}:\n((?:[0-9a-f]+[ \t]+[^\n]+\n)+)", assembly, re.M)
    if "stp\tx29" in body or not all(re.search(p, body) for p in patterns):
        raise SystemExit(f"missing Quick floating-point instructions in {name}")
PY
python3 -B check-neon.py "$work/vectors-quick.o"
# Require Quick's product and quotient/remainder sequences in each leaf.
python3 - "$work/wide-quick.o" <<'PY'
import re
import subprocess
import sys
assembly = subprocess.check_output(["otool", "-tv", sys.argv[1]], text=True)
for name, first, second in (
    ("signed_product", "smulh", "mul"),
    ("unsigned_product", "umulh", "mul"),
    ("signed_division", "sdiv", "msub"),
    ("unsigned_division", "udiv", "msub"),
):
    match = re.search(rf"^app::{name}:\n((?:[0-9a-f]+[ \t]+[^\n]+\n)+)", assembly, re.M)
    if not match:
        raise SystemExit(f"missing {name}")
    body = match[1].split("\tret")[0]
    pair = rf"\t{first}\s+x16, x6, (x\d+)\n[0-9a-f]+\s+{second}\s+"
    pair += r"x6, x6, \1\n" if second == "mul" else r"x2, x16, \1, x6\n"
    if not re.search(pair, body) or "stp\tx29" in body:
        raise SystemExit(f"unexpected ARM64 Quick sequence in {name}")
PY
# v16 can hold live Quick values. Require the private v24 scratch for CNT.
python3 - "$work/counts-quick.o" <<'PY'
import re
import subprocess
import sys
assembly = subprocess.check_output(["otool", "-tv", sys.argv[1]], text=True)
for name, patterns in {
    "small": (r"cnt\.8b\s+v24", r"addv\.8b\s+b24"),
    "ones": (r"cnt\.8b\s+v24", r"addv\.8b\s+b24"),
    "leading": (r"clz\s+w",),
    "trailing": (r"rbit\s+x", r"clz\s+x"),
    "reverse": (r"rev\s+x",),
    "reverse32": (r"rev\s+w",),
    "pause": (r"\bisb\b",),
}.items():
    match = re.search(rf"^app::{name}:\n((?:[0-9a-f]+[ \t]+[^\n]+\n)+)", assembly, re.M)
    if not match or "stp\tx29" in match[1] or not all(re.search(p, match[1]) for p in patterns):
        raise SystemExit(f"unexpected Quick code for {name}")
PY
python3 - "$work/table-quick.o" <<'PY'
import re
import subprocess
import sys
assembly = subprocess.check_output(["otool", "-tv", sys.argv[1]], text=True)
body = assembly.split("app::choose:\n", 1)[1].split("\napp::")[0]
if not re.search(r"adr\s+x8, #12\n\w+\s+add\s+x8, x8, x6, lsl #2\n\w+\s+br\s+x8\n(?:\w+\s+b\s+0x\w+\n){8}", body):
    raise SystemExit("missing scaled ARM64 jump table")
PY
python3 -B check-packed.py
python3 - "$work/wide-quick.o" <<'PY'
import re
import subprocess
import sys
assembly = subprocess.check_output(["otool", "-tv", sys.argv[1]], text=True)
long_body = re.search(r"^app::long_division:\n((?:[0-9a-f]+[ \t]+[^\n]+\n)+)", assembly, re.M)
if not long_body or not all(re.search(rf"\s{op}\s", long_body[1]) for op in ("adcs", "ccmp", "adc")):
    raise SystemExit("missing Quick long division loop")
PY

python3 - "$work/wide-quick.o" <<'ENDPY'
import re
import subprocess
import sys
asm = subprocess.check_output(["otool", "-tv", sys.argv[1]], text=True)
for name, ops in {
    "plus": (r"cset\s+x16, lo", r"add\s+x\d+, x\d+, x16"),
    "division32": (r"udiv\s+w", r"msub\s+w"),
    "negative32": (r"sdiv\s+[wx]", r"msub\s+[wx]"),
}.items():
    body, = re.findall(rf"^app::{name}:\n((?:[0-9a-f]+[ \t]+[^\n]+\n)+)", asm, re.M)
    if not all(re.search(op, body) for op in ops):
        raise SystemExit(f"missing Quick arithmetic in {name}")
ENDPY
