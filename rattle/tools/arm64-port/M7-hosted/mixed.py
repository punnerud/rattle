#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check Darwin u32/u64/u32/u32 stack transfers in both directions."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

from check import HERE, check, fill, image, transitive

FIX = HERE / "mixed"
DARWIN = (0, 8, 16, 20)
RATTLE = (16, 24, 32, 40)


def transfer(name, source, target, raw, above=False):
    template = (FIX/"Transfer.antt.in").read_text()
    if above:
        # Borrowed memory can have a higher address than the C stack.
        template = (template.replace("b + 48 ≤ s → s + 48 < 2 ^ 64",
                                     "s + 48 ≤ b → b + 48 < 2 ^ 64")
                    .replace("(b + T3 + 4 ≤ s)", "(b + T3 + 4 < 2 ^ 64)")
                    .replace("load_after", "load_before"))
    run = []
    for i, (src, dst) in enumerate(zip(source, target, strict=True)):
        template = template.replace(f"S{i}", str(src)).replace(f"T{i}", str(dst))
        ld, st = f"W{2*i}", f"W{2*i+1}"
        memory = f"m{i}" if i else "m"
        run.append(f"let y{i} = load (width {ld}) {memory} (s + disp {ld}) in")
        run.append(f"let m{i+1} = store (width {st}) {memory} (b + disp {st}) y{i} in")
    return fill(template.replace("DIRECTION", name).replace("RUN", "\n    ".join(run)), raw)


# Both adapters begin with these saves. Indexing mirrors Setup.antt.in.
SAVES = """
d10283ff f9000be0 f9000fe1 f90013e2 f90017e3 f9001be4 f9001fe5 f90023e6
f90027e7 f9004be8 f9004ff3 9e660006 f9002be6 9e660026 f9002fe6 9e660046
f90033e6 9e660066 f90037e6 9e660086 f9003be6 9e6600a6 f9003fe6 9e6600c6
f90043e6 9e6600e6 f90047e6 910283e7
"""


def setup(names, text):
    export = names["helper::exported::adapter"]
    enter = names["_enter"]
    regions = [
        (names["helper::mixed::adapter"], SAVES + """
         a9bf7bfd 910003fd 928005e6 ab1d00c6 f27cecc6 eb1b00df 5400004a _overflow 910000df"""),
        (export, SAVES + """
         10000048 _enter a9bf7bfd 910003fd 928009e6 ab1d00c6 f27cecc6 eb1b00df
         5400004a _overflow 910000df f81f03a7 f85a00e6 f90003e6 f85a80e6 f90007e6"""),
        (enter, """
         a9bf7bfd 910003fd d10103ff f90007f3 f9000bfd f9000ff4 f90013f5 f90017fc
         f9001bfb f90003e8 f9001fe7"""),
        (enter + 0x90, "910003e7 f94000e8 f9401ce7 d63f0100"),
        (enter + 0x14c, """
         910003e7 ab1302b5 d10082bf f90003fb f90007e7 f9000bf4 f9000ff3 910003f0
         f9000690 f9401683 b1000463 f9001683 f94000e8 f9401ce7 d63f0100"""),
        (names["_exported"], "helper::exported::adapter"),
        (enter + 0x148, "9140667b"),
    ]
    raw = []
    claims = []
    for addr, words in regions:
        for i, expected in enumerate(words.split()):
            pc = addr + 4*i
            w = f"W{len(raw)}"
            raw.append(text[pc])
            if expected in names:
                target = names[expected]
                sign = int(pc > target)
                claims += [f"({w} / 33554432 ≡ {10+sign})",
                           f"({pc} + 4 * ({w} % 67108864) ≡ {target} + {sign} * 268435456)"]
            else:
                claims.append(f"({w} + 0 ≡ 0x{expected})")
    # ADR X8 at index 28 points past the branch, to index 30.
    claims.append(f"({export+112} + (W65 / 32 % 524288) * 4 + W65 / 536870912 % 4 ≡ {export+120})")
    guards = ""
    for i in range(0, len(claims), 8):
        group = claims[i:i+8]
        guards += f"pub setup{i} : " + " × ".join(group) + "\n"
        guards += f"setup{i} = (" + ", ".join(["refl"]*len(group)) + ")\n\n"
    template = (FIX/"Setup.antt.in").read_text()
    return fill(guards + template, raw), raw


def verify(path):
    names, text = image(path)
    project = json.loads((HERE/"antt-project.json").read_text())
    for key, dep in project["mounts"].items():
        project["mounts"][key] = str((HERE/dep).resolve())
    base = (FIX/"Fields.antt").read_text()
    source = base
    bad = {}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/"src").mkdir()
        (root/"antt-project.json").write_text(json.dumps(project))
        for name, start, src, dst in [
            ("toC", names["helper::mixed::adapter"] + 37*4, RATTLE, DARWIN),
            ("toRattle", names["helper::exported::adapter"] + 44*4, DARWIN, RATTLE),
        ]:
            raw = [text[start + 4*i] for i in range(8)]
            source += fill(f"""
pub {name}Fields : Copy W0 W1 4 × Copy W2 W3 8 × Copy W4 W5 4 × Copy W6 W7 4
{name}Fields = (""" + ", ".join(["(refl, refl, refl, refl, refl, refl)"]*4) + ")\n", raw)
            source += transfer(name, src, dst, raw)
            if dst == RATTLE:
                source += transfer("borrowAbove", src, dst, raw, above=True)
            # All instructions between the copies and BL are register loads.
            after = [0xf85700e0 + i*0x8001 for i in range(6)]
            if dst == DARWIN:
                after.extend([0xf94000e6, 0xf94004e7])
            for i, word in enumerate(after):
                if text[start + 32 + 4*i] != word:
                    raise ValueError("unexpected instruction before BL")
            pc = start + 32 + 4*len(after)
            target = names["_mixed" if dst == DARWIN else "helper::exported"]
            sign = int(pc > target)
            source += f"""
pub {name}Call : ({text[pc]} / 33554432 ≡ {74+sign}) ×
    ({pc} + 4 * ({text[pc]} % 67108864) ≡ {target} + {sign} * 268435456)
{name}Call = (refl, refl)
"""
            for label, index, mask in [
                ("wide", 1, 1 << 30), ("short", 2, 1 << 30),
                ("shifted", 3, 1 << 10), ("packed", 7, 1 << 10),
                ("source", 6, 1 << 10),
            ]:
                changed = raw.copy()
                changed[index] ^= mask
                key = f"bad-{name}-{label}"
                bad[key] = transfer(key, src, dst, changed)
            key = f"bad-{name}-base"
            bad[key] = f"pub {key} : Copy {raw[0]^32} {raw[1]} 4\n{key} = (refl, refl, refl, refl, refl, refl)\n"
        entry, setup_words = setup(names, text)
        check(root, source + "\n" + entry)
        check(root, base + "\n".join(bad.values()), bad)
        # Change valid immediates, bypassing the exact opcode guard.
        template = (FIX/"Setup.antt.in").read_text()
        controls = {}
        for lemma, index, mask in [
            ("importSetup", 27, 1024), ("importSetup", 30, 16 << 5),
            ("exportSetup", 37, 1024), ("exportSetup", 83, 1024),
            ("dispatch", 90, 1024), ("dispatch", 91, 1024),
            ("dispatch", 93, 1024), ("dispatch", 94, 1024),
            ("dispatch", 108, 1024), ("dispatch", 109, 1024),
            ("direct", 69, 16 << 5), ("borrowed", 98, 1024),
            ("borrowed", 112, 1024),
        ]:
            changed = setup_words.copy()
            changed[index] ^= mask
            key = f"bad-{lemma}-{index}"
            block = template[template.index("pub " + lemma + " :"):].split("\n\n")[0]
            controls[key] = fill(block.replace(lemma, key), changed)
        check(root, base + template.split("pub importSetup :")[0] + "\n".join(controls.values()), controls)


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
    for name, flags, status in [
        ("mixed", [], 42), ("input", [], 1), ("output", ["-DSWAP_OUTPUT"], 2),
    ]:
        helper = (FIX/"helper.rt").read_text()
        if name == "input":
            helper = helper.replace("0x40200100, 0x098b8ccf", "0x098b8ccf, 0x40200100")
        (work/"helper.rt").write_text(helper)
        run("cc", "-arch", "arm64", "-O2", *flags, "-c", FIX/"bridge.c", "-o", name+".o")
        run(compiler, "build", "--threads", "1", "--target", "aarch64-macos",
            "--crate-name", "app", "--output", name, "--whole-program", "-O3",
            "--unproved", "--executable", *objects,
            "--native-object", name+".o", "--library-crates", "helper",
            "helper=helper.rt", f"app={FIX/'app.rt'},helper")
        run("codesign", "-v", name)
        run(work/name, status=status)
        print(f"{name}: executable status {status}")
    verify(work/"mixed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--compiler", type=Path)
    group.add_argument("--retained", type=Path, help="linked mixed executable")
    args = parser.parse_args()
    if args.retained:
        verify(args.retained)
    else:
        with tempfile.TemporaryDirectory() as directory:
            build(args.compiler.resolve(), Path(directory))
