#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Tests quick.py with a stand-in for the compiler, whose outputs tell all that it read. After each edit, what quick.py
says and makes has to be what prove.py's steps give from nothing."""
import contextlib, glob, io, os, random, shutil, subprocess, sys, tempfile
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
# A theorem takes a wrong first value along, and only `typing` refuses it.
if a[0] == "typing" and b"MISTYPED" in open(a[-1], "rb").read(): sys.exit("refused")
# The logic gives the same, whether it starts from a copy of the layer below or from nothing.
if a[0] == "logic": os.makedirs(out, exist_ok=True); open(out + "/made", "w").write(sum.hexdigest()); sys.exit(0)
open(out, "w").write(sum.hexdigest())
if a[0] == "theorem" and any(b"MISTYPED" in open(w.split("=", 1)[-1], "rb").read() for f, w in zip(a, a[1:]) if f == "--antt"): open(out, "a").write("MISTYPED")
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
    for name in glob.glob(work + "/fresh/hashes-*"):  # the lists of the logic's hashes
        if wanted == "accepted": assert open(name).read() == open(proof.out + "/" + os.path.basename(name)).read(), (what, name)
    return proof.ran


def another_compiler():
    """With rattle-store.py in RATTLE, a key has to have the compiler that RATTLE_REAL names."""
    code = "import sys; sys.argv = ['quick.py', sys.argv[1]]; import quick; print(quick.store.key_of(quick.prove.RATTLE, ['logic', '--output', 'x'], quick.Known(sys.argv[1]))[0])"
    def key(rattle, real):
        r = subprocess.run([sys.executable, "-B", "-c", code, work + "/keys"], capture_output=True, text=True, check=True, cwd=prove.HERE,
                           env={**os.environ, "RATTLE": rattle, "RATTLE_REAL": real})
        return r.stdout
    os.makedirs(work + "/keys")
    open(work + "/other", "w").write(FAKE + "# another\n"); os.chmod(work + "/other", 0o755)
    wrapper, a, b = prove.REPO + "/rattle/tools/rattle-store/rattle-store.py", work + "/rattle", work + "/other"
    assert key(wrapper, a) == key(a, a) == key(a, b) != key(wrapper, b) == key(b, b)


try:
    another_compiler()
    assert len(same("the first")) == 4 + 5 * 3 + 2 * 2
    assert same("unchanged") == []
    for f in files:
        put(f, "changed " + f); ran = same(f)
        assert bool(ran) == (f not in unread), (f, ran)
        put(f, "first " + f); assert same(f + " as before") == []
    put("logic/arm64/src/A.antt", "another"); ran = same("the model")
    assert not [r for r in ran if r.split()[0] in ("base", "front", "backend", "core", "low")], ran
    put("logic/arm64/src/A.antt", "first logic/arm64/src/A.antt")
    for f, text in (("logic/std/src/B.antt", "first"), ("logic/std/src/B.antt", "fir"), ("logic/std/src/C.antt", "st")):
        put(f, text); assert same(f"{f} is {text}")  # texts that join to the same, too
    os.rename(f"{tree}/rattle/logic/std/src/C.antt", f"{tree}/rattle/logic/std/src/D.antt"); assert same("another name for it")
    for n in "BD": os.remove(f"{tree}/rattle/logic/std/src/{n}.antt")
    assert same("the library as before") == []
    put("compiler/low/src/new.rt", "a new file"); assert same("a new file")
    os.remove(f"{tree}/rattle/compiler/low/src/new.rt"); assert same("the new file is gone") == []
    for f in [f for f in files if f not in unread]:
        put(f, "WRONG"); answer, _ = quickly(); assert answer != "accepted", f
        same(f"{f} is wrong"); put(f, "first " + f); assert same(f + " is right again") == []
    # A theorem that `typing` refuses is not accepted, also when the theorem itself comes from the store.
    for name in prove.THEOREMS:
        f = prove.CRATES[name][0] + "/proofs/Lib.antt"
        put(f, "MISTYPED"); ran = same("a wrong first value"); assert f"{name} theorem" in ran and f"{name} typing" in ran, ran
        for _ in range(2):
            answer, proof = quickly()
            assert answer == f"{name} typing" and proof.ran == [f"{name} typing"], (answer, proof.ran)
        put(f, "first " + f); assert same("the right first value") == []
    # A store from before this step has theorems and no typing. Each theorem that it gives is then checked.
    for p in glob.glob(work + "/store/entries/*/*/entry.json"):
        if "step typing" in open(p).read(): shutil.rmtree(os.path.dirname(p))
    assert sorted(same("a store without typing")) == sorted(f"{name} typing" for name in prove.THEOREMS)
    # A file that changes as a step runs, with the size and the time that it had. The result isn't kept.
    run = prove.run
    def changing(crate, step, path, how):
        done = []
        def runs(words, cwd):
            answer = run(words, cwd)
            if words[1] == step and words[words.index("--crate-name") + 1] == crate and not done:
                done.append(1); was = os.stat(path); size = was.st_size
                if how == "in place": os.chmod(path, 0o644); f = open(path, "r+"); f.write("Z" * size); f.close()
                else: open(path + ".new", "w").write("Z" * size); os.rename(path + ".new", path)
                os.utime(path, ns=(was.st_atime_ns, was.st_mtime_ns))
            return answer
        prove.run = runs
        try: answer, proof = quickly()
        finally: prove.run = run
        assert done and f"a file changed while {crate} {step} ran" in answer, (path, how, answer)
    out = work + "/out/quick"
    for i, how in enumerate(("in place", "another file")):
        for j, (step, f) in enumerate((s, f) for s in ("contracts", "theorem") for f in (
                *(f"{folder}/A.antt" for _, folder in LOGIC), f"{A}top/src/lib.rt", f"{A}top/{'specs' if s == 'contracts' else 'proofs'}/Lib.antt")):  # a theorem reads no specs
            put(f"{A}top/lemmas/Of.antt", f"edit {i} {j}"); path = f"{tree}/rattle/{f}"
            os.utime(path, (1e9, 1e9)); changing("top", step, path, how); put(f, "first " + f); same(f"after {f} changed")
        for j, name in enumerate(("low.contracts", "low.contracts.below", "front.interface", "logic-whole/made")):
            put(f"{A}top/lemmas/Of.antt", f"edit {i} placed {j}"); changing("top", "contracts", f"{out}/{name}", how); same(f"after the placed {name} changed")
        for j, name in enumerate(("top.theorem", "front.contracts", "logic-whole/made")):
            put(f"{A}top/lemmas/Of.antt", f"edit {i} typing {j}"); changing("top", "typing", f"{out}/{name}", how); same(f"after {name} changed under typing")
    put(f"{A}top/lemmas/Of.antt", f"first {A}top/lemmas/Of.antt")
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
    # One Quick that runs steps again after an edit, as a runner of wrong versions does. What a step wrote before must not stand for what it writes now.
    answer, proof = quickly(); assert answer == "accepted"
    for text in ("edited", "WRONG"):
        put("compiler/low/src/lib.rt", text); proof.known.folders = {}
        with contextlib.redirect_stdout(io.StringIO()):
            try: prove.prove(proof); again = "accepted"
            except prove.Surprise as error: again = str(error).split(" was refused")[0]
        assert (again == "accepted") == (text == "edited"), (text, again)
        same(f"the same Quick after {text}")
    put("compiler/low/src/lib.rt", "first compiler/low/src/lib.rt"); same("right again after one Quick")
    rng = random.Random(1)
    for i in range(40):
        for f in rng.sample(files, rng.randint(1, 3)): put(f, rng.choice(("first", "changed", "third", "WRONG" if i % 4 == 0 else "fourth")) + " " + f)
        same(f"random edit {i}")
finally: os.chdir("/"); shutil.rmtree(work)
print("ok")
