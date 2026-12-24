# SPDX-License-Identifier: Apache-2.0
"""Check against the same slide model used in the native Mach-O fixture."""
import json
import os
from pathlib import Path
import re
import shutil
import signal
import struct
import sys
import subprocess
import tempfile

here = Path(__file__).resolve().parent
if len(sys.argv) > 3:
    raise SystemExit("usage: check.py [executable [verdict.mir]]")
if len(sys.argv) >= 2:
    sys.path.insert(0, str(here.parent / "M7-writes"))
    from measure import section

    exe = Path(sys.argv[1])
    model = (here / "Trace.antt").read_text()
    fields = {name: int(n, 16) for name, n in
              re.findall(r"^([a-z-]+) = (0x[0-9A-F]+)$", model, re.M)}
    syms = subprocess.check_output(["nm", exe], text=True)
    layout = subprocess.check_output(["otool", "-l", exe], text=True)
    base = int(re.search(r"sectname __text\s+segname __TEXT\s+addr (0x\w+)", layout)[1], 16)
    code = section(exe.read_bytes())
    for name, start in [("app::main.thunk", fields["call-pc"] - 32),
                        ("mylib::next.thunk", fields["entry"]),
                        ("_overflow", fields["handler"])]:
        addr, = re.findall(r"^([0-9a-f]+) [tT] " + re.escape(name) + "$", syms, re.M)
        if int(addr, 16) != start:
            raise ValueError(f"unexpected address of {name}")
    for pc, word in [(fields["handler"], fields["trap-word"]),
                     (fields["call-pc"] - 4, fields["literal"]),
                     (fields["call-pc"], fields["bl"]),
                     (fields["entry"] + 44, fields["adds"]),
                     (fields["entry"] + 64, fields["ret"])]:
        if pc < base or struct.unpack_from("<I", code, pc-base)[0] != word:
            raise ValueError(f"unexpected instruction at {pc:#x}")
    pattern = r"some (0x[0-9A-F]{8})"
    frame = re.findall(pattern, model.split("pub frame-words :")[1])
    increment = (here.parent / "M7-mir-step/Lib.antt").read_text()
    inner = re.findall(pattern, increment.split("pub sequence :")[1])
    if len(frame) != 9 or len(inner) != 7:
        raise ValueError("review frame and increment proof layout")
    # B.GE skips this direct branch only when the stack guard succeeds.
    observed = struct.unpack_from("<17I", code, fields["entry"] - base)
    expected = frame[:5] + [hex(fields["jump"])] + frame[5:6] + inner + frame[6:]
    if observed != tuple(int(w, 16) for w in expected):
        raise ValueError("native frame or arithmetic sequence changed")
    caller_offset = fields["call-pc"] - 32 - fields["entry"]
    caller = struct.unpack_from("<15I", code, fields["entry"] - base + caller_offset)
    extra = re.findall(pattern, model.split("pub outer-words :")[1].split("pub frame-words :")[0])
    expected_main = (frame[:2] + extra[:1] + frame[3:5] + extra[1:] + frame[5:6]
                     + [hex(fields["literal"]), hex(fields["bl"])] + inner[1:4] + frame[6:])
    if caller != tuple(int(w, 16) for w in expected_main):
        raise ValueError("native app::main frame or continuation changed")
    print("Matched 15 caller and 17 callee instructions and the overflow trap", flush=True)

mir = here.parent / "M7-mir-step"
sys.path.insert(0, str(mir))
if len(sys.argv) == 3:
    from boundary import item_id, read_verdict

    limits, items = read_verdict(Path(sys.argv[2]).read_bytes())
    if limits != struct.pack("<I", 128):
        raise ValueError("unexpected verdict limits")

    def function(name):
        record = items.get(item_id(name))
        if not record or record[:2] != ("function", name):
            raise ValueError(f"missing verdict function {name!r}")
        return record[2]

    main_body = function(b"app::main")
    next_body = function(b"mylib::next")
    print("Composing both packed functions from the verdict", flush=True)
else:
    from test_boundary import APP, LIB
    main_body, next_body = APP[22:], LIB[24:]

# Reuse the M7-mir-step recognizer with the existing Increment sibling.
payload = (mir / "Payload.antt").read_text()
payload = payload.replace("pub mod Increment\n", "").replace("MirStep.Increment", "Composed.Increment")
# In this project the final instantiation lives in Trace, so these names
# are imported by the parent module.
payload = payload.replace("byte-overflow, encoding, result", "byte-overflow, result")
payload = payload.replace("from std.Path use refl, ◌≡◌", "from std.Path use ◌≡◌")


def payload_source(main, library):
    return payload + f"""
abbrev pub main-bytes : List ℕ
main-bytes = [ {", ".join(map(str, main))} ]

abbrev pub next-bytes : List ℕ
next-bytes = [ {", ".join(map(str, library))} ]
"""


steps = here.parent / "M7-steps"
config = json.loads((steps / "antt-project.json").read_text())
config["name"] = "RelocCompose"
config["mounts"]["A64Steps"] = "."
config["mounts"] = {k: str((steps / v).resolve()) for k, v in config["mounts"].items()}
with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp)
    (folder / "antt-project.json").write_text(json.dumps(config))
    src = folder / "src"
    src.mkdir()
    shutil.copyfile(here.parent / "M7-path/slide.antt", src / "Slide.antt")

    common = (here.parent / "M7-reloc-compose/Lib.antt").read_text()
    body = (here / "Trace.antt").read_text()
    (src / "Lib.antt").write_text(common)
    config["mounts"]["RelocCompose"] = str(folder)
    config["name"] = "Composed"
    project = folder / "trace"
    project.mkdir()
    (project / "antt-project.json").write_text(json.dumps(config))
    src = project / "src"
    src.mkdir()
    shutil.copyfile(here.parent / "M7-mir-step/Lib.antt", src / "Increment.antt")
    shutil.copyfile(here.parent / "M7-flags/src/Lib.antt", src / "Flags.antt")
    packed = src / "Payload.antt"
    packed.write_text(payload_source(main_body, next_body))
    path = src / "Lib.antt"
    path.write_text(body)
    cmd = [os.environ["ANTT"], "check", "--no-cache", "-j", "1", src]
    subprocess.run(cmd, check=True)
    # Keep all native words unchanged and substitute one MIR byte.
    for label, index, offset in [("caller argument", 0, 47), ("callee mode", 1, 37)]:
        bodies = [bytearray(main_body), bytearray(next_body)]
        bodies[index][offset] ^= 1
        packed.write_text(payload_source(*bodies))
        bad = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if bad.returncode != 1 or "in `verified-return`" not in bad.stdout:
            raise ValueError(f"expected rejection of {label}: {bad.stdout[:500]}")
        print(f"Rejected mutation: {label}", flush=True)
    packed.write_text(payload_source(main_body, next_body))
    for label, old, new, theorem in [
        ("reload caller LR from FP", "lr = outer (fp + 8)", "lr = outer fp", "nested"),
        ("decode MOVZ with wrong shift", "literal / 32", "literal / 64", "caller"),
        ("load X30 from the X29 slot", "lr = m (fp + 8)", "lr = m fp", "restore"),
        ("post-index SP by 8", "sp = fp + 16", "sp = fp + 8", "restore"),
        ("overwrite saved X30", "put input (fp - 32)", "put input (fp + 8)", "restore"),
        ("replace breakpoint with NOP", "trap-word = 0xD4200000", "trap-word = 0xD503201F", "trap-encoding"),
        ("wrong overflow target", "handler = 0x1000041C0", "handler = 0x1000041C4", "overflow-edge"),
    ]:
        if body.count(old) != 1:
            raise ValueError(f"review mutation: {label}")
        path.write_text(body.replace(old, new))
        bad = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if bad.returncode != 1 or f"in `{theorem}`" not in bad.stdout:
            raise ValueError(f"expected rejection of {label}: {bad.stdout[:500]}")
        print(f"Rejected mutation: {label}", flush=True)

if len(sys.argv) >= 2:
    # Run only the matched words. Preserve the PC-relative distance to BRK.
    distance = fields["handler"] - fields["entry"]
    if not 4 * len(observed) <= distance <= 4096 or distance % 4:
        raise ValueError("unexpected overflow stub layout")
    if not 4 * len(observed) <= caller_offset <= distance - 4 * len(caller):
        raise ValueError("invalid caller location")
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "guard.s"
        probe = Path(tmp) / "guard"
        words = ", ".join(map(hex, observed))
        source.write_text(f"""
.text
.globl _main
_main:
    stp x27, x30, [sp, #-16]!
    cmp w0, #1
    mov x9, #112
    mov x10, #111
    csel x9, x9, x10, eq
    mov x27, sp
    sub x27, x27, x9
    mov x0, #41
    bl Lentry
    mov x0, x6
    ldp x27, x30, [sp], #16
    ret
Lentry:
    .long {words}
    .space {caller_offset - 4 * len(observed)}
Lcaller:
    .long {", ".join(map(hex, caller))}
    .space {distance - caller_offset - 4 * len(caller)}
    .long {hex(fields["trap-word"])}
""")
        subprocess.run(["clang", "-arch", "arm64", source, "-o", probe], check=True)
        for args, expected_status in [([], 42), (["short"], -signal.SIGTRAP)]:
            status = subprocess.run([probe, *args], timeout=10).returncode
            if status != expected_status:
                raise ValueError(f"guard returned {status}, expected {expected_status}")
        print("Native guard returned 42 with 112 bytes and raised SIGTRAP with 111")

        nested = source.read_text().replace("bl Lentry", "bl Lcaller")
        for size, expected_status in [(208, 42), (207, -signal.SIGTRAP), (95, -signal.SIGTRAP)]:
            source.write_text(nested.replace("mov x9, #112", f"mov x9, #{size}"))
            subprocess.run(["clang", "-arch", "arm64", source, "-o", probe], check=True)
            status = subprocess.run([probe], timeout=10).returncode
            if status != expected_status:
                raise ValueError(f"nested guard at {size} returned {status}")
        print("Nested caller returned 42 with 208 bytes and trapped at 207 and 95")
