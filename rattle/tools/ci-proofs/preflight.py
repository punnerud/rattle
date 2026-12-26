#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""preflight.py: compares references, in a few seconds, before a push and first in ci-proofs. It runs no proof and no test.

    preflight.py [--tree FOLDER]                         looks, and fails with a line for each reference that leads nowhere
    preflight.py [--tree FOLDER] note FILE COMMIT PROGRAM LOG PATH...    for a script that measures: writes FILE, a result with what it was made from

A result is a file `*.measured.json`. It has the commit, git's own id of each file or folder that was read (`git rev-parse COMMIT:PATH`), the sha256 of the
compiler and the name of the log. Where HEAD has the same ids, the result holds. Where one differs, it is old: measure again, or write why it may stay in its
`old`. A text names a result by a link to its file.

Besides that it looks at the lists: each wrong variant's text is found in its file, and the lemma, module, crate and step that have to refuse it exist;
each name that a variant brings in stands in some source;
the lists of theorems name crates that the scripts prove; Quick's entry points are those that enable.py was written for; targets.tsv and UNCHECKED.md are right;
and the sources that a Python script below tools/arm64-port names are there, as far as its text gives the path.

A list that it doesn't know is a fault too. Its shape goes into `edits_of`."""
import ast, contextlib, functools, hashlib, importlib.util, io, json, os, re, subprocess, sys
sys.dont_write_bytecode = True

A, HERE = "rattle/compiler/backend/arm64/", os.path.dirname(os.path.realpath(__file__))
ROOT = os.path.realpath(HERE + "/../../..")
faults, looked = [], {}
brought = {}  # each wrong variant's row, with the names that its changed files have and didn't have, and their new texts


def git(*words, **more): return subprocess.run(["git", "-C", ROOT, *words], capture_output=True, text=True, **more).stdout
def fault(text): faults.append(text)
def count(what, n=1): looked[what] = looked.get(what, 0) + n


@functools.cache
def text_of(path):
    with open(f"{ROOT}/{path}", encoding="utf-8", errors="replace") as f: return f.read()


def line_of(path, text):
    """The file and the line to correct: where the text stands first, or the file alone."""
    n = text_of(path).find(text)
    return f"{path}:{text_of(path).count(chr(10), 0, n) + 1}" if n >= 0 else path


def row(script, name):
    """The line of a script's row, which begins with its name."""
    return f"{line_of(script, json.dumps(name, ensure_ascii=False))}: {name}"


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
    paths = [os.path.normpath(p) for p in paths]
    if inside := [p for p in paths if os.path.realpath(file).startswith(f"{ROOT}/{p}/")]: sys.exit(f"{file} would be a part of {', '.join(inside)}, so it would be old as soon as it is added")
    commit = git("rev-parse", "--verify", commit + "^{commit}").strip()
    found = dict(zip(paths, ids(commit, paths)))
    if not commit or None in found.values(): sys.exit(f"{commit or 'no such commit'} doesn't have {', '.join(p for p, i in found.items() if not i)}")
    if not os.path.isfile(program): sys.exit(f"there is no compiler {program}")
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
            if os.path.normpath(os.path.join(os.path.dirname(path), to)) not in files(): fault(f"{line_of(path, to)}: names the result {to}, which isn't there")


# ------------------------------------------------------------------------------------------------ the wrong variants

def place(name):
    """A script's name for a file, as a path here. In the tree that the scripts lay out, over/ stands in front."""
    bare = name.removeprefix("over/")
    for path in (f"{A}over/{bare}", f"rattle/{bare}", os.path.normpath(A + name)):
        if os.path.exists(f"{ROOT}/{path}"): return path


PROVE, VARIANTS = A + "prove.py", A + "variants.py"


NAMED_IN = (".antt", ".rt", ".rs")


def edit(script, name, file, pairs, once, changed=None):
    """Makes the edits one after another, as the scripts do. `changed` has the texts of the files after a row's earlier edits."""
    changed = {} if changed is None else changed
    path = place(file); count("wrong variants' texts", len(pairs))
    if not path: return fault(f"{row(script, name)}: there is no {file}")
    text = changed.get(path) or text_of(path)
    for old, new in pairs:
        n = text.count(old)
        if not n or (once and n > 1): fault(f"{row(script, name)}: {path} has {n} of: {old[:120]!r}")
        text = text.replace(old, new)
    changed[path] = text
    if path.endswith(NAMED_IN):
        new, texts = brought.setdefault((script, name), (set(), {}))
        old_lines = set(text_of(path).split("\n"))  # only the lines that are new are read for names, as that is much faster
        new |= names_in("\n".join(l for l in text.split("\n") if l not in old_lines)) - names_of(path); texts[path] = text


NAMED = r"(?m)^\s*(?:(?:pub(?:\(crate\))?|abbrev|const|unsafe) )*(?:fn %s\b|%s :(?: |$))"


NAME = r"(?<![\w'])[^\W\d][\w']*(?:-[^\W\d][\w']*)*"


def names_in(text): return set(re.findall(NAME, re.sub(r"(//|--\s).*", "", text)))


@functools.cache
def names_of(path): return frozenset(names_in(text_of(path)))


def declares(name, text):
    """Whether the text declares or binds the name: a declaration or a signature, a function, a `let`, or a variable."""
    it = re.escape(name)
    return re.search(rf"(?m)^\s*(?:(?:pub(?:\(crate\))?|abbrev|unfoldable|opaque|const|unsafe) )*(?:fn {it}\b|{it}(?: \{{.*\}})?(?: :|$))|\b(?:let(?: mut)?|const|fn|struct|enum) {it}\b|[λ∀∃]\s*(?:[\w']+\s+)*{it}\b|[({{|]\s*(?:[\w']+\s+)*{it}\s*:|\bas {it}\b", text) is not None


def of_names():
    """Each name that a row brings into a file has to stand somewhere in the sources, or the row has to declare it. A row with a name
    that nothing has is refused for that name, which shows nothing. It doesn't say that the name is in scope or has the right type.
    A name with a hyphen may be one that AnTT makes itself, such as that of a goal, so those are left out."""
    wanted = {}
    for key, (new, texts) in brought.items():
        for name in sorted(new):
            if "-" in name: continue
            count("names that wrong variants bring in")
            if not any(declares(name, text) for text in texts.values()): wanted.setdefault(name, []).append(key)
    # First in the crates of the files that the rows edit, where most of the names are. Only the rest is looked for in all sources, by git,
    # which is slow with many names at once.
    near = {re.sub(r"/(src|specs|lemmas|proofs)/.*", "", path) + "/" for _, texts in brought.values() for path in texts}
    missing = set(wanted)
    for path in files():
        if missing and path.endswith(NAMED_IN) and any(path.startswith(folder) for folder in near) and os.path.isfile(f"{ROOT}/{path}"):
            text = text_of(path)
            if found := {name for name in missing if name in text}: missing -= found & set(re.findall(NAME, text))
    if missing:
        said = subprocess.run(["git", "-C", ROOT, "grep", "-h", "-w", "-F", *(w for name in sorted(missing) for w in ("-e", name)), "--", *("*" + end for end in NAMED_IN)], capture_output=True, text=True, errors="replace")
        if said.returncode not in (0, 1): return fault(f"the sources couldn't be searched for names: {said.stderr[:500]}")
        count("names looked for in all sources", len(missing))
        missing -= set(re.findall(NAME, said.stdout))
    for name in sorted(missing):
        for script, it in wanted[name]: fault(f"{row(script, it)}: no source has the name {name}, which the row brings in")


def of_theorem(prove, name, steps, edits, claim):
    """A variant that brings a proof of its own: its steps, its edits in their order, and the lemma that has to refuse it, which it may bring too."""
    for step in steps:
        crate, _, kind = step.partition(" ")
        if crate not in prove.CRATES or kind not in ("contracts", "theorem"): fault(f"{row(VARIANTS, name)}: {step} isn't a crate and a step")
    changed = {}
    for file, old, new in edits: edit(VARIANTS, name, file, [(old, new)], True, changed)
    if claim is None: return
    count("lemmas that have to refuse")
    if not any(re.search(NAMED % (re.escape(claim), re.escape(claim)), text) for text in changed.values()) and claim not in declared("rattle/compiler/backend/"):
        fault(f"{row(VARIANTS, name)}: nothing declares {claim}")


def edits_of(prove, name, it):
    """The edits of a row in one of prove.py's lists, as (file, pairs), and the module that has to refuse it, if the row names one."""
    match name, it:
        case "WRONG_WORDS", (_, old, new, module):
            along = getattr(prove, "ALONG", {}).get(it[0], [])  # one edit, or a list of them
            return [(prove.ENCODING, [(old, new)]), *((f, [(a, b)]) for f, a, b in (along if isinstance(along, list) else [along]))], module
        case "WRONG_MODEL", (_, old, new, module):
            along = getattr(prove, "MODEL_ALONG", {}).get(it[0])
            return [(prove.EXECUTE, [(old, new)]), *([along] if along else [])], module
        case "WRONG_RICHER", (_, file, old, new, _): return [(file, [(old, new)])], None
        case "WRONG_THEOREMS", (_, ([str(), *_] as steps, edits), claim): of_theorem(prove, it[0], steps, edits, claim); return [], None
        case "WRONG_THEOREMS", (_, pairs, module):  # the script changes the module's own file, or Linking.antt
            own = f"theorems/lemmas/{module}.antt"
            return [(own if (at := place(own)) and pairs[0][0] in text_of(at) else prove.LINKING, pairs)], module
        case "WRONG_RACES", (_, pairs, module): return [(f"theorems/lemmas/{module}.antt", pairs)], module
        case "WRONG_THREADS", (file, _, old, new, _, *more):  # in the thread model. A pair of texts means all from the first to the second
            its = [(file, old, new), *(edit for edits in more for edit in edits)]
            return [(f"../refinement/threads/src/{f}.antt", [(a, b)]) for f, a, b in its if isinstance(a, str)], None
        case "WRONG_SYSTEM", (_, file, pairs, module): return [(os.path.normpath(f"darwin/lemmas/{file}.antt"), pairs)], module
        case "WRONG_MACOS", (_, file, pairs, module): return [(file, pairs)], module
        case "WRONG_ROUTINES", (_, _, file, old, new, _): return [(file, [(old, new)])], None
        case "WRONG_STEPS", (file, _, old, new): return [(file, [(old, new)])], None
        case "WRONG_PROGRAMS", (_, file, pairs, module): return [(file, pairs)], module
        case "WRONG_CODE", (_, file, old, new, *_): return [(file, [(old, new)])], None
        case "WRONG_LIMITS", (_, old, new):  # in all of FORMS alike, but the second may lack the text. What goes along is in one of them
            has = lambda f, text: (at := place(f)) and text in text_of(at)
            along = [(next((f for f in prove.FORMS if has(f, a)), prove.FORMS[1]), [(a, b)]) for a, b in prove.LIMITS_ALONG.get(it[0], [])]
            return [(f, [(old, new)]) for f in prove.FORMS if f != prove.FORMS[1] or has(f, old)] + along, None
        case ("WRONG_ENCODER" | "WRONG_WRITER"), (_, old, new, _): return [(prove.ENCODER if name == "WRONG_ENCODER" else prove.WRITER, [(old, new)])], None
        case "WRONG_ORDER", _: return [], None  # order/'s own script holds its texts, and makes all the changes in memory
    return None


def of_prove(prove):
    names = [n for n in vars(prove) if n.startswith("WRONG_") and isinstance(getattr(prove, n), (list, tuple))]
    for name in names:
        for it in getattr(prove, name):
            try: found = edits_of(prove, name, it)
            except (TypeError, ValueError): found = None
            if found is None: fault(f"{line_of(PROVE, name + ' = ')}: preflight.py doesn't know the shape of {name}. Teach it in edits_of"); break
            for file, pairs in found[0]: edit(PROVE, it[0], file, pairs, name not in ("WRONG_PROGRAMS", "WRONG_LIMITS"))
            if found[1] and found[1] not in modules(): fault(f"{row(PROVE, it[0])}: no module is named {found[1]}")
    for name, (file, pairs) in prove.PROOFS.items(): edit(PROVE, name, file, pairs, True)
    for name, claim in getattr(prove, "MODEL_CLAIMS", {}).items(): lemma(row(PROVE, name), claim, (A + "theory/lemmas/",))
    if (its := set(getattr(prove, "MODEL_CLAIMS", {}))) and its != {name for name, *_ in prove.WRONG_MODEL}: fault(f"{line_of(PROVE, 'MODEL_CLAIMS = ')}: doesn't name the same as WRONG_MODEL")
    for name, file in (("ODD_CODE", "WRITER"), ("WORD_WITH_STUB", "FIELDS"), ("FIELD_WITH_STUB", "REFERENCES"), ("PLAIN_LOAD", "LINES")):
        if not hasattr(prove, name): continue
        file = getattr(prove, file)
        old = getattr(prove, name)[0]; count("wrong variants' texts"); path = place(file)
        if not path or text_of(path).count(old) != 1: fault(f"{line_of(PROVE, name + ' = ')}: {path or file} has {text_of(path).count(old) if path else 0} of: {old[:120]!r}")


def of_script(its, part, crates):
    """performs/prove.py's and quick/prove.py's rows: a name, a file, the text, what takes its place, and who refuses it."""
    script = A + ("performs/prove.py" if part == "o3" else "quick/prove.py")
    for name, file, old, new, where, *more in its.WRONG:
        if new is None or (part == "o3" and not isinstance(old, str)):
            for f in dict.fromkeys(f for f, *_ in old): edit(script, name, f, [(a, b) for g, a, b in old if g == f], False)
        else: edit(script, name, file, [(old, new)] if isinstance(old, str) else list(zip(old, new, strict=True)), False)
        if where is None: continue
        if more and more[0]:  # the lemma where, which the variant may bring too
            count("lemmas that have to refuse")
            brought = "" if isinstance(old, str) else "\n".join(b for *_, b in old)
            if not re.search(NAMED % (re.escape(more[0]), re.escape(more[0])), brought) and more[0] not in declared("rattle/compiler/backend/"): fault(f"{row(script, name)}: nothing declares {more[0]}")
        if part == "o3":
            crate, _, step = where.partition(" ")
            if crate not in crates or step not in ("contracts", "theorem"): fault(f"{row(script, name)}: {where} isn't a crate and a step")
        else:
            try: its.refused_by((name, file, old, new, where))
            except Exception as e: fault(f"{row(script, name)}: nothing can refuse it in {where}: {e}")


def constants(path):
    """What a script gives names to at its outermost level with texts, lists and other such names alone, with what `|=` adds to
    them later. The script itself doesn't run."""
    found = {}
    for it in ast.parse(text_of(path)).body:
        if not (isinstance(it, ast.Assign) or isinstance(it, ast.AugAssign) and isinstance(it.op, ast.BitOr)) or any(isinstance(n, (ast.Call, ast.Attribute, ast.ListComp, ast.DictComp, ast.GeneratorExp, ast.Lambda)) for n in ast.walk(it.value)): continue
        with contextlib.suppress(NameError, TypeError, KeyError): exec(compile(ast.Module([it], []), path, "exec"), {"__builtins__": {}}, found)
    return found


def of_darwin():
    path = A + "darwin/tests/wrong.py"
    if path not in files(): return
    its = constants(path)
    for name, (of, old, new, *step) in {**its["wrong"], **its.get("controls", {})}.items():
        paths = [f"rattle/compiler/backend/macho/{file}" if file.startswith("image/") else f"{A}darwin/{file}" for file in of.split()]
        for it in paths:
            if it not in files(): fault(f"{row(path, name)}: there is no {it}")
        there = [it for it in paths if it in files()]; count("wrong variants' texts", len(there))
        # One text is in each of the files. Of several, each is in at least one.
        for text in old if isinstance(old, tuple) else (old,):
            lacks = [it for it in there if text not in text_of(it)]
            if lacks and (isinstance(old, str) or lacks == there): fault(f"{row(path, name)}: {' and '.join(lacks)} has 0 of: {text[:120]!r}")
        if step and not of.endswith(".rt"): lemma(row(path, name), step[0], (A + "darwin/", "rattle/compiler/backend/macho/"))
    # A row of `solved` changes a proof, and the script then puts that change into a row of `wrong`.
    for name, (of, old, _) in its.get("solved", {}).items():
        count("wrong variants' texts")
        if not any(f"{A}darwin/{it}" in files() and old in text_of(f"{A}darwin/{it}") for it in of.split()): fault(f"{row(path, name)}: none of {of} has: {old[:120]!r}")
    for name in its.get("alarms", []) + its.get("rings", []): lemma(row(path, name), name, (A + "darwin/",))


def of_words():
    path = A + "runtime_words/wrong.py"
    if path not in files(): return
    its = constants(path)
    if unknown := {n for n in its if n.startswith("WRONG")} - {"WRONG", "WRONG_PAIRS"}: fault(f"{path}: preflight.py doesn't know the shape of {', '.join(sorted(unknown))}")
    for name, *_ in its.get("WRONG", []) + its.get("WRONG_PAIRS", []): lemma(row(path, name), name, (A + "runtime_words/",))
    for name, old, *_ in its.get("WRONG_PAIRS", []):
        count("wrong variants' texts")
        if old not in text_of("rattle/compiler/backend/runtime/words/specs/Pairs.antt"): fault(f"{line_of(path, json.dumps(old))}: {name}: Pairs.antt has 0 of: {old!r}")


def lemma(who, name, folders):
    count("lemmas that have to refuse")
    if not any(name in declared(f) for f in folders): fault(f"{who}: nothing in {' or '.join(folders)} declares {name}")


# ------------------------------------------------------------------------------------------------ paths in the port's checks

PORT = "rattle/tools/arm64-port/"
SOURCES = re.compile(r"rattle/(compiler|library|logic|bootstrap|bazel|antt|tests)/")


class Unknown(Exception): pass


def path_given(n, names, script):
    """The text that an expression gives, if that is known without running anything."""
    known = lambda n: path_given(n, names, script)
    match n:
        case ast.Constant(value=str()): return n.value
        case ast.Name(id="__file__"): return f"{ROOT}/{script}"
        case ast.Name(ctx=ast.Load()) if n.id in names: return names[n.id]
        case ast.BinOp(op=ast.Div()): return os.path.join(known(n.left), known(n.right))
        case ast.BinOp(op=ast.Add()): return known(n.left) + known(n.right)
        case ast.JoinedStr(): return "".join(known(v.value if isinstance(v, ast.FormattedValue) else v) for v in n.values)
        case ast.Attribute(attr="parent"): return os.path.dirname(known(n.value))
        case ast.Subscript(value=ast.Attribute(attr="parents"), slice=ast.Constant(value=int())):
            path = known(n.value.value)
            for _ in range(n.slice.value + 1): path = os.path.dirname(path)
            return path
        case ast.Call():
            match ast.unparse(n.func):
                case "Path" | "pathlib.Path" | "os.path.join" | "str" if n.args: return os.path.join(*map(known, n.args))
                case "os.path.dirname": return os.path.dirname(known(n.args[0]))
                case "os.path.abspath" | "os.path.realpath" | "os.path.normpath": return os.path.normpath(known(n.args[0]))
            if isinstance(n.func, ast.Attribute) and n.func.attr in ("resolve", "absolute"): return os.path.normpath(known(n.func.value))
            if isinstance(n.func, ast.Attribute) and n.func.attr == "joinpath": return os.path.join(known(n.func.value), *map(known, n.args))
    raise Unknown


def paths_in(script):
    """Each path that a Python script names, with its line. Statements are read in their order, as a name may get another value on the way,
    and a name whose value isn't known has none. A part of a longer path isn't given by itself."""
    found, later, top = [], [], {}
    def look(node, names):
        try:
            its = path_given(node, names, script)
            found.append((node.lineno, its))
        except Unknown:
            for c in ast.iter_child_nodes(node):
                if isinstance(c, (ast.expr, ast.keyword, ast.comprehension)): look(c, names)
    def forget(names, node): [names.pop(n.id, None) for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)]
    def visit(body, names):
        for s in body:
            if isinstance(s, (ast.FunctionDef, ast.ClassDef)): later.append((s, names)); continue
            for c in ast.iter_child_nodes(s):
                if isinstance(c, ast.withitem): look(c.context_expr, names)
                elif isinstance(c, ast.expr): look(c, names)
            if isinstance(s, ast.Assign):
                for to in s.targets:
                    both = isinstance(to, ast.Tuple) and isinstance(s.value, ast.Tuple) and len(to.elts) == len(s.value.elts)
                    for x, y in list(zip(to.elts, s.value.elts)) if both else [(to, s.value)]:
                        try: its = path_given(y, names, script) if isinstance(x, ast.Name) else None
                        except Unknown: its = None
                        forget(names, x)
                        if its is not None: names[x.id] = its
            elif isinstance(s, (ast.For, ast.With, ast.AugAssign)): forget(names, s)
            for part in ("body", "orelse", "finalbody"): visit(getattr(s, part, []), names)
            for h in getattr(s, "handlers", []): visit(h.body, names)
    visit(ast.parse(text_of(script)).body, top)
    while later:
        f, names = later.pop(); own = top | names
        if isinstance(f, ast.FunctionDef):
            for a in ast.walk(f.args):
                if isinstance(a, ast.arg): own.pop(a.arg, None)
        visit(f.body, own)
    return found


def of_port():
    """The sources that the checks below tools/arm64-port read. Such a check runs only on a Mac, late, and in its own folder, so a path is seen from there."""
    for script in files():
        if not script.startswith(PORT) or not script.endswith(".py"): continue
        for line, path in sorted(set(paths_in(script))):
            if "\n" in path or "*" in path or len(path) > 300: continue
            at = os.path.relpath(os.path.join(ROOT, os.path.dirname(script), path), ROOT)
            if not SOURCES.match(at): continue
            count("paths in the port's checks")
            if not os.path.lexists(f"{ROOT}/{at}"): fault(f"{script}:{line}: there is no {at}")


# ------------------------------------------------------------------------------------------------ the other lists

def rows(path, crates):
    """A row is `Rattle-CRATE-...`, and its hash is only for recheck.py, which reads the terms."""
    if path not in files(): return
    seen = set()
    for n, line in enumerate(text_of(path).splitlines(), 1):
        if line.startswith("#") or not line.strip(): continue
        count("rows of theorems"); name = line.split("\t")[0]; m = re.match(r"Rattle-(\w+)-", name)
        if name in seen: fault(f"{path}:{n}: {name} is there twice")
        seen.add(name)
        if m and m[1] not in crates: fault(f"{path}:{n}: {name} is about {m[1]}, which the script doesn't prove")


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
    if len(has) != int(count_of[1]): fault(f"{line_of(path, 'len(seen) != ')}: is written for {count_of[1]} entry points, and the encoder has {len(has)}. Not named in it: {', '.join('.'.join(e) for e in sorted(has - known))}")
    for module, name in sorted(known - has): fault(f"{line_of(path, f'("{module}", "{name}")')}: names {module}.{name}, which the encoder doesn't have")


def by_itself(what, *words):
    """A check that a script has already."""
    r = subprocess.run([sys.executable, "-B", *words], capture_output=True, text=True, cwd=ROOT); count(what)
    if r.returncode: fault(f"{what}: {(r.stdout + r.stderr).strip()[-1500:]}")


def of_macos_hash():
    """The pinned macOS list, where the generated crate is there: Linux's, with the macOS libraries, as the sources have
    them, in the place of its RattleSystem."""
    made = f"{ROOT}/rattle/build/compiler/proving/logic-hashes/src/lib.rt"
    if not os.path.isfile(made): return
    def line(name, library):
        at = f"{ROOT}/rattle/logic/macos/{library}/src"
        names = sorted(os.path.relpath(os.path.join(d, f), at) for d, _, fs in os.walk(at) for f in fs if f.endswith(".antt"))
        data = b"".join(open(f"{at}/{n}", "rb").read() + b"\0" for n in names)
        return " ".join([name, hashlib.sha256(len(data).to_bytes(8, "little") + data).hexdigest(), *names])
    text = open(made).read()
    lists = [re.search(rf'pub const {n}: &str = "([^"]*)";', text) for n in ("HASHES", "MACOS_HASHES")]
    count("pinned macOS set")
    of_macos = [line("RattleMacos", "calls"), line("RattleMacosSignatures", "signatures"), line("RattleSystem", "system")]
    expected = None
    if all(lists):
        expected = "".join(f"{l}\n" for it in lists[0][1].splitlines()
                           for l in (of_macos if it.startswith("RattleSystem ") else [it]))
    if expected is None or lists[1][1] != expected:
        fault("rattle/build/compiler/proving/logic-hashes/src/lib.rt: MACOS_HASHES isn't Linux's list with rattle/logic/macos as its RattleSystem; generate it again")


def look():
    import importlib
    brought.clear()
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
    of_names(); of_darwin(); of_words(); entry_points(); of_port(); of_macos_hash()
    by_itself("targets.tsv", A + "targets.py")
    if hasattr(ci, "same_unchecked"): by_itself("UNCHECKED.md", "rattle/tools/ci-proofs/ci_proofs.py", "unchecked")
    by_itself("original.tsv", "rattle/tools/ci-proofs/original.py")


def main():
    global ROOT
    words = sys.argv[1:]
    if words[:1] == ["--tree"] and len(words) > 1: ROOT, words = os.path.realpath(words[1]), words[2:]
    if words[:1] == ["note"] and len(words) > 5: return note(os.path.join(ROOT, words[1]), words[2], words[3], words[4], words[5:])
    if words: sys.exit(__doc__)
    look()
    print("looked at " + ", ".join(f"{n} {what}" for what, n in looked.items()))
    if faults: print("\n".join(faults)); sys.exit(f"preflight: {len(faults)} references that don't hold")
    print("preflight: every reference holds")


if __name__ == "__main__": main()
