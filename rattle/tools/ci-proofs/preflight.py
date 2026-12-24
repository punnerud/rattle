#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""preflight.py: compares references, in a few seconds, before a push and first in ci-proofs. It runs no proof and no test.

    preflight.py [--tree FOLDER]                         looks, and fails with a line for each reference that leads nowhere
    preflight.py note FILE COMMIT PROGRAM LOG PATH...    for a script that measures: writes FILE, a result with what it was made from

A result is a file `*.measured.json`. It has the commit, git's own id of each file or folder that was read (`git rev-parse COMMIT:PATH`), the sha256 of the
compiler and the name of the log. Where HEAD has the same ids, the result holds. Where one differs, it is old: measure again, or write why it may stay in its
`old`. A text names a result by a link to its file.

Besides that it looks at the lists: each wrong variant's text is found in its file, and the lemma, module, crate and step that have to refuse it exist;
the lists of theorems name crates that the scripts prove; Quick's entry points are those that enable.py was written for; targets.tsv and UNCHECKED.md are right.

A list that it doesn't know is a fault too. Its shape goes into `edits_of`."""
import ast, contextlib, functools, hashlib, importlib.util, io, json, os, re, subprocess, sys
sys.dont_write_bytecode = True

A, HERE = "rattle/compiler/backend/arm64/", os.path.dirname(os.path.realpath(__file__))
ROOT = os.path.realpath(HERE + "/../../..")
faults, looked = [], {}


def git(*words, **more): return subprocess.run(["git", "-C", ROOT, *words], capture_output=True, text=True, **more).stdout
def fault(text): faults.append(text)
def count(what, n=1): looked[what] = looked.get(what, 0) + n


@functools.cache
def text_of(path):
    with open(f"{ROOT}/{path}", encoding="utf-8", errors="replace") as f: return f.read()


@functools.cache
def files(): return git("ls-files", "-z").split("\0")[:-1]


@functools.cache
def modules(): return {os.path.basename(f)[:-5] for f in files() if f.endswith(".antt")}


@functools.cache
def declared(folder):
    """The names that the AnTT files of a folder declare."""
    return {n for f in files() if f.startswith(folder) and f.endswith(".antt") for n in re.findall(r"(?m)^\s*(?:pub |abbrev |unfoldable |opaque )*([\w-]+)(?: \{.*\})?(?: :|$)", text_of(f))}


# ------------------------------------------------------------------------------------------------ results

def ids(commit, paths):
    said = git("cat-file", "--batch-check=%(objectname) %(objecttype)", input="".join(f"{commit}:{p}\n" for p in paths)).splitlines()
    return [None if s.endswith(" missing") else s.split()[0] for s in said]


def note(file, commit, program, log, paths):
    commit = git("rev-parse", "--verify", commit + "^{commit}").strip()
    found = dict(zip(paths, ids(commit, paths)))
    if not commit or None in found.values(): sys.exit(f"{commit or 'no such commit'} doesn't have {', '.join(p for p, i in found.items() if not i)}")
    with open(program, "rb") as f: own = hashlib.file_digest(f, "sha256").hexdigest()
    with open(file, "w") as f: json.dump({"commit": commit, "compiler": own, "log": os.path.basename(log), "read": found}, f, indent=1); f.write("\n")


def results():
    for path in (f for f in files() if f.endswith(".measured.json")):
        its = json.loads(text_of(path)); count("results")
        if missing := {"commit", "compiler", "log", "read"} - set(its): fault(f"{path}: has no {', '.join(sorted(missing))}"); continue
        now = ids("HEAD", list(its["read"]))
        old = [f"{p} is {'gone' if n is None else 'now ' + n[:9]}, and was {was[:9]}" for (p, was), n in zip(its["read"].items(), now) if n != was]
        if old and not its.get("old"): fault(f"{path}: old, measured at {its['commit'][:9]}: {'; '.join(old)}")
    for path in (f for f in files() if f.endswith(".md")):
        for to in re.findall(r"\]\(([^)\s#]+\.measured\.json)\)", text_of(path)):
            count("links to results")
            if os.path.normpath(os.path.join(os.path.dirname(path), to)) not in files(): fault(f"{path}: names the result {to}, which isn't there")


# ------------------------------------------------------------------------------------------------ the wrong variants

def place(name):
    """A script's name for a file, as a path here. In the tree that the scripts lay out, over/ stands in front."""
    bare = name.removeprefix("over/")
    for path in (f"{A}over/{bare}", f"rattle/{bare}", os.path.normpath(A + name)):
        if os.path.exists(f"{ROOT}/{path}"): return path


def edit(who, name, file, pairs, once):
    """Makes the edits one after another, as the scripts do."""
    path = place(file); count("wrong variants' texts", len(pairs))
    if not path: return fault(f"{who}, {name}: there is no {file}")
    text = text_of(path)
    for old, new in pairs:
        n = text.count(old)
        if not n or (once and n > 1): fault(f"{who}, {name}: {path} has {n} of: {old[:120]!r}")
        text = text.replace(old, new)


def edits_of(prove, name, it):
    """The edits of a row in one of prove.py's lists, as (file, pairs), and the module that has to refuse it, if the row names one."""
    match name, it:
        case "WRONG_WORDS", (_, old, new, module):
            along = prove.ALONG.get(it[0], [])  # one edit, or a list of them
            return [(prove.ENCODING, [(old, new)]), *((f, [(a, b)]) for f, a, b in (along if isinstance(along, list) else [along]))], module
        case "WRONG_MODEL", (_, old, new, module): return [(prove.EXECUTE, [(old, new)])], module
        case "WRONG_RICHER", (_, file, old, new, _): return [(file, [(old, new)])], None
        case "WRONG_THEOREMS", (_, pairs, module):  # the script changes the module's own file, or Linking.antt
            own = f"theorems/lemmas/{module}.antt"
            return [(own if (at := place(own)) and pairs[0][0] in text_of(at) else prove.LINKING, pairs)], module
        case "WRONG_ROUTINES", (_, _, file, old, new, _): return [(file, [(old, new)])], None
        case "WRONG_PROGRAMS", (_, file, pairs, module): return [(file, pairs)], module
        case "WRONG_CODE", (_, file, old, new, *_): return [(file, [(old, new)])], None
        case "WRONG_ORDER", _: return [], None  # order/'s own script holds its texts, and makes all the changes in memory
    return None


def of_prove(prove):
    names = [n for n in vars(prove) if n.startswith("WRONG_") and isinstance(getattr(prove, n), (list, tuple))]
    for name in names:
        for it in getattr(prove, name):
            try: found = edits_of(prove, name, it)
            except (TypeError, ValueError): found = None
            if found is None: fault(f"prove.py's {name}: preflight.py doesn't know its shape"); break
            for file, pairs in found[0]: edit("prove.py", it[0], file, pairs, name != "WRONG_PROGRAMS")
            if found[1] and found[1] not in modules(): fault(f"prove.py, {it[0]}: no module is named {found[1]}")
    for name, (file, pairs) in prove.PROOFS.items(): edit("prove.py", "the proof of " + name, file, pairs, True)
    for name, file, pair in (("code of one byte", prove.WRITER, prove.ODD_CODE), ("a stub for a NearWord", prove.FIELDS, prove.WORD_WITH_STUB),
                             ("a reference that may get a stub", prove.REFERENCES, prove.FIELD_WITH_STUB), ("a plain load", prove.LINES, prove.PLAIN_LOAD)): edit("prove.py", name, file, [pair], True)


def of_script(its, part, crates):
    """performs/prove.py's and quick/prove.py's rows: a name, a file, the text, what takes its place, and who refuses it."""
    for name, file, old, new, where in its.WRONG:
        if part == "o3" and not isinstance(old, str):
            for f in dict.fromkeys(f for f, *_ in old): edit(part, name, f, [(a, b) for g, a, b in old if g == f], False)
        else: edit(part, name, file, [(old, new)] if isinstance(old, str) else list(zip(old, new, strict=True)), False)
        if where is None: continue
        if part == "o3":
            crate, _, step = where.partition(" ")
            if crate not in crates or step not in ("contracts", "theorem"): fault(f"o3, {name}: {where} isn't a crate and a step")
        else:
            try: its.refused_by((name, file, old, new, where))
            except Exception as e: fault(f"quick, {name}: nothing can refuse it in {where}: {e}")


def constants(path):
    """What a script gives names to at its outermost level with texts, lists and other such names alone. The script itself doesn't run."""
    found = {}
    for it in ast.parse(text_of(path)).body:
        if not isinstance(it, ast.Assign) or any(isinstance(n, (ast.Call, ast.Attribute, ast.ListComp, ast.DictComp, ast.GeneratorExp, ast.Lambda)) for n in ast.walk(it.value)): continue
        with contextlib.suppress(NameError, TypeError, KeyError): exec(compile(ast.Module([it], []), path, "exec"), {"__builtins__": {}}, found)
    return found


def of_darwin():
    path = A + "darwin/tests/wrong.py"
    if path not in files(): return
    its = constants(path)
    for name, (of, old, new, *step) in {**its["wrong"], **its.get("controls", {})}.items():
        for file in of.split():
            at = f"{A}../macho/{file}" if file.startswith("image/") else f"{A}darwin/{file}"
            at = os.path.normpath(at); count("wrong variants' texts")
            if at not in files(): fault(f"darwin, {name}: there is no {at}")
            elif old not in text_of(at): fault(f"darwin, {name}: {at} has 0 of: {old[:120]!r}")
        if step and not of.endswith(".rt"): lemma("darwin, " + name, step[0], (A + "darwin/", "rattle/compiler/backend/macho/"))
    for name in its.get("alarms", []) + its.get("rings", []): lemma("darwin's alarms", name, (A + "darwin/",))


def of_words():
    path = A + "runtime_words/wrong.py"
    if path not in files(): return
    its = constants(path)
    if unknown := {n for n in its if n.startswith("WRONG")} - {"WRONG", "WRONG_PAIRS"}: fault(f"{path}: preflight.py doesn't know the shape of {', '.join(sorted(unknown))}")
    for name, *_ in its.get("WRONG", []) + its.get("WRONG_PAIRS", []): lemma("runtime_words", name, (A + "runtime_words/",))
    for name, old, *_ in its.get("WRONG_PAIRS", []):
        count("wrong variants' texts")
        if old not in text_of("rattle/compiler/backend/runtime/words/specs/Pairs.antt"): fault(f"runtime_words, {name}: Pairs.antt has 0 of: {old!r}")


def lemma(who, name, folders):
    count("lemmas that have to refuse")
    if not any(name in declared(f) for f in folders): fault(f"{who}: nothing in {' or '.join(folders)} declares {name}")


# ------------------------------------------------------------------------------------------------ the other lists

def rows(path, crates):
    """A row is `Rattle-CRATE-...`, and its hash is only for recheck.py, which reads the terms."""
    if path not in files(): return
    seen = set()
    for line in text_of(path).splitlines():
        if line.startswith("#") or not line.strip(): continue
        count("rows of theorems"); name = line.split("\t")[0]; m = re.match(r"Rattle-(\w+)-", name)
        if name in seen: fault(f"{path}: {name} is there twice")
        seen.add(name)
        if m and m[1] not in crates: fault(f"{path}: {name} is about {m[1]}, which the script doesn't prove")


def entry_points():
    """enable.py gives each function of Quick's encoder an ARM64 body. One that it doesn't know stops the Mac's build of Quick."""
    path, at = "rattle/tools/arm64-port/M5-quick/enable.py", "rattle/compiler/backend/codegen/quick/src/encode/"
    if path not in files(): return
    text = text_of(path)
    count_of, table = re.search(r"len\(seen\) != (\d+)", text), re.search(r"^supported = (\{.*?^\})", text, re.M | re.S)
    if not count_of or not table: return fault(f"{path}: preflight.py doesn't find its list any more")
    known = set(re.findall(r'^    \("(\w+)", "(\w+)"\):', table[1], re.M))
    has = {(m, n) for m in ("control", "words", "floats", "vectors") for n in re.findall(r"(?m)^pub fn (\w+)<level l>\(out: &mut Encoder", text_of(f"{at}{m}.rt"))}
    count("entry points", len(has))
    if len(has) != int(count_of[1]): fault(f"{path}: is written for {count_of[1]} entry points, and the encoder has {len(has)}. Not named in it: {', '.join('.'.join(e) for e in sorted(has - known))}")
    if gone := known - has: fault(f"{path}: names {', '.join('.'.join(e) for e in sorted(gone))}, which the encoder doesn't have")


def by_itself(what, *words):
    """A check that a script has already."""
    r = subprocess.run([sys.executable, "-B", *words], capture_output=True, text=True, cwd=ROOT); count(what)
    if r.returncode: fault(f"{what}: {(r.stdout + r.stderr).strip()[-1500:]}")


def look():
    import importlib
    sys.path.insert(0, f"{ROOT}/rattle/tools/ci-proofs")
    ci = importlib.import_module("ci_proofs")
    results()
    prove = ci.load()
    of_prove(prove); rows(A + "statements.tsv", set(prove.CRATES))
    its = {}
    for part in ("quick", "o3"):  # quick's script loads O3's
        if part in ci.SCRIPTS and not its and ci.has_script(part): its[part] = ci.load_script(part)
    if "quick" in its: its["o3"] = its["quick"].performs
    for part, folder in (("quick", "quick/"), ("o3", "performs/")):
        if part not in its: continue
        crates = set(its[part].prove.CRATES)
        of_script(its[part], part, crates); rows(f"{A}{folder}statements.tsv", crates)
    of_darwin(); of_words(); entry_points()
    by_itself("targets.tsv", A + "targets.py")
    if hasattr(ci, "same_unchecked"): by_itself("UNCHECKED.md", "rattle/tools/ci-proofs/ci_proofs.py", "unchecked")


def main():
    global ROOT
    words = sys.argv[1:]
    if words[:1] == ["note"] and len(words) > 5: return note(words[1], words[2], words[3], words[4], words[5:])
    if words[:1] == ["--tree"] and len(words) == 2: ROOT = os.path.realpath(words[1])
    elif words: sys.exit(__doc__)
    look()
    print("looked at " + ", ".join(f"{n} {what}" for what, n in looked.items()))
    if faults: print("\n".join(faults)); sys.exit(f"preflight: {len(faults)} references that don't hold")
    print("preflight: every reference holds")


if __name__ == "__main__": main()
