#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the hosted ninth u64 argument from helper::read through Apple's C ABI."""
import argparse
from itertools import combinations
import json
import re
from pathlib import Path
import subprocess
import tempfile

from check import HERE, check, fill, image, transitive

FIX = HERE / "ninth"
TEMPLATE = (FIX / "Stack.antt.in").read_text()
# Exact nonrelocated words in execution order, including the branch around
# each overflow path. Bind relative destinations separately to linked symbols.
WORDS = """
a9bf7bfd 910003fd d10083a6 eb1b00df 5400004a overflow 910000df aa0003e6
f81e83a6 d10183ff eb3b63ff 5400004a overflow d2800020 d2800041 d2800062
d2800083 d28000a4 d28000c5 d28000e6 f90003e6 d2800106 f90007e6 f85e83a6
f9000be6 adapter f81e03a6 910183ff f85e03a6 910003bf a8c17bfd d65f03c0
d10283ff f9000be0 f9000fe1 f90013e2 f90017e3 f9001be4 f9001fe5 f90023e6
f90027e7 f9004be8 f9004ff3 9e660006 f9002be6 9e660026 f9002fe6 9e660046
f90033e6 9e660066 f90037e6 9e660086 f9003be6 9e6600a6 f9003fe6 9e6600c6
f90043e6 9e6600e6 f90047e6 910283e7 a9bf7bfd 910003fd 928003e6 ab1d00c6
f27cecc6 eb1b00df 5400004a overflow 910000df f94008e6 f90003e6 f85700e0
f85780e1 f85800e2 f85880e3 f85900e4 f85980e5 f94000e6 f94004e7 leaf
9102c3a7 f9000be0 f9400be6 f85f80f3 910003bf a8c17bfd 910283ff d65f03c0
f94003e0 d65f03c0
""".split()


def register_proofs():
    # Build proof terms from the store sequence in the statement. The kernel
    # checks the terms against independent C reload offsets in that statement.
    writes = re.findall(r"let m(\d+) = store 8 m\d+ (.*?) in", TEMPLATE.split("relay m0")[0])
    slots = [312, 208, 216, 224, *range(64, 128, 8), 192, 200,
             *range(128, 192, 8), 32, 40, 0]
    proofs = []
    for reg, slot in enumerate([64, 72, 80, 88, 96, 104, 208, 216]):
        steps = []
        for i in range(24, -1, -1):
            index, args = writes[i]
            if int(index) != i + 1:
                raise ValueError("unexpected store order")
            if slots[i] == slot:
                steps.append(f"roundtrip 8 m{i} (b + {slot}) {reg+1} omega")
                break
            side = "load_before" if slot < slots[i] else "load_after"
            steps.append(f"{side} 8 8 m{i} {args} (b + {slot}) omega")
        proofs.append(" ∙\n     ".join(steps))
    return TEMPLATE.replace("REGISTER_PROOFS", ",\n     ".join(proofs))


def symbolic_proof():
    # The same adapter words, starting at an arbitrary incoming stack.
    # Slot numbers guide the proof only. Addresses in the statement come
    # from the instruction fields, checked against these hints by AnTT.
    template = (FIX / "Symbolic.antt.in").read_text()
    run = []
    stores = []

    def save(slot, address, value):
        m = 4 + len(stores)
        args = f"(b + {address}) {value}"
        stores.append((slot, args))
        run.append(f"let m{m+1} = store 8 m{m} {args} in")

    for i, slot in enumerate([*range(64, 128, 8), 192, 200]):
        save(slot, f"(48 + scaled W{33+i})", f"(x (rt W{33+i}))")
    for i in range(8):
        save(128 + 8*i, f"(48 + scaled W{44+2*i})", f"(d (rn W{43+2*i}))")
    save(32, "32", "(x (rt W60))")
    save(40, "40", "(x (rt2 W60))")
    run.append("let arriving = load 8 m24 (b + (208 + scaled W69)) in")
    save(0, "scaled W70", "arriving")
    run.append("let foreign = load 8 m25 (b + scaled W88) in")
    save(16, "scaled W81", "foreign")

    def recover(memory, slot, reg=None, initial=None):
        steps = []
        for i in reversed(range(memory - 4)):
            where, args = stores[i]
            if where == slot:
                if reg is None:
                    raise ValueError("unexpected stack overlap")
                steps.append(f"roundtrip 8 m{i+4} (b + {slot}) (x {reg}) (bits {reg})")
                break
            side = "load_before" if slot < where else "load_after"
            steps.append(f"{side} 8 8 m{i+4} {args} (b + {slot}) omega")
        else:
            if initial is None:
                raise ValueError("missing register save")
            steps.append(initial)
        return " ∙\n     ".join(steps)

    args = [recover(25, 64 + 8*i, reg=i) for i in range(6)]
    args.extend([recover(25, 208, initial="seventh"), recover(25, 216, initial="eighth")])
    restored = [recover(26, slot, reg=reg) for slot, reg in [(200, 19), (32, 29), (40, 30)]]
    return (template.replace("RUN", "\n    ".join(run))
            .replace("SENT", recover(24, 224, initial="ninth"))
            .replace("ARGUMENTS", ",\n     ".join(args))
            .replace("PRESERVED", ",\n     ".join(restored)))


def certificate(path):
    names, text = image(path)
    helper = names["helper::read"]
    targets = {"adapter": names["helper::ninth::adapter"], "leaf": names["_ninth"],
               "overflow": names["_overflow"]}
    pcs = [base + i*4 for base, count in
           ((helper, 32), (targets["adapter"], 56), (targets["leaf"], 2))
           for i in range(count)]
    if len(set(pcs)) != 90 or any(pc % 4 or pc >= 2**64 - 4 for pc in pcs):
        raise ValueError("invalid linked ranges")
    raw = [text[pc] for pc in pcs]
    guards = []
    for i, (pc, word) in enumerate(zip(pcs, WORDS, strict=True)):
        if word in targets:
            dest = targets[word]
            op = 10 if word == "overflow" else 74
            guards.extend([f"(W{i} / 33554432 ≡ {op})",
                           f"({pc} + 4 * (W{i} % 67108864) ≡ {dest})"])
        else:
            guards.append(f"Exact W{i} 0x{word}")
    # Keep each block small for the kernel and for diagnostic locations.
    source = ""
    for i in range(0, len(guards), 8):
        chunk = guards[i:i+8]
        source += f"pub words{i} : " + " × ".join(chunk) + "\n"
        source += f"words{i} = (" + ", ".join(["refl"]*len(chunk)) + ")\n\n"
    return fill(source + register_proofs() + "\n" + symbolic_proof(), raw), raw


def verify(path):
    base = (HERE / "src/Lib.antt").read_text()
    project = json.loads((HERE / "antt-project.json").read_text())
    for key, dep in project["mounts"].items():
        project["mounts"][key] = str((HERE / dep).resolve())
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "src").mkdir()
        (root / "antt-project.json").write_text(json.dumps(project))
        source, raw = certificate(path)
        check(root, base + "\n" + source)

        # Bypass the exact word guards to challenge the flow theorem itself.
        bad = {}
        block = register_proofs().split("\npub relay :")[1]
        block = "pub relay :" + block
        for label, index, mask in [
            ("caller", 24, 3 << 10),    # [sp+16] -> [sp+8]
            ("eighth", 69, 3 << 10),    # [x7+16] -> [x7+8]
            ("out", 70, 1 << 10),       # C argument at [sp+8]
            ("leaf", 88, 1 << 10),      # C reads [sp+8]
            ("result", 82, 1 << 10),    # X6 from [sp+24] instead of [sp+16]
        ]:
            changed = raw.copy()
            changed[index] ^= mask
            name = "bad-" + label
            bad[name] = fill(block.replace("relay", name), changed)
        # Exchange immediate fields only, preserving the MOVZ destinations.
        for a, b in combinations([13, 14, 15, 16, 17, 18, 19, 21], 2):
            changed = raw.copy()
            delta = (raw[a] ^ raw[b]) & (65535 << 5)
            changed[a] ^= delta
            changed[b] ^= delta
            name = f"bad-swap-{a}-{b}"
            bad[name] = fill(block.replace("relay", name), changed)
        nested = TEMPLATE[TEMPLATE.index("pub nested :"):].split("\n\n")[0]
        bad["bad-room"] = nested.replace("nested", "bad-room").replace("352 ≤ sp", "336 ≤ sp")
        passing = TEMPLATE[TEMPLATE.index("pub passing :"):].split("\n\n")[0]
        wrong = raw.copy()
        wrong[69] ^= 1
        bad["bad-reg"] = fill(passing.replace("passing", "bad-reg"), wrong)
        check(root, base + "\n" + "\n".join(bad.values()), bad)

        # Independently challenge the suffix without the caller's MOVZs,
        # the concrete relay, or the exact-word guards. Each mutation
        # preserves the instruction class.
        suffix = symbolic_proof()
        block = suffix[suffix.index("pub symbolic :"):]
        suffix_bad = {}
        for label, changes in [
            ("sources", [(33, 1), (34, 1)]),      # swap X0 and X1 saves
            ("reloads", [(71, 8 << 12), (72, 8 << 12)]),
            ("stack", [(77, 1 << 10), (78, 1 << 10)]),
            ("ninth", [(69, 3 << 10)]),
            ("cslot", [(70, 1 << 10)]),
            ("leaf", [(88, 1 << 10)]),
            ("answer", [(82, 1 << 10)]),
            ("x19", [(42, 1)]),
            ("fp", [(60, 1)]),
            ("lr", [(60, 2 << 10)]),
        ]:
            changed = raw.copy()
            for index, mask in changes:
                changed[index] ^= mask
            name = "bad-symbolic-" + label
            suffix_bad[name] = fill(block.replace("symbolic", name), changed)
        check(root, base + "\n" + "\n".join(suffix_bad.values()), suffix_bad)


def build(compiler, work):
    def run(*args, status=0):
        result = subprocess.run(args, cwd=work, timeout=60, capture_output=True, text=True)
        if result.returncode != status or result.stdout:
            raise ValueError((args, result.returncode, result.stdout, result.stderr))

    objects = []
    for path in (transitive.RUNTIME/"shim.c", transitive.RUNTIME/"threads.c"):
        obj = path.stem + ".o"
        run("cc", "-arch", "arm64", "-O2", "-c", path, "-o", obj)
        objects.extend(["--native-object", obj])
    ordered = (FIX/"helper.rt").read_text()
    for name, flags, status, swap in [
        ("ninth", [], 42, None),
        ("eighth", ["-DWRONG_ARGUMENT"], 1, None),
        ("ordered", ["-DCHECK_ALL"], 42, None),
        ("swap12", ["-DCHECK_ALL"], 1, (1, 2)),
        ("swap67", ["-DCHECK_ALL"], 1, (6, 7)),
        ("swap78", ["-DCHECK_ALL"], 1, (7, 8)),
    ]:
        source = ordered
        if swap:
            a, b = swap
            source = ordered.replace(f"{a}, {b},", f"{b}, {a},")
            if source == ordered:
                raise ValueError("missing permutation")
        (work/"helper.rt").write_text(source)
        run("cc", "-arch", "arm64", "-O2", *flags, "-c", FIX/"ninth.c", "-o", name+".o")
        run(compiler, "build", "--threads", "1", "--target", "aarch64-macos",
            "--crate-name", "app", "--output", name, "--whole-program", "-O3",
            "--unproved", "--executable", *objects,
            "--native-object", name+".o", "--library-crates", "helper",
            "helper=helper.rt", f"app={FIX/'app.rt'},helper")
        run("codesign", "-v", name)
        run(work/name, status=status)
        print(f"{name}: executable status {status}")
    verify(work/"ninth")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--compiler", type=Path)
    group.add_argument("--retained", type=Path, help="linked ninth executable")
    args = parser.parse_args()
    if args.retained:
        verify(args.retained)
    else:
        with tempfile.TemporaryDirectory() as directory:
            build(args.compiler.resolve(), Path(directory))
