# SPDX-License-Identifier: Apache-2.0
"""The test of the ARM64 model against a Mac's processor, for a check that is put together.

It rests on the model, the test, AnTT and the logic that the model uses, and on nothing of the compiler. If all of that is the same as at the
commit of pin.json, whose run was from nothing and had a Mac, that run's result still holds. A run from nothing always runs the test.

hardware.py can            says `taken=yes` if the result can be taken, and otherwise `taken=no` and why
hardware.py key COMMIT     what the test rests on at that commit, as one sum"""
import ast, hashlib, json, os, shutil, subprocess, sys, tempfile
import pin, tools

REPO = tools.ROOT
TEST = "rattle/compiler/backend/arm64/prove.py"
MEMORY = "rattle/tools/ci-proofs/own_checks.py"  # it runs AnTT's own tests of its memory, which are in `antt`
FOLDERS = ("antt", "rattle/logic", "rattle/compiler/backend/arm64/model")
ROOTS = ("hardware", "wrong_model")


def git(*words): return subprocess.run(["git", "-C", REPO, *words], check=True, capture_output=True, text=True).stdout


def files_of(commit):
    """git's line of each file that the test may read, by its path. Of a link git has only the path that it names, so that file comes too, or
    all of that folder: a change behind a link wouldn't show otherwise."""
    all = {l.split("\t")[1]: l for l in git("ls-tree", "-r", "-z", commit).split("\0") if l}
    links = [p for p, l in all.items() if l.startswith("120000 ")]
    r = subprocess.run(["git", "-C", REPO, "cat-file", "--batch"], input="".join(all[p].split()[2] + "\n" for p in links).encode(), check=True, capture_output=True).stdout
    target = {}
    for p in links:
        head, r = r.split(b"\n", 1); size = int(head.split()[2])
        target[p] = os.path.normpath(f"{os.path.dirname(p)}/{r[:size].decode()}"); r = r[size + 1:]
    below = lambda folder: [p for p in all if p.startswith(folder + "/")]
    new = [p for f in FOLDERS for p in below(f) if f != "antt" or tools.is_read(p)]
    if missing := [f for f in FOLDERS if not any(p.startswith(f + "/") for p in new)]: raise ValueError(f"{commit} has no {', '.join(missing)}")
    found = set(new)
    while new:
        its = {t: [t] if t in all else below(t) for t in {target[p] for p in new if p in target}}
        if lost := sorted(t for t, ps in its.items() if not ps): raise ValueError(f"{commit} has no {', '.join(lost)}, which a link names")
        new = {p for ps in its.values() for p in ps} - found; found |= new
    return all, found


def named(node): return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)} | {n.value.id for n in ast.walk(node) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)}


def parts_of_test(text):
    """The statements of prove.py that the test runs: its functions, and whatever they name, over and over. Comments don't count.
    `wrong_model(False)` leaves out what stands under `if slow`, which is about the proofs."""
    body = [s for s in ast.parse(text).body if not (isinstance(s, ast.If) and ast.unparse(s.test) == "__name__ == '__main__'")]
    imported = {(a.asname or a.name).split(".")[0] for s in body if isinstance(s, (ast.Import, ast.ImportFrom)) for a in s.names}
    for f in body:
        if isinstance(f, ast.FunctionDef) and f.name == "wrong_model":
            slow = [s for s in f.body if isinstance(s, ast.If) and isinstance(s.test, ast.Name) and s.test.id == "slow"]
            if len(slow) != 1 or slow[0].orelse: raise ValueError("wrong_model has another form, so hardware.py has to be looked at")
            f.body.remove(slow[0])
    def makes(s):
        # The names in a comprehension are its own, and nothing outside sees them. One that `:=` gives a value is seen.
        own = {id(n) for c in ast.walk(s) if isinstance(c, ast.comprehension) for n in ast.walk(c.target)}
        if isinstance(s, (ast.FunctionDef, ast.ClassDef)): return {s.name}
        if isinstance(s, (ast.Import, ast.ImportFrom)): return set()  # `modules` has them
        # An assignment makes its names. Of any other statement we don't know what it changes, so it counts with every name in it, but for modules.
        return {n.id for n in ast.walk(s) if isinstance(n, ast.Name) and id(n) not in own and (isinstance(n.ctx, ast.Store) or not isinstance(s, (ast.Assign, ast.AnnAssign)))} - imported
    found, wanted, used = set(), set(ROOTS), []
    if missing := wanted - {n for s in body for n in makes(s)}: raise ValueError(f"prove.py has no {', '.join(sorted(missing))}")
    while True:
        new = [i for i, s in enumerate(body) if i not in found and makes(s) & wanted]
        if not new: break
        found.update(new)
        for i in new: wanted |= named(body[i])
    return [ast.unparse(body[i]) for i in sorted(found)], sorted(wanted & imported)


def key(commit):
    """Everything that decides the answer, but for the Mac itself and its C compiler."""
    parts, modules = parts_of_test(git("show", f"{commit}:{TEST}"))
    all, found = files_of(commit)
    # A module that is a file beside prove.py counts whole, and Python's own only by its name.
    found |= {p for m in modules if (p := f"{os.path.dirname(TEST)}/{m}.py") in all} | ({MEMORY} & all.keys())
    lines = [*(all[p] for p in sorted(found)), *modules]
    return hashlib.sha256("\n".join([*lines, *parts]).encode()).hexdigest()


def same():
    """Why the result can't be taken, or nothing."""
    pin.have(old := pin.pin()["commit"])
    then, now = key(old), key("HEAD")
    return "" if then == now else f"what the test rests on has changed since {old} ({then[:16]}, now {now[:16]})"


def fault(result, steps):
    """What is wrong with a result as the one of pin.json's run, or nothing."""
    its = pin.pin()
    if (result.get("job"), result.get("commit"), result.get("run")) != ("hardware", its["commit"], its["run"]): return "it isn't the result of pin.json's run"
    if not result.get("finished"): return "it didn't finish"
    if result.get("reused"): return "it has steps from another run"
    if result.get("steps") != {s: "accepted" for s in steps}: return "it doesn't have exactly the steps that the test has"
    return ""


def take(steps):
    """The result of pin.json's run. Any fault is an error: the caller says what it means."""
    if said := same(): raise ValueError(said)
    its, folder = pin.pin(), tempfile.mkdtemp()
    try:
        repo = os.environ["GITHUB_REPOSITORY"]
        if not tools.is_ours(its["run"], repo): raise ValueError(f"run {its['run']} isn't one of ci-proofs here")
        tools.download(its["run"], "result-hardware", folder, repo)
        with open(folder + "/hardware.json") as f: result = json.load(f)
    finally: shutil.rmtree(folder)
    if said := fault(result, steps): raise ValueError(f"the result of run {its['run']}: {said}")
    return result


def can():
    import ci_proofs
    try: take(ci_proofs.steps_of("hardware"))
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as e:
        print(f"the test runs on a Mac: {e} {getattr(e, 'stderr', '') or ''}", file=sys.stderr); print("taken=no")
    else: print("taken=yes")


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["can"]: can()
        case ["key", commit]: print(key(commit))
        case _: sys.exit(__doc__)
