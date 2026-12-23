#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Tests quick.py with a stand-in for the compiler, whose outputs tell all that it read. After each edit, what quick.py
says and makes has to be what prove.py's steps give from nothing."""
import contextlib, glob, io, os, random, shutil, sys, tempfile
sys.dont_write_bytecode = True
work = os.path.realpath(tempfile.mkdtemp())
FAKE = '''#!/usr/bin/env python3
import hashlib, os, sys
a = sys.argv[1:]; out = a[a.index("--output") + 1]; sum = hashlib.sha256(); wrong = False
def read(path):
    global wrong
    if os.path.isdir(path):
        for n in sorted(os.listdir(path)): sum.update(n.encode()); read(path + "/" + n)
    else: text = open(path, "rb").read(); sum.update(text); wrong |= b"WRONG" in text
for flag, w in zip(a, a[1:]):
    if flag in ("--output", "--threads"): continue
    path = w.split("=", 1)[-1]
    if flag == "--checked-logic" or not os.path.exists(path): sum.update(w.encode() * (not os.path.isabs(w)))
    if os.path.exists(path): read(os.path.dirname(path) if path.endswith(".rt") else path)
    if flag == "--contracts" and os.path.exists(path + ".below"): read(path + ".below")
if wrong and a[0] in ("logic", "contracts", "theorem"): sys.exit("refused")
# The logic gives the same, whether it starts from a copy of the layer below or from nothing.
if a[0] == "logic": os.makedirs(out, exist_ok=True); open(out + "/made", "w").write(sum.hexdigest()); sys.exit(0)
open(out, "w").write(sum.hexdigest())
if a[0] == "contracts": open(out + ".below", "w").write("below " + sum.hexdigest())
os.makedirs(out + ".cache", exist_ok=True); open(out + ".cache/x", "w").write("saves time")
'''
open(work + "/rattle", "w").write(FAKE); os.chmod(work + "/rattle", 0o755)
os.environ.update(RATTLE=work + "/rattle", ANTT="none", RATTLE_STORE=work + "/store")
sys.argv = ["quick.py", work + "/out"]
import prove, quick

A = prove.A
prove.LIBRARY[:] = ["core"]
prove.CRATES.clear()
for line in ("core library/core", "low compiler/low core", "front compiler/front core low", f"model_user {A}user core low",
             f"top {A}top core front model_user"): prove.CRATES[line.split()[0]] = line.split()[1:]
prove.THEOREMS.clear(); prove.THEOREMS.update({"front": ["the front one"], "top": ["the top one"]})
LOGIC = [("std", "logic/std/src"), ("Front", "logic/front/src"), ("X86", "logic/x86/src"), ("Arm64", "logic/arm64/src")]
prove.parts.RECORD = work + "/left_out.tsv"  # nothing is left out of these
prove.libraries = lambda: (LOGIC, quick.layers.split(LOGIC, 1))
prove.below.cache_clear()
tree = work + "/tree"


def put(path, text):
    path = f"{tree}/rattle/{path}"
    os.makedirs(os.path.dirname(path), exist_ok=True); open(path, "w").write(text)


files = [f"{folder}/A.antt" for _, folder in LOGIC]
for name, (at, *_) in prove.CRATES.items(): files += [at + f for f in ("/src/lib.rt", "/specs/Lib.antt", "/lemmas/Of.antt", "/proofs/Lib.antt", "/proofs/Impls.antt")]
# Only a theorem reads these, and there is none for these crates.
unread = {at + "/proofs/Lib.antt" for name, (at, *_) in prove.CRATES.items() if name not in prove.THEOREMS}
for f in files: put(f, "first " + f)
for name, (at, *_) in prove.CRATES.items(): put(at + "/BUILD.bazel", 'x(\n    logic = "//compiler:front_logic",\n)\n' if name == "front" else "x()\n")


def said(proof, logic, only=None):
    """What a run of the steps gives: accepted, or the text of the refusal."""
    with contextlib.redirect_stdout(io.StringIO()):
        try: proof.logic(logic); prove.prove(proof, only); return "accepted"
        except prove.Surprise as error: return str(error).split(" was refused")[0]


def fresh():
    shutil.rmtree(work + "/fresh", ignore_errors=True)
    proof = prove.Proof(tree, work + "/fresh")
    return said(proof, None), {os.path.relpath(p, proof.out): open(p).read() for p in glob.glob(proof.out + "/*") + glob.glob(proof.out + "/logic-*/*")
                               if os.path.isfile(p)}


def quickly():
    proof = quick.Quick(tree, work + "/out/quick", work + "/store")
    answer = said(proof, proof.layer)
    for path in list(proof.known.outputs): proof.known.put(path)
    return answer, proof


def same(what):
    """Compares, and returns the steps that ran."""
    answer, proof = quickly()
    wanted, made = fresh()
    assert answer.replace("the logic (", "").split(")")[0] == wanted.replace(" logic", ""), (what, answer, wanted)
    for name, text in made.items():
        path = f"{proof.out}/{name}"
        # A refused run leaves out what comes after, and a layer has other files where it was a copy.
        if wanted == "accepted": assert open(path).read() == text, (what, name)
    return proof.ran


try:
    assert len(same("the first")) == 4 + 5 * 3 + 2
    assert same("unchanged") == []
    for f in files:
        put(f, "changed " + f); ran = same(f)
        assert bool(ran) == (f not in unread), (f, ran)
        put(f, "first " + f); assert same(f + " as before") == []
    put("logic/arm64/src/A.antt", "another"); ran = same("the model")
    assert not [r for r in ran if r.split()[0] in ("base", "front", "backend", "core", "low")], ran
    put("logic/arm64/src/A.antt", "first logic/arm64/src/A.antt")
    put("compiler/low/src/new.rt", "a new file"); assert same("a new file")
    os.remove(f"{tree}/rattle/compiler/low/src/new.rt"); assert same("the new file is gone") == []
    for f in [f for f in files if f not in unread]:
        put(f, "WRONG"); answer, _ = quickly(); assert answer != "accepted", f
        same(f"{f} is wrong"); put(f, "first " + f); assert same(f + " is right again") == []
    # A damaged result is not used, and the next run makes it again.
    for p in glob.glob(work + "/store/entries/*/*/--output"):
        if os.path.isfile(p): os.chmod(p, 0o644); open(p, "a").write("damage")
    shutil.rmtree(work + "/out")
    put("compiler/front/proofs/Lib.antt", "needs the others")
    for _ in range(40):
        try: answer, _ = quickly()
        except prove.Surprise as error: assert "was damaged" in str(error); continue
        if "was damaged" not in answer: break
    assert answer == "accepted"; same("after the damage")
    shutil.rmtree(work + "/store"); shutil.rmtree(work + "/out")
    rng = random.Random(1)
    for i in range(40):
        for f in rng.sample(files, rng.randint(1, 3)): put(f, rng.choice(("first", "changed", "third", "WRONG" if i % 4 == 0 else "fourth")) + " " + f)
        same(f"random edit {i}")
finally: os.chdir("/"); shutil.rmtree(work)
print("ok")
