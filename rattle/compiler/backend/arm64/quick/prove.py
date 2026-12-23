#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""prove.py OUT [--wrong] [--from CRATE]: checks what of Quick is for any processor, on ARM64.

It takes $RATTLE and $ANTT, and writes only in OUT, which needs 6 GB. The tree and the steps are ../performs/prove.py's.
--from keeps what an earlier run proved before that crate. --wrong also sees each wrong variant refused, and a changed
comment accepted.

`contracts` reads specs/ and lemmas/ and nothing of the code, so a crate with functions or proofs/ is said to be accepted
only after `theorem`. The crate `flat` isn't here yet."""
import os, re, shutil, sys
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import importlib.util
found = importlib.util.spec_from_file_location("performs", os.path.dirname(HERE) + "/performs/prove.py")
performs = importlib.util.module_from_spec(found)
found.loader.exec_module(performs)
from prove import A, B, CRATES, OUT, Proof, Surprise, below, lay_out

O, C, Q = B + "codegen/optimizing/", B + "codegen/common/", B + "codegen/quick/"
for line in f"""
mid {O}ir/mid core ids wide_run machine goal_lemmas std_lemmas wide_limits std
flat_ir {Q}ir core x64_refinement o3_interface mid wide_run object x64 machine goal_lemmas std_lemmas std
o3_graph {C}graph core layout recipes x64_refinement x64_backend o3_interface ids mid wide_run object machine base goal_lemmas mir std
o3_refinement {C}refinement core layout recipes x64_refinement x64_backend o3_graph o3_interface mid wide_run object assembler machine mir std
flat_stages {Q}stages core layout x64_refinement x64_backend o3_interface x64_linking o3_refinement wide_run flat_ir object assembler mir std
o3_tracking {C}tracking core layout x64_refinement o3_interface mid wide_run object assembler machine mir std
o3_rules {C}rules core layout x64_refinement x64_backend o3_graph o3_interface o3_refinement o3_tracking mid wide_run object assembler assembler_theory machine mir std
flat_rules {Q}rules core x64_refinement o3_interface o3_refinement o3_rules o3_tracking mid wide_run flat_ir flat_stages object assembler assembler_theory std
flat_machine {Q}machine core o3_interface o3_bytes wide_run flat_ir object arm64_performs assembler x64 machine std
flat_sweeping {Q}sweeping core mid wide_run flat_ir flat_machine flat_rules flat_stages std
flat_emission {Q}emission core x64_refinement o3_interface o3_bytes o3_emission arm64_decoding arm64_processor arm64_theory arm64_performs mid wide_run x64_layout_theory flat_ir flat_machine flat_rules flat_stages object assembler assembler_theory x64 machine x64_theory std
""".split("\n"):
    if line: CRATES[line.split()[0]] = line.split()[1:]

GOALS = ("flat_sweeping", "flat_emission")
OVER = "over/" + Q
SCENE, SHOWN = C + "interface/specs/Scene.antt", A + "performs/specs/Shown.antt"
LINES, SELECTED, ALLOCATED = (Q + f"machine/specs/{f}.antt" for f in ("Lines", "Internal/Selected", "Allocated"))
SPELLING, SYMBOLS = Q + "machine/specs/Internal/Spelling.antt", A + "performs/specs/Symbols.antt"
TARGET, OWN, WITNESS, ENTRIES = (Q + f for f in (
    "machine/specs/Target.antt", "emission/lemmas/Own.antt", "emission/lemmas/Witness.antt", "emission/lemmas/Entries.antt"))
# What, the file, its text, the replacement, and the crate and module that refuse it. The first is a control.
WRONG = [
    ("only a comment", LINES, "-- What `Encoder::finish` ensures.", "-- What the encoder's `finish` ensures.", None),
    ("a jump lands 4 bytes off", LINES, "effect (jump to) _ core = some (at (label to) core)", "effect (jump to) _ core = some (at (label to + 4) core)", "Jumps"),
    ("a pop gives one more", LINES, "(set_gpr it.1 r it.0)", "(set_gpr it.1 r (it.0 + 1))", "Leaving"),
    ("an index of five bytes for each entry", SELECTED, "entry_size * pick", "5 * pick", "Tables"),
    ("RSI among the saved registers", ALLOCATED, "is_among [ 3, 5, 12, 13 ]", "is_among [ 3, 5, 6, 12, 13 ]", "Leaving"),
    ("entries of five bytes, which can't follow each other", TARGET, "entry_size = 4", "entry_size = 5", "Own"),
    ("two entries of four bytes are said to be impossible", ENTRIES, "here + 5", "here + 4", "Entries"),
    ("a push of X17", OWN, "push_words r = [ move 16 r,", "push_words r = [ move 17 r,", "Own"),
    ("a pop from X17", OWN, "[ pop_word, move r 16 ]", "[ pop_word, move r 17 ]", "Own"),
    ("an exchange that loses a register", OWN, "move a b, move b 16 ]", "move a b, move b a ]", "Own"),
    ("a call that returns to its last word", OWN, "[ below_word r, next_word 3,", "[ below_word r, next_word 2,", "Own"),
    ("a call that loads the word above", OWN, "below_word r = 0xF85F8011", "below_word r = 0xF8400011", "Own"),
    ("plain code may load any address, and not only the image's", SCENE, "scene.host.setting.image.bytes address ≡ some n → readable", "some n ≡ some n → readable", "Running"),
    ("a distance is loaded with no right to read the image", SHOWN, "image.bytes address ≡ some n → readable address ≡ true", "image.bytes address ≡ some n → true ≡ true", "Naming"),
    ("a distance is loaded though memory may not hold it", SHOWN, "image.bytes address ≡ some n → bytes address ≡ n", "image.bytes address ≡ some n → n ≡ n", "Naming"),
    ("a table that starts one word late", OWN, "table_word = 0x1000008B", "table_word = 0x1000006B", "Own"),
    ("an address counted from the word after the line", SYMBOLS, "address_words r = next_word 5", "address_words r = next_word 6", "Naming"),
    ("a stack check that skips one word less", SYMBOLS, "(0x54000000 + 6 * 2 ^ 5", "(0x54000000 + 5 * 2 ^ 5", "Naming"),
    ("a far jump by one word", SPELLING, "(eqb size 8)", "(eqb size 9)", "Leaping"),
    ("later code may read PF", SPELLING, "claims _ Flag.pf = false", "claims _ Flag.pf = true", "Rights"),
    ("the marker counts as words", SPELLING, "→ ¬ (bytes ≡ refusal)", "→ ¬ (refusal ≡ [])", "Covered"),
    ("an entry that lands one word late", WITNESS, "branch_word 2", "branch_word 3", "Witness"),
]


def building_on(file):
    """The crate that has the file, and each of ours that builds on it, in order. All are checked again, as a crate in
    between that isn't would have the unchanged text, and the refusal would be about that."""
    name = file.removeprefix("over/")
    owner = max((c for c in CRATES if name.startswith(CRATES[c][0] + "/")), key=lambda c: len(CRATES[c][0]))
    return [c for c in dict.fromkeys(c for g in GOALS for c in below(g) + [g]) if owner in below(c) + [c]]


def wrong(tree, proof):
    keep = OUT + "/wrong"
    for name, file, old, new, where in WRONG:
        shutil.rmtree(keep, ignore_errors=True)
        performs.prove.subprocess.run(["cp", "-cRp" if sys.platform == "darwin" else "-Rp", proof.out, keep], check=True)
        other = Proof(tree, keep)
        at = f"{tree}/rattle/{file}"
        source, text = os.readlink(at), open(at).read()
        if old not in text: raise Surprise(f"{file} has no: {old}")
        os.remove(at)
        open(at, "w").write(text.replace(old, new))
        said = None
        for crate in building_on(file):
            said = performs.check(other, crate, "contracts")
            if said: break
        os.remove(at)
        os.symlink(source, at)
        found = re.findall(r"--> \S*?(\w+)\.antt:\d+", said or "")
        if bool(said) != bool(where) or (where and where not in found): raise Surprise(f"{name}: {found}, not {where}\n{(said or '')[:3000]}")
        print(f"refused in {where}: {name}" if where else f"accepted: {name}", flush=True)
    shutil.rmtree(keep)


def files_of(tree, crate, *folders):
    at = f"{tree}/rattle/{CRATES[crate][0]}/"
    return [at + d + "/" + f for d in folders if os.path.isdir(at + d) for f in performs.prove.files(at + d, "")]


def has_code(tree, crate):
    """Whether it has functions, or answers about them, which only `theorem` reads."""
    if any(f.endswith(".antt") for f in files_of(tree, crate, "proofs")): return True
    return any(f.endswith(".rt") and re.search(r"\bfn \w", open(f).read()) for f in files_of(tree, crate, "src"))


def tell(tree, proved, only_stated):
    """What was read, so that no crate is said to be accepted by its statements alone."""
    count = lambda crates, *folders: sum(f.endswith(".antt") for c in crates for f in files_of(tree, c, *folders))
    both = proved + only_stated
    print(f"accepted by theorem: {', '.join(proved) or 'none'}")
    print(f"accepted, with no code: {', '.join(only_stated) or 'none'}")
    print(f"read: {count(both, 'specs', 'lemmas')} files of specs/ and lemmas/, {count(proved, 'proofs')} of proofs/", flush=True)


def main():
    start, tries_wrong = performs.asked()
    tree = OUT + "/tree"
    os.makedirs(OUT, exist_ok=True)
    if not start: shutil.rmtree(OUT + "/proved", ignore_errors=True)
    lay_out(tree)
    proof = Proof(tree, OUT + "/proved")
    proof.logic()
    crates = list(dict.fromkeys(c for g in GOALS for c in below(g) + [g]))
    proved, only_stated = [], []
    for crate in crates[crates.index(start) if start else 0:]:
        for step in ["contracts"] + ["theorem"] * has_code(tree, crate):
            said = performs.check(proof, crate, step)
            if said: raise Surprise(f"{crate} {step} was refused:\n{said[:6000]}")
        (proved if has_code(tree, crate) else only_stated).append(crate)
    tell(tree, proved, only_stated)
    if tries_wrong: wrong(tree, proof)


if __name__ == "__main__":
    try: main()
    except Surprise as e: sys.exit(f"FAILED: {e}")
