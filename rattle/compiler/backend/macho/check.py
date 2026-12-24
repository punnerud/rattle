#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""check.py OUT [--wrong]: proves the theorem of `macho`, over a store.

OUT is that of ../arm64/prove.py, which has to have accepted this commit: it holds the contracts of the crates below. As there,
$RATTLE is the compiler, and $ANTT.

With --wrong, four modules are also taken as a crate of their own, which takes less time. It has to be accepted, and refused after each
edit of WRONG, at the goal that the edit breaks."""
import os, re, shutil, sys

HERE = os.path.dirname(os.path.realpath(__file__))
WRONG_TOO = sys.argv[2:] == ["--wrong"]
if len(sys.argv) < 2 or sys.argv[2:] not in ([], ["--wrong"]):
    sys.exit("usage: check.py OUT [--wrong]")
sys.argv = sys.argv[:2]
sys.path.insert(0, HERE + "/../arm64")
import prove

MACHO = "compiler/backend/macho"
BELOW = "core goal_lemmas link macho_image object pool std".split()
PROVED = "commons exports format reader".split()
SPECS = "Allows Commons Exporting Reading".split()  # those that PROVED needs
# `commons` makes one of these, and `executable` isn't among them.
STUB = """#[derive(Drop)]
pub struct MachInput {
    pub name: String,
    pub bytes: Vec<u8>,
}
"""
# The name, the file, the right text, the wrong one, and what the refusal has to say.
WRONG = [
    ("the names' limit as a product, which overflows for a file of 2^60 bytes", "src/reader.rt",
     "named.div_ceil(NAME_BYTES_PER_BYTE) > length", "named > NAME_BYTES_PER_BYTE * length",
     r"`reader-read_symbols` has goals(.|\n)*goal overflow_mul-length"),
    ("the names' bytes added with no limit", "src/reader.rt",
     "named = named.saturating_add((end - start) as u64);", "named += (end - start) as u64;",
     r"`reader-read_symbols` has goals(.|\n)*goal overflow_add-named"),
    ("a common symbol of 4 GiB", "src/commons.rt",
     "if symbol.value >= 1 << 32 {", "if symbol.value > 1 << 32 {", r"Answers/Commons\.antt"),
    ("a trie node's count of children cut to a byte", "src/exports.rt",
     "u8::try_from(node.children.len())", "Ok::<u8, ()>(node.children.len() as u8)",
     r"`exports-trie` has goals(.|\n)*goal cast-len"),
]


def theorem(proof):
    proof.interface("macho")
    code, said = proof.contracts("macho")
    if code: raise prove.Surprise(f"the contracts were refused:\n{said[:6000]}")
    return proof.step("macho", "theorem", [
        *proof.words("macho"), "--contracts", f"{proof.out}/macho.contracts", *proof.antt("macho", "proofs", ""),
        "--untracked", proof.source("macho")], "macho.theorem")


def whole(proof):
    code, said = theorem(proof)
    if code: raise prove.Surprise(f"the theorem was refused:\n{said[:6000]}")
    proof.typing("macho")
    print("accepted: macho, and its types", flush=True)


def small(at):
    """The modules in PROVED as a crate, in the place of `macho`."""
    shutil.rmtree(at, ignore_errors=True)
    shutil.copytree(HERE, at, ignore=shutil.ignore_patterns("image", "__pycache__"))
    for name in os.listdir(at + "/src"):
        if name.removesuffix(".rt") not in PROVED: os.remove(f"{at}/src/{name}")
    # What is proved of the other modules names their types.
    for folder, kept in (("specs", ["Lib", *SPECS]), ("proofs/Answers", [m.title() for m in PROVED]), ("proofs/Invariants", [m.title() for m in PROVED])):
        for name in os.listdir(f"{at}/{folder}"):
            if name.removesuffix(".antt") not in kept: os.remove(f"{at}/{folder}/{name}")
        listed = f"{at}/specs/Lib.antt" if folder == "specs" else f"{at}/{folder}.antt"
        # Each item starts at the first column, and goes on in lines that don't.
        items = re.split(r"\n(?=\S)", open(listed).read())
        open(listed, "w").write("\n".join(i for i in items if not (m := re.match(r"pub (?:mod |from \S*\.)(\w+)", i)) or m[1] in kept) + "\n")
    open(at + "/src/executable.rt", "w").write(STUB)
    open(at + "/src/lib.rt", "w").write('#![targets("x86_64-linux", "aarch64-macos")]\n'
                                       + "".join(f"pub mod {m};\n" for m in ["executable", *PROVED]))


def wrong(proof, at):
    for name, file, old, new, reason in [("control", "src/lib.rt", "pub mod reader;", "pub mod reader;", None), *WRONG]:
        small(at)
        text = open(f"{at}/{file}").read()
        if text.count(old) != 1: raise prove.Surprise(f"{name}: {file} has the text {text.count(old)} times")
        open(f"{at}/{file}", "w").write(text.replace(old, new))
        code, said = theorem(proof)
        if reason is None:
            if code: raise prove.Surprise(f"the control was refused:\n{said[:6000]}")
            print("accepted: the four modules alone", flush=True)
        elif not code: raise prove.Surprise(f"accepted, but wrong: {name}")
        elif not re.search(reason, said): raise prove.Surprise(f"{name}: refused for another reason:\n{said[:6000]}")
        else: print(f"refused: {name}", flush=True)


def main():
    tree, at = prove.OUT + "/tree", f"{prove.OUT}/tree/rattle/{MACHO}"
    prove.CRATES["macho"] = [MACHO, *BELOW]
    proof = prove.Proof(tree, prove.OUT + "/macho")
    for name in os.listdir(prove.OUT + "/proved"):
        if not os.path.lexists(f"{proof.out}/{name}"): os.symlink(f"../proved/{name}", f"{proof.out}/{name}")
    prove.CRATES["macho"][0] = "build/macho"
    os.makedirs(f"{tree}/rattle/build", exist_ok=True)
    try:
        shutil.rmtree(f"{tree}/rattle/build/macho", ignore_errors=True)
        shutil.copytree(HERE, f"{tree}/rattle/build/macho", ignore=shutil.ignore_patterns("image", "__pycache__"))
        whole(proof)
        if WRONG_TOO: wrong(proof, f"{tree}/rattle/build/macho")
    finally: shutil.rmtree(f"{tree}/rattle/build/macho", ignore_errors=True)


if __name__ == "__main__":
    try: main()
    except prove.Surprise as e: sys.exit(f"FAILED: {e}")
