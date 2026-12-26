#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""ci_proofs.py: the full check of the proofs in parts, for jobs on different machines. See README.md.

    ci_proofs.py plan PARTS                     the jobs for these parts, for $GITHUB_OUTPUT
    ci_proofs.py expected PARTS                 every step that has to have a result
    ci_proofs.py unchecked                      fails unless UNCHECKED.md names each crate whose theorem isn't checked on ARM64, and no other
    ci_proofs.py run JOB OUT                    runs a job's steps. Its result is OUT/JOB.json, also if it fails
    ci_proofs.py pack JOB OUT ARCHIVE           packs what later jobs need from a job, and notes the archive's sum
    ci_proofs.py unpack ARCHIVE OUT [SUM]       unpacks it, if it has that sum
    ci_proofs.py earlier JOB FOLDER             fetches what an earlier run of this job left, if the same compiler ran in it
    ci_proofs.py verdict PARTS RESULTS NEEDS    fails unless every expected step was accepted. NEEDS is GitHub's `needs`, as a file

PARTS is some of: arm64 recheck hardware x86 x86-all x86-tests o3 quick shared library. `all` is the first three, and `all o3` adds one. We prove macOS only, so
the parts about x86-64 are a run of their own.
`shared` and `library` are in our rounds too: `shared` is the crates that the Mac compiler ships with the original's files, whose theorem
no ARM64 part proves, and `library` the standard library for aarch64-macos. The steps are prove.py's own functions, so an edit to that
script or to its lists comes along. $COMMIT and $RUN say what is checked, and in which run. With $EARLIER, a folder from `earlier`,
`run` takes the steps from there whose whole input is the same. That is never a full check from nothing. With $PUT_TOGETHER=yes it only
takes those that a run from nothing ran, by the checker that pin.json names."""
import contextlib, functools, hashlib, importlib.util, io, json, os, re, shutil, struct, subprocess, sys, tempfile, threading, time, glob

import one_step, own_checks, pin

HERE = os.path.dirname(os.path.realpath(__file__))
REPO = os.path.realpath(HERE + "/../../..")
ARM64 = REPO + "/rattle/compiler/backend/arm64"
PARTS = ("arm64", "recheck", "hardware", "darwin")
FROM_NOTHING, TOGETHER = os.environ.get("FROM_NOTHING") == "yes", os.environ.get("PUT_TOGETHER") == "yes"
with open(one_step.__file__, "rb") as f: STEP = hashlib.file_digest(f, "sha256").hexdigest()
# Only when they are named: the x86-64 theorems of the compiler's other crates, and what two scripts prove on ARM64.
MORE = ("x86", "x86-all", "x86-tests", "o3", "quick", "shared", "library")
# Those scripts, what each is about, and the functions that a job calls. An older script without them can't be run a part at a time.
SCRIPTS = {"o3": ("performs/prove.py", "the optimizer", ("left_out", "crates_needed", "theorems_needed", "one_wrong")),
           "quick": ("quick/prove.py", "Quick", ("left_out", "crates_needed", "theorems_needed", "refused_by", "one_wrong", "lay_out_all"))}
# full7: the crates whose x86-64 theorems we run before a release, beside check.sh.
X86 = "heap assembler object runtime hosted adapters x64_backend codegen macho_image macho link resolve cli rattle".split()
# Crates below those that have no theorem, by their own README.md, and the ones in X86 whose theorems rest on what they claim. There are none now.
UNPROVED = {}
X86_TOPS = ("compiler/cli/rattle", "compiler/backend/link", "compiler/resolve")
AXIOMS = {"rattle": ["antt"]}  # what BUILD.bazel lets a crate assume. The step isn't given it, so it must do without.
GROUPS = {"arm64-theorems": 4, "arm64-wrong": 4, "x86-theorems": 4, "x86-all": 12, "x86-tests": 8, "x86-shared": 12, "o3-wrong": 10, "quick-theorems": 4, "quick-wrong": 10, "darwin-wrong": 6}
# Seconds on a busy Mac with one thread, from our logs. They only decide which steps go together.
SECONDS = {"x64_backend": 600, "layout": 520, "runtime": 410, "recipes": 290, "assembler": 260, "link": 260, "object": 200,
           "arm64_theory": 140, "table_listings": 135, "tables": 100, "resolve": 1260, "rattle": 510, "cli": 225, "macho": 192, "codegen": 210}
# The crates whose theorem isn't checked on ARM64, with what isn't known because of it.
UNCHECKED = REPO + "/rattle/tools/arm64-port/M7/UNCHECKED.md"
# The changes that prove.py tries one at a time, each in a function of its own.
SINGLE = {"odd_code": "code of one byte that can be loaded", "word_with_stub": "a stub for a NearWord", "field_with_stub": "a reference that may get a stub",
          "plain_load": "a plain load of a shared word", "first_value": "a thread local's first value"}
# Those that try several, with the lists that name them. A name comes with what it is about, as the control among them is a comment.
SEVERAL = {"wrong_limits": ("a constant", ("WRONG_LIMITS", "WRONG_ENCODER", "WRONG_WRITER")), "wrong_programs": ("a program", ("WRONG_PROGRAMS", "WRONG_CODE")),
           "wrong_routines": ("the runtime", ("WRONG_ROUTINES",)), "wrong_steps": ("macOS's machine code", ("WRONG_STEPS",)),
           "wrong_races": ("several threads", ("WRONG_RACES",)), "wrong_macos": ("macOS", ("WRONG_MACOS",)), "order": ("order/", ("WRONG_ORDER",))}
# Part `darwin`: the wrong variants of arm64_darwin, which their own script tries. A job gives it some of their names.
DARWIN = ARM64 + "/darwin/tests/wrong.py"
# How a row of the baseline's script ends that is wrong and still accepted, and the seconds for a variant by the crate of its last step.
NO_ORDER = "says nothing of order"
LAST_STEP = {"arm64_theory": 150, "codegen": 170, "arm64_theorems": 20, "runtime": 180, "adapters": 105}


OPENED = {os.path.abspath(__file__)}  # each .py file that this process has opened, or its .pyc, so also one that a script loads in a way of its own
sys.addaudithook(lambda event, about: OPENED.add(about[0]) if event == "open" and isinstance(about[0], str) and about[0].endswith((".py", ".pyc")) else None)


def scripts():
    """The scripts of the repository that this process has loaded, with their sums. `recheck` runs one in another process, which isn't here."""
    def source(p):
        try: return importlib.util.source_from_cache(p) if p.endswith(".pyc") else p
        except ValueError: return p
    found = {os.path.relpath(os.path.realpath(source(p)), REPO) for p in list(OPENED)}
    return {p: sum_of(f"{REPO}/{p}") for p in sorted(found) if p.startswith("rattle/") and p.endswith(".py") and os.path.isfile(f"{REPO}/{p}")}


def load(out="/none"):
    """prove.py as a module, with OUT as its folder."""
    os.environ.setdefault("RATTLE", "/none"); os.environ.setdefault("ANTT", "/none")
    if ARM64 not in sys.path: sys.path.insert(0, ARM64)
    sys.dont_write_bytecode = True
    old, sys.argv = sys.argv, ["prove.py", out]
    try: import prove
    finally: sys.argv = old
    return prove


def has_script(part):
    """Whether the part's script is here, and can be run a part at a time."""
    path, _, names = SCRIPTS[part]
    if not os.path.exists(f"{ARM64}/{path}"): return False
    with open(f"{ARM64}/{path}") as f: text = f.read()
    return all(f"\ndef {name}(" in text for name in names)


def load_script(part, out="/none"):
    """The part's script as a module. It adds its crates to prove.py's, so a process can have only one of them."""
    prove = load(out)
    spec = importlib.util.spec_from_file_location(part + "_prove", f"{ARM64}/{SCRIPTS[part][0]}")
    its = importlib.util.module_from_spec(spec)
    old, sys.argv = sys.argv, ["prove.py", out]
    try: spec.loader.exec_module(its)
    finally: sys.argv = old
    prove.below.cache_clear()
    names = [name for name, *_ in its.WRONG]
    if len(set(names)) != len(names): raise SystemExit(f"two wrong variants in {SCRIPTS[part][0]} have one name")
    return its


# ---------------------------------------------------------------------------------------------------- x86

@functools.cache
def rule_of(folder, name):
    with open(f"{REPO}/rattle/{folder}/BUILD.bazel") as f: text = f.read()
    for m in re.finditer(r"^\w+\(\n(.*?)^\)", text, re.M | re.S):
        if f'\n    name = "{name}"' in "\n" + m[1]: return m[1]
    raise SystemExit(f"no rule {folder}:{name}")


def folder_of(path): return path.removeprefix("build/").removesuffix("/src/main.rt")


@functools.cache
def theorem_tests():
    """The labels of the crates under compiler/ that a theorem_test proves, and how many more are in folders of tests."""
    labels, in_tests = [], 0
    for at, folders, names in os.walk(REPO + "/rattle/compiler"):
        folders.sort()
        if "BUILD.bazel" not in names: continue
        folder = os.path.relpath(at, REPO + "/rattle")
        with open(at + "/BUILD.bazel") as f: rules = re.findall(r"^theorem_test\(\n(.*?)^\)", f.read(), re.M | re.S)
        if "tests" in folder.split("/"): in_tests += len(rules); continue
        labels += [re.sub("^:", folder + ":", re.search(r'\n    crate = "([^"]+)"', "\n" + r)[1]).removeprefix("//") for r in rules]
    return labels, in_tests


def attribute(rule, name):
    """An attribute of a rule as its text, or nothing."""
    m = re.search(rf"\n    {name} = (\[.*?\]|[^\n]*?),?\n", "\n" + rule, re.S)
    return m and m[1]


def without_theorem(crates):
    """Those that the build files give no theorem: no theorem_test, nothing that is proved on a build, and no proofs, or only some of
    them, as for those in UNPROVED."""
    tested = {label.split(":")[-1] for label in theorem_tests()[0]}
    return [c for c, (path, *_) in crates.items() if c not in tested and attribute(rule_of(folder_of(path), c), "proves_on_build") == "False"
            and (c in UNPROVED or not os.path.isdir(f"{REPO}/rattle/{folder_of(path)}/proofs"))]


def is_library(crates, c): return crates[c][0].startswith("library/")


def others(prove):
    """The crates of x86-all: all that have a theorem, but for those in X86 and the library's."""
    none = without_theorem(prove.CRATES)
    return [c for c in prove.CRATES if c not in X86 and c not in none and not is_library(prove.CRATES, c)]


def shipped():
    """The crates that the compiler is built from, by its build files."""
    return x86_crates(["compiler/cli/rattle"])


def shared():
    """The crates of the part `shared`: those that the Mac compiler ships and that no script of ARM64 checks, but for those with a change of
    ours below them, which UNCHECKED.md names: what is proved of the original's files says nothing about those. Of the library, only
    nothing, as `library` proves it for macOS. It loads prove.py's scripts and changes their lists, so a job asks for it in a process of its own, with `the_shared`."""
    holes = same_unchecked()  # it loads the scripts
    its = load_script("quick")
    checked = {*its.prove.THEOREMS, *its.performs.theorems_needed(), *its.theorems_needed()}
    all = shipped()
    out = {*checked, *holes, *without_theorem(all)}
    return [c for c in all if c not in out and not is_library(all, c)]


@functools.cache
def the_shared():
    said = subprocess.run([sys.executable, "-B", os.path.realpath(__file__), "shared"], capture_output=True, text=True)
    if said.returncode: raise SystemExit(f"the crates of part shared couldn't be listed: {said.stderr[-3000:]}")
    return said.stdout.split()


# ---------------------------------------------------------------------------------------------------- the library for macOS

PROGRAM = "library rattle-prove: the program of tests/rattle-mac/darwin and the library, for aarch64-macos"


def library_crates():
    """Every crate of the library, as targets.py lists them for check.sh and mac-library.sh."""
    said = subprocess.run([sys.executable, "-B", ARM64 + "/targets.py", "--library"], check=True, capture_output=True, text=True).stdout
    return said.strip().split(",")


def library_steps(): return [PROGRAM, *(f"library {c} theorem" for c in library_crates())]


def run_library(result, out, words=None):
    """Proves the library with mac-library.sh, from nothing: it builds its own compiler, and starts with an empty cache. A crate
    counts if rattle-prove left the mark of a finished proof."""
    at, work = out + "/library", out + "/library-work"
    if os.path.exists(at) or os.path.exists(work): raise SystemExit(f"{at} or {work} is there already, and the library is proved from nothing")
    words = words or ["bash", HERE + "/mac-library.sh", os.environ["LIBRARY_SEED"], work, at]
    start = time.time()
    p = subprocess.Popen(words, stdin=subprocess.DEVNULL)  # it takes an hour, so what it says comes out as it goes
    _, status, usage = os.wait4(p.pid, 0)
    p.returncode = code = os.waitstatus_to_exitcode(status)
    result.command("mac-library.sh", code, time.time() - start, usage)
    result.step(PROGRAM, "accepted" if one_step.accepted(code) else "refused")
    for c in library_crates():
        done = glob.glob(f"{glob.escape(at)}/cache/crates/{c}-*/{c}.done")
        result.step(f"library {c} theorem", "accepted" if done else "refused")


def told_library(parts):
    """What the verdict says about the library's theorems for macOS."""
    if "library" not in parts: return ["**The library's theorems for aarch64-macos weren't checked here**: that is part `library`."]
    left = []
    for c in library_crates():
        with open(f"{REPO}/rattle/library/{c}/BUILD.bazel") as f: rules = f.read()
        if it := attribute(rules, "unproved"): left.append(f"{c} ({', '.join(re.findall(chr(34) + '([^' + chr(34) + ']+)', it)[::2])})")
    return [f"Part `library` checks the theorems of {', '.join(library_crates())} with `--target aarch64-macos` and the feature `std/linux-calls`, from nothing, "
            "by a compiler that its job builds from this commit for that target. **std's own macOS layer isn't read by it**: with that feature std makes "
            "Linux's system calls, which the runtime's shim, in C and not proved, carries out."
            + (f" Modules that the build files list as unproved are left out: {'; '.join(left)}." if left else "")]


TESTS_LEFT = "The theorems of the compiler's own tests weren't checked here: that is part `x86-tests`."


def not_here(parts):
    """What the parts that ran leave to say about the x86-64 theorems, from the build files."""
    if not {"x86", "x86-all", "x86-tests"} & set(parts):
        return [("Of the theorems about x86-64, only those of part `shared` were checked here. The others are" if "shared" in parts else "No theorem about x86-64 was checked here: they are")
                + " the parts `x86`, `x86-all` and `x86-tests`, a run of their own."]
    if "x86-all" not in parts: return [] if "x86-tests" in parts or "x86" not in parts else [TESTS_LEFT]
    crates, said = x86_crates([*X86_TOPS, *theorem_tests()[0]]), []
    said += [f"{c} has no theorem, by its BUILD.bazel." for c in without_theorem(crates)]
    library = [c for c in crates if is_library(crates, c) and not (c in X86 and "x86" in parts)]
    more = [n for n in sorted(os.listdir(REPO + "/rattle/library")) if n not in crates and n != "third_party" and os.path.isdir(f"{REPO}/rattle/library/{n}")]
    said.append(f"The library's theorems weren't checked here: {', '.join(library + more)}.")
    for c in library:
        if left := attribute(rule_of(folder_of(crates[c][0]), c), "unproved"): said.append(f"{c} has unproved modules, by its BUILD.bazel: {', '.join(re.findall(chr(34) + '([^' + chr(34) + ']+)', left)[::2])}.")
    if "x86" not in parts: said.append(f"The theorems of part x86 weren't checked here: {', '.join(X86)}.")
    if "x86-tests" not in parts: said.append(TESTS_LEFT)
    return said


def x86_crates(tops=X86_TOPS):
    """The crates below these as prove.py's CRATES has them, from their BUILD.bazel files. A crate whose source the build
    computes is under build/."""
    crates = {"core": ["library/core"]}
    def add(label):
        folder, _, name = label.partition(":")
        name = name or folder.split("/")[-1]
        if name in crates:
            assert folder_of(crates[name][0]) == folder, f"two crates are named {name}"
            return name
        deps = re.search(r"\n    deps = \[(.*?)\]", "\n" + rule_of(folder, name), re.S)
        its = [add(d) for d in re.findall(r'"//([^"]+)"', deps[1])] if deps else []
        at = f"{REPO}/rattle/{folder}/src/"
        path = folder if os.path.exists(at + "lib.rt") else folder + "/src/main.rt" if os.path.exists(at + "main.rt") else "build/" + folder
        crates[name] = [path, "core", *(d for d in its if d != "core")]
        return name
    for top in tops: add(top)
    return crates


def unchecked():
    """The compiler's crates whose theorem nothing checks on ARM64, though they have code and rest on a file of ours. prove.py's own rule
    says which those are, and the three scripts' lists say what is checked. No name is left out by how it begins."""
    its = load_script("quick")  # it loads O3's too
    prove = its.prove
    checked = {*prove.THEOREMS, *its.performs.theorems_needed(), *its.theorems_needed()}
    all, own = x86_crates(), {c: [folder_of(it[0]), *it[1:]] for c, it in prove.CRATES.items()}
    computed = {c for c, it in all.items() if it[0].startswith("build/")}  # their source isn't in the repository, but it is code
    prove.CRATES.update({c: [folder_of(it[0]), *it[1:]] for c, it in all.items()})
    for c, it in own.items(): prove.CRATES[c] = [it[0], *dict.fromkeys([*it[1:], *prove.CRATES[c][1:]])]  # what either says that it uses
    prove.below.cache_clear()
    return [c for c in prove.CRATES if c not in checked and prove.is_ours(c) and (c in computed or prove.has_code(c))]


def said_unchecked():
    """The names in UNCHECKED.md, each with what isn't known. A row is `| `crate`, `crate` | why |`."""
    rows = re.findall(r"^\| (`[^|]*`) \| (.*\S) *\|$", open(UNCHECKED).read(), re.M)
    return [name for names, _ in rows for name in re.findall(r"`([^`]+)`", names)]


def same_unchecked():
    holes, said = unchecked(), said_unchecked()
    wrong = [f"{c} has code and rests on a file of ours, and no script checks its theorem: give it one, or say in UNCHECKED.md what isn't known" for c in holes if c not in said]
    wrong += [f"{c} is in UNCHECKED.md, but it is checked, or rests on nothing of ours: take it out" for c in dict.fromkeys(said) if c not in holes]
    wrong += [f"{c} is in UNCHECKED.md twice" for c in dict.fromkeys(said) if said.count(c) > 1]
    if wrong: raise SystemExit("\n".join(wrong))
    return holes


# The logics for tests, each with the layer that it adds to.
TEST_LOGIC = {f'"//compiler:{name}"': (layer, name) for name, layer in (("front_test_logic", "front"), ("backend_test_logic", "backend"), ("test_logic", "whole"))}


def libraries_of(name):
    """A rattle_logic of compiler/BUILD.bazel: the libraries, with their folders."""
    block = re.search(r'\n    name = "%s",(.*?)\n\)' % name, open(REPO + "/rattle/compiler/BUILD.bazel").read(), re.S)[1]
    return {n: folder for folder, n in re.findall(r'"//([^"]+)": "([^"]+)"', block)}


def kind_of(job): return re.sub(r"-\d+$", "", job)


@functools.cache
def crates_of_tests():
    """The labels of the crates that a theorem_test in a folder of tests proves. With `.tests` at the end, it is the crate with its #[test] functions."""
    import original
    return [original.crate_of(label) for kind, label in original.targets() if kind == "theorem_test" and label.startswith("compiler/") and "tests" in label.split(":")[0].split("/")]


def for_x86(prove, kind="x86"):
    """Turns prove.py into the check of the compiler's own crates, with upstream's assembler and nothing from over/. In the jobs `x86-all`,
    `x86-shared` and `x86-tests` it is about the crates of those parts, and not those in X86."""
    with_tests = {l.split(":")[1].removesuffix(".tests") for l in crates_of_tests() if l.endswith(".tests")} if kind == "x86-tests" else set()
    tops = {"x86-all": theorem_tests()[0], "x86-shared": theorem_tests()[0], "x86-tests": [l.removesuffix(".tests") for l in crates_of_tests()]}.get(kind, [])
    import layers
    prove.CRATES.clear(); prove.CRATES.update(x86_crates([*X86_TOPS, *tops]))
    # A crate below another is built without its tests, so one can't be both.
    if both := sorted(with_tests & {d for it in prove.CRATES.values() for d in it[1:]}): raise SystemExit(f"these are proved with their tests, and other crates use them: {', '.join(both)}")
    prove.THEOREMS = {c: ["its functions meet their contracts"] for c in (others(prove) if kind == "x86-all" else the_shared() if kind == "x86-shared" else [l.split(":")[-1] for l in tops] if tops else X86)}
    prove.below.cache_clear()
    for c in X86:
        if c in UNPROVED or not os.path.isdir(f"{REPO}/rattle/{folder_of(prove.CRATES[c][0])}/proofs"): raise SystemExit(f"{c} is in X86, and has no theorem")
    for c, above in UNPROVED.items():
        if c not in without_theorem(prove.CRATES): raise SystemExit(f"{c} is in UNPROVED, and has a theorem_test now")
        if above != (its := [d for d in X86 if c in prove.below(d)]): raise SystemExit(f"UNPROVED: {c} is below {its}, not {above}")
    # //compiler:logic has some libraries that backend_logic lacks. Only the last layer has them.
    whole, backend = libraries_of("logic"), libraries_of("backend_logic")
    more = [(n, f) for n, f in whole.items() if n not in backend]
    assert more and set(backend) <= set(whole)
    prove.X86_LOGIC = [*prove.X86_LOGIC, *more]
    def split(libraries, base):
        names = [n for n, _ in libraries]
        return dict(zip(layers.LAYERS, (base, names.index("X86"), names.index(more[0][0]), len(names))))
    layers.split = split
    layer_of = layers.layer_of
    layers.layer_of = lambda c, library, build, model: "base" if c == "logic_hashes" else layer_of(c, library, build.replace("/rattle/build/", "/rattle/"), model)

    prove.UNMEASURED = True
    # The record and over/absent are about the ARM64 tree. Here nothing may be left out.
    left_out = prove.parts.left_out
    def none_left_out(proof, crates, wanted, proved):
        folders = {c: [folder_of(it[0]), *it[1:]] for c, it in crates.items()}
        return left_out(proof, folders, wanted, proved)
    prove.parts.left_out, prove.parts.absent_from = none_left_out, lambda folder: set()
    prove.parts.differs = lambda found, out, whole: "\n".join(["modules are left out:"] * any(g for _, g in found.values()) + prove.parts.lines(found))

    class Proof(prove.Proof):
        def words(self, crate):
            """Six crates of the compiler's tests ask for a logic with libraries of tests. Each such logic is checked here once, from nothing."""
            words = super().words(crate)
            if not (more := TEST_LOGIC.get(attribute(rule_of(folder_of(prove.CRATES[crate][0]), crate), "logic"))): return words
            (every, sizes), (layer, name) = prove.libraries(), more
            below = every[:sizes[layer]]  # prove.py has one of the test libraries in all of its layers
            libraries = below + [it for it in ((n, f + "/src") for n, f in libraries_of(name).items()) if it not in below]
            named = layers.words(self.out, layer + "-tests", libraries, {layer + "-tests": len(libraries)})
            if not os.path.exists(layers.folder(self.out, layer + "-tests")):
                with open(f"{self.out}/hashes-{layer}-tests", "w") as f: f.write("".join(self.line_of(*it) for it in libraries))
                self.must(layer + "-tests", "logic", ["--threads", prove.THREADS, *named], os.path.basename(layers.folder(self.out, layer + "-tests")))
            old = ["--checked-logic", layers.folder(self.out, "whole"), *layers.words(self.out, "whole", every, sizes)]
            at = words.index("--checked-logic")
            if words[at:at + len(old)] != old: raise prove.Surprise(f"{crate} has another logic than its test logic stands on")
            return [*words[:at], "--checked-logic", layers.folder(self.out, layer + "-tests"), *named, *words[at + len(old):]]

        def line_of(self, name, folder):
            """A library's line in the list of hashes, as `logic` of prove.py writes it."""
            its = sorted(prove.files(f"{self.src}/{folder}", ".antt"), key=str.encode)
            text = b""
            for file in its:
                with open(f"{self.src}/{folder}/{file}", "rb") as f: text += f.read() + b"\0"
            return f"{name} {hashlib.sha256(struct.pack('<Q', len(text)) + text).hexdigest()} {' '.join(its)}\n"

        def step(self, crate, step, words, end): return super().step(crate, step, ["--tests", *words] if crate in with_tests else words, end)

        def source(self, crate):
            path = prove.CRATES[crate][0]
            return path if path.endswith(".rt") else path + "/src/lib.rt"

        def antt(self, crate, folder, prefix, only=""):
            at = f"{folder_of(prove.CRATES[crate][0])}/{folder}"
            return [w for f in sorted(prove.files(f"{self.src}/{at}", ".antt")) if not only or f == only + ".antt" or f.startswith(only + "/")
                    for w in ("--antt", f"{prefix}{f}={at}/{f}")]

        def theorem(self, crate):
            rule = "\n" + rule_of(folder_of(prove.CRATES[crate][0]), crate)
            axioms = re.search(r"\n    axioms = \[(.*?)\]", rule, re.S)
            asks = re.findall(r'"([^"]+)"', axioms[1]) if axioms else []
            if "\n    unproved = " in rule or asks != AXIOMS.get(crate, []): raise prove.Surprise(f"{crate} asks for something unproved")
            # needs_type_depth and sliced aren't passed on either, but without them a step only refuses more.
            for name in ("processor", "crate_features", "debug_assertions", "crate_edition", "crate_env"):
                if attribute(rule, name): raise prove.Surprise(f"{crate} is proved with {name}, which this step doesn't pass on")
            self.must(crate, "theorem", [*self.words(crate), "--contracts", f"{self.out}/{crate}.contracts",
                                         *self.antt(crate, "proofs", ""), "--untracked", self.source(crate)], crate + ".theorem")
            self.typing(crate)
    return Proof


def lay_out_x86(prove, tree):
    """The repository's folders as they are, and the sources that the build computes. Those of crates come from build.sh."""
    shutil.rmtree(tree, ignore_errors=True)
    os.makedirs(tree + "/rattle/build/scripts/src")
    for n in ("antt", "x86-model"): os.symlink(f"{REPO}/{n}", f"{tree}/{n}")
    for n in ("antt", "bazel", "library", "logic", "compiler"): os.symlink(f"{REPO}/rattle/{n}", f"{tree}/rattle/{n}")
    os.symlink(os.path.realpath(os.environ["GENERATED"]) + "/compiler", tree + "/rattle/build/compiler")
    prove.call_table(tree)
    os.symlink(REPO + "/rattle/logic/semantics/machine/tests/src/Script.antt", tree + "/rattle/build/scripts/src/Script.antt")
    open(tree + "/rattle/build/scripts/src/Lib.antt", "w").write("pub mod Script\n")


# ---------------------------------------------------------------------------------------------------- the plan

def split(names, count, weight):
    """Puts the names in groups of about the same weight, the heaviest first."""
    groups = [[] for _ in range(count)]
    for name in sorted(names, key=lambda n: (-weight(n), names.index(n))):
        min(groups, key=lambda g: (sum(map(weight, g)), len(g))).append(name)
    return [sorted(g, key=names.index) for g in groups]


def changes(prove):
    """Every wrong variant that prove.py tries on finished outputs: words, theorems, macOS's routines, the thread model, and the single ones."""
    return ([("word", name) for name, *_ in prove.WRONG_WORDS] + [("theorem", name) for name, *_ in prove.WRONG_THEOREMS]
            + [("system", name) for name, *_ in getattr(prove, "WRONG_SYSTEM", ())] + [("threads", name) for _, name, *_ in getattr(prove, "WRONG_THREADS", ())]
            + [("single", name) for name in SINGLE if hasattr(prove, name)] + [("several", name) for name in SEVERAL if hasattr(prove, name)])


def control_theorems(prove): return {name for name, _, module in prove.WRONG_THEOREMS if module is None}
def of_order(prove): return {name for name in control_theorems(prove) if name.endswith(NO_ORDER)}


def said_accepted(prove, name): return f"arm64 {'wrong one accepted' if name in of_order(prove) else 'control accepted'}: {name}"


def weight_of(prove, change):
    """Seconds, from a few logs. A variant that brings a proof of its own says which steps it runs, and the last takes most of the time."""
    kind, name = change
    its = next((it for n, it, _ in prove.WRONG_THEOREMS if n == name), None) if kind == "theorem" else None
    if its and isinstance(its, tuple): return LAST_STEP.get(its[0][-1].split()[0], 150)
    return {"word": 150, "several": 500}.get(kind, 100)


def several(prove, name):
    """The steps of a function that tries several."""
    about, lists = SEVERAL[name]
    if name == "wrong_steps": return [f"arm64 wrong one refused: {about}, a wrong step in {goal}" for _, goal, *_ in prove.WRONG_STEPS]
    return [f"arm64 {'control accepted' if it[-1] is None else 'wrong one refused'}: {about}, {it[0]}" for l in lists for it in getattr(prove, l)]


def controls_of(prove):
    """The variants that have to be accepted, by name."""
    return (control_theorems(prove) | {name for name, *_, module in getattr(prove, "WRONG_SYSTEM", ()) if module is None}
            | {row[1] for row in getattr(prove, "WRONG_THREADS", ()) if row[4] is None})


@functools.cache
def size_of(folder):
    """Bytes of code, specs and proofs."""
    at = f"{REPO}/rattle/{folder}"
    return sum(os.path.getsize(f"{f}/{n}") for part in ("src", "specs", "lemmas", "proofs") for f, _, names in os.walk(f"{at}/{part}") for n in names)


def guess(prove, crate):
    """Seconds for the split, until a run has measured them: the crates that we have times for took 8 to 30 for each 100 KB."""
    return SECONDS.get(crate) or 10 + size_of(folder_of(prove.CRATES[crate][0])) / 5000 * (2 if is_big(prove, crate) else 1)


@functools.cache
def darwin_rows():
    """The tables of darwin/tests/wrong.py: its own lines make them, from the first up to its first proof."""
    with open(DARWIN) as f: text = f.read()
    its = {}
    exec(compile(text[text.index("\nS, D, M = "):text.index("\nproof = prove.Proof")], DARWIN, "exec"), its)
    return its


def darwin_names(): return [*darwin_rows()["controls"], *darwin_rows()["wrong"], "alarms"]


def darwin_step(name):
    """A row that brings a reason is held as a control: the judge can't tell what its refusal shows."""
    its = darwin_rows()
    if name == "alarms": return "darwin alarms silent"
    if name in its["controls"]: return f"darwin control accepted: {name}"
    return f"darwin row held as a control: {name}" if len(its["wrong"][name]) > 4 else f"darwin wrong one refused: {name}"


def darwin_weight(name):
    """Seconds on an M1: 22 for a row, and 26 where the writer of the file changes."""
    if name == "alarms": return 30
    its = darwin_rows()
    return 26 if (its["controls"].get(name) or its["wrong"][name])[0].startswith("image/") else 22


def group(prove, job):
    kind, number = re.fullmatch(r"(.*)-(\d+)", job).groups()
    if kind == "darwin-wrong": return split(darwin_names(), GROUPS[kind], darwin_weight)[int(number) - 1]
    if kind in ("x86-all", "x86-tests", "x86-shared"): return split(list(prove.THEOREMS), GROUPS[kind], lambda c: guess(prove, c))[int(number) - 1]
    if kind == "arm64-wrong": return split(changes(prove), GROUPS[kind], lambda c: weight_of(prove, c))[int(number) - 1]
    return split(list(prove.THEOREMS), GROUPS[kind], lambda c: SECONDS.get(c, 60))[int(number) - 1]


def asked(text):
    parts = text.split()
    if parts[:1] == ["all"] and not set(parts[1:]) - set(MORE): parts[:1] = PARTS
    if not parts or set(parts) - {*PARTS, *MORE}: raise SystemExit(f"parts: some of {' '.join(PARTS + MORE)}, or `all`, which may have {' or '.join(MORE)} after it")
    for part in SCRIPTS:
        if part in parts and not has_script(part): raise SystemExit(f"this commit has no {SCRIPTS[part][0]} that can be run in parts, so there is no part {part}")
    if "recheck" in parts and "arm64" not in parts: raise SystemExit("recheck needs arm64, whose terms it reads")
    return parts


def jobs(parts):
    own = {"arm64": ["arm64-ground", *(f"{k}-{i + 1}" for k in ("arm64-theorems", "arm64-wrong") for i in range(GROUPS[k])), "arm64-model"],
           "x86": ["x86-ground", *(f"x86-theorems-{i + 1}" for i in range(GROUPS["x86-theorems"])), *own_checks.JOBS],
           "x86-all": ["x86-ground", *(f"x86-all-{i + 1}" for i in range(GROUPS["x86-all"]))],
           "shared": ["x86-ground", *(f"x86-shared-{i + 1}" for i in range(GROUPS["x86-shared"]))],
           "x86-tests": ["x86-ground", *(f"x86-tests-{i + 1}" for i in range(GROUPS["x86-tests"]))],
           "o3": ["o3-ground", "o3-theorems", *(f"o3-wrong-{i + 1}" for i in range(GROUPS["o3-wrong"])), "o3-recheck"],
           "quick": ["quick-ground", *(f"{k}-{i + 1}" for k in ("quick-theorems", "quick-wrong") for i in range(GROUPS[k])), "quick-recheck"],
           "darwin": ["arm64-ground", *(f"darwin-wrong-{i + 1}" for i in range(GROUPS["darwin-wrong"]))],
           "recheck": ["recheck"], "hardware": ["hardware"], "library": ["library"]}
    return list(dict.fromkeys(j for p in parts for j in own[p]))


def steps_of(job):
    """What the job has to have accepted, or seen refused."""
    if job in own_checks.JOBS: return own_checks.steps(job)
    if job == "library": return library_steps()
    if job.split("-")[0] in SCRIPTS: return script_steps(job)
    if job.startswith("darwin-wrong-"): return [darwin_step(n) for n in group(None, job)]
    prove = load()
    if job.startswith("x86"): for_x86(prove, kind_of(job))
    side = job.split("-")[0]
    ground = list(dict.fromkeys(d for c in prove.THEOREMS for d in [*prove.below(c), c]))
    if job.endswith("-ground"):
        import layers
        return [f"{side} modules left out are the recorded ones"] + [f"{side} {l} logic" for l in layers.LAYERS] + [f"{side} {c} {s}" for c in ground for s in ("interface", "codegen-interface", "contracts")] + (own_checks.mac_steps() if job == "arm64-ground" else [])
    if re.search(r"-(theorems|all|tests|shared)-", job): return [f"{side} {c} {s}" for c in group(prove, job) for s in ("theorem", "typing")]
    if "-wrong-" in job:
        controls = controls_of(prove)
        its = group(prove, job)
        found = [said_accepted(prove, n) if n in controls else f"arm64 wrong one refused: {SINGLE.get(n, n)}" for k, n in its if k != "several"]
        for kind, name in its: found += several(prove, name) if kind == "several" else []
        if ("single", "first_value") in its: found.append(f"arm64 control accepted: {SINGLE['first_value']}")
        return ["arm64 control accepted: only a comment"] * any(k == "word" for k, _ in its) + found
    if job == "arm64-model": return [f"arm64 wrong model refused by the proofs: {n}" for n, *_ in prove.WRONG_MODEL]
    if job == "hardware": return ["hardware model agrees"] + [f"hardware wrong model refused: {n}" for n, *_ in prove.WRONG_MODEL + prove.WRONG_RICHER] + [own_checks.NUMBERS, own_checks.MEMORY]
    if job == "recheck": return ["recheck statements", "recheck wrong ones refused"]
    raise SystemExit(f"no job {job}")


def script_steps(job):
    part = job.split("-")[0]
    its = load_script(part)
    import layers  # beside prove.py, which `load` has put in the path
    if job.endswith("-ground"):
        return [f"{part} modules left out are the recorded ones"] + [f"{part} {l} logic" for l in layers.LAYERS] + [f"{part} {c} {s}" for c in its.crates_needed() for s in ("interface", "codegen-interface", "contracts")]
    if job.endswith("-recheck"): return [f"{part} recheck statements"]
    if "-theorems" in job: return [f"{part} {c} {s}" for c in script_theorems(its, job) for s in ("theorem", "typing")]
    return [variant_name(part, variant, getattr(its, "UNORDERED", ())) for variant in script_wrong(its, job)]


def variant_name(part, variant, unordered=()):
    """A row has a name, a file, the text, what takes its place, who refuses it, and maybe the lemma where."""
    return f"{part} {'wrong one refused' if variant[4] else 'wrong one accepted' if variant in unordered else 'control accepted'}: {variant[0]}"


def script_theorems(its, job):
    """O3's are one job. Of Quick's, `flat` takes most of the time, so it has a job to itself."""
    crates = its.theorems_needed()
    if job == "o3-theorems": return crates
    rest = split([c for c in crates if c != "flat"], GROUPS["quick-theorems"] - 1, lambda c: guess(its.prove, c))
    return [["flat"], *rest][int(job.split("-")[-1]) - 1]


def script_wrong(its, job):
    """The weights are guesses. One that `theorem` has to refuse, and the control, go through every crate's contracts first, and in Quick
    through `flat`'s theorem."""
    kind, number = job.rsplit("-", 1)
    of = {variant[0]: variant for variant in its.WRONG}
    def weight(name):
        if kind == "o3-wrong": return 5 if (of[name][-1] or "").endswith("theorem") else 2
        want = its.refused_by(of[name])
        return 16 if want is None or want[1] == "theorem" else 3
    weights = {name: weight(name) for name in of}  # once each, as refused_by reads the sources
    return [of[n] for n in split(list(of), GROUPS[kind], weights.get)[int(number) - 1]]


def fresh(*words):
    """For the plan and the verdict: each job's list in a process of its own, as x86 changes prove.py's."""
    return subprocess.run([sys.executable, "-B", os.path.realpath(__file__), *words], check=True, capture_output=True, text=True).stdout


def expected(parts):
    """Each job with its steps. Only the control with a changed comment is in more than one."""
    return {job: fresh("steps", job).splitlines() for job in jobs(parts)}


# ---------------------------------------------------------------------------------------------------- running a job

class Result:
    """A job's result, written after each step, so that a job that is ended leaves what it had."""
    def __init__(self, job, at):
        self.at, self.lock = f"{os.path.abspath(at)}/{job}.json", threading.RLock()  # a ground job runs several steps at once
        self.has = {"job": job, "commit": os.environ["COMMIT"], "run": os.environ["RUN"], "finished": False, "steps": {}, "commands": [], "used": {}, "made": {}, "kept": {}, "reused": {}, "anew": {}}
        for tool in ("RATTLE", "ANTT", "ANTT_CORE"):
            if os.path.isfile(os.environ.get(tool, "")): self.has["used"][tool.lower()] = sum_of(os.environ[tool])
        self.write()

    def write(self):
        with self.lock:
            with open(self.at + ".new", "w") as f: json.dump(self.has, f, indent=1)
            os.replace(self.at + ".new", self.at)

    def step(self, name, result="accepted"):
        with self.lock: self.has["steps"][name] = result; self.write()

    def step_from(self, name, seconds):
        """One that wasn't run."""
        with self.lock: self.has["commands"].append([name + " (reused)", 0, round(seconds, 1), 0, 0]); self.write()

    def command(self, name, code, seconds, usage):
        peak = usage.ru_maxrss // (1024 if sys.platform == "linux" else 1 << 20)
        with self.lock: self.has["commands"].append([name, code, round(seconds, 1), round(usage.ru_utime + usage.ru_stime, 1), peak]); self.write()


def inputs_of(lines):
    """What a step's key is made from, by name, with the start of each sum. They only tell what has changed: the key itself decides."""
    found = {}
    for line in lines:
        name, _, sum = line.rpartition(" ")
        if re.fullmatch("[0-9a-f]{64}", sum): name, sum = name.strip(), sum[:16]
        else: name, sum = line.strip(), ""
        name = re.sub(r"(\S+) \1$", r"\1", name)  # a file is often named as what it is given for
        while name in found: name += " again"
        found[name] = sum
    return found


def changed_in(old, new):
    """Which inputs differ. An entry from before they were noted can't tell."""
    if old is None: return "an input has changed, and the earlier run didn't record which inputs it had"
    said = [f"{n} has changed" for n in new if n in old and old[n] != new[n]] + [f"{n} is new" for n in new if n not in old] + [f"{n} is gone" for n in old if n not in new]
    return "; ".join(said) or "the order of its inputs has changed"


def counts(it):
    """Whether a step counts as proved from nothing: a run from nothing ran it, which takes no step from another. The run that pin.json
    names didn't note that itself, nor how it ran its steps."""
    its = pin.pin()
    return it.get("from_nothing") is True or (it["run"] == its["run"] and "from_nothing" not in it and its.get("seed_step") == STEP)


class Kept:
    """The key of each step that is accepted, and the sums of what it wrote, as rattle-store has them. With an earlier run's folder, a step
    with the same key is taken from there. A step that can't be given a key just runs.

    Besides the key an entry has where it comes from: the run and commit that ran the step, whether that run was from nothing, how the
    step was run (one_step.py's sum), and the sum of each file of this check that it read."""
    def __init__(self, result, earlier=None):
        spec = importlib.util.spec_from_file_location("rattle_store", REPO + "/rattle/tools/rattle-store/rattle-store.py")
        self.store = importlib.util.module_from_spec(spec); spec.loader.exec_module(self.store)
        self.folder = tempfile.TemporaryDirectory()
        self.hashes, self.lock, self.result, self.earlier, self.old = self.store.Hashes(self.folder.name), threading.Lock(), result, earlier, {}
        self.all, self.damaged = {}, {}
        if earlier:
            with open(earlier + "/result.json") as f: said = json.load(f)
            if said["used"]["rattle"] != result.has["used"]["rattle"]: raise SystemExit("the earlier run had another compiler")
            self.old = {name: {"run": said["run"], **it} for name, it in said["kept"].items()}
            self.all = self.old
            if TOGETHER: self.old = {name: it for name, it in self.old.items() if counts(it)}

    def key(self, words, cwd, started=None):
        """The key, what its messages depend on besides, and the outputs. None for a step that has no key."""
        with self.lock:
            os.chdir(cwd)  # a step names its sources from there, and all of a job's steps have the same
            try: key, lines, outputs = self.store.key_of(words[0], words[1:], self.hashes, started)
            except (self.store.Unknown, OSError, self.store.sqlite3.Error) as e: print(f"  no key: {e}", flush=True); return None
        return key, lines[-1], outputs, next(l for l in lines if l.startswith("started from ")), inputs_of(lines[:-1])

    def written(self, outputs):
        """Every file and folder of the step by its name. The prover's own cache too, as recheck.py reads the terms in it."""
        found = {os.path.basename(p): p for p in self.store.results(outputs).values()}
        for to in outputs.values():
            if os.path.exists(to + ".cache"): found[os.path.basename(to) + ".cache"] = to + ".cache"
        return found

    def take(self, name, found):
        """The run that the result is from, or nothing. After a fault nothing of it is left, as a step could trust what it finds."""
        try: return self.placed(name, found)
        except Exception as e:
            print(f"::warning::{name}: the earlier result couldn't be put in place, so the step runs: {e}", flush=True)
            for to in found[2].values():
                for n in self.old[name]["files"]: self.store.remove(f"{os.path.dirname(os.path.abspath(to))}/{n}")
            return None

    def placed(self, name, found):
        old = self.old.get(name)
        if not old or not found or old["key"] != found[0] or ((old["said"] or TOGETHER) and old["exact"] != found[1]): return None
        if old.get("step", STEP) != STEP: return None
        at = {os.path.dirname(os.path.abspath(to)) for to in found[2].values()}
        if len(at) != 1: return None
        with self.lock:
            for n, sum in old["files"].items():
                path = f"{self.earlier}/proved/{n}"
                if not os.path.exists(path) or self.hashes.any(path) != sum: self.damaged[name] = n; print(f"  {name}: {n} isn't what the earlier run made, so the step runs", flush=True); return None
            to, = at
            for n in old["files"]:
                self.store.remove(f"{to}/{n}"); self.store.clone(f"{self.earlier}/proved/{n}", f"{to}/{n}")
        self.note(name, old)
        return old["run"]

    def why(self, name, found):
        """Why a step runs, though there may be a result of an earlier run."""
        if not self.earlier: return "there is no earlier run to take from"
        if not found: return "it has no key"
        if not (old := self.all.get(name)): return "the earlier run has no result of it"
        if old["key"] != found[0]: return changed_in(old.get("inputs"), found[4])
        if name not in self.old: return "the earlier result doesn't count as proved from nothing"
        if old.get("step", STEP) != STEP: return "one_step.py, which runs a step, has changed"
        if name in self.damaged: return f"the earlier {self.damaged[name]} is missing or damaged"
        if old["exact"] != found[1]: return "a comment has changed in a proof"
        return "the earlier result couldn't be put in place"

    def keep(self, name, words, cwd, before, said):
        """Notes an accepted step for later runs. A fault here only means that they run it again."""
        try: self.noted(name, words, cwd, before, said)
        except Exception as e: print(f"::warning::{name} isn't kept for later runs: {e}", flush=True)

    def noted(self, name, words, cwd, before, said):
        if not before or self.key(words, cwd, before[3]) != before: return  # a file changed while it ran
        with self.lock: sums = {n: self.hashes.any(p) for n, p in self.written(before[2]).items()}
        # What it read of this check: files beside its own output. The others are the commit's, or are in the key alone.
        own = {os.path.dirname(os.path.abspath(to)) for to in before[2].values()}
        with self.lock: reads = {os.path.basename(p): self.hashes.any(p) for _, _, p in self.store.read(words[1:])[0] if p and os.path.dirname(os.path.abspath(p)) in own}
        self.note(name, {"run": self.result.has["run"], "commit": self.result.has["commit"], "from_nothing": FROM_NOTHING, "step": STEP,
                         "key": before[0], "exact": before[1], "said": bool(said), "files": sums, "reads": reads, "inputs": before[4]})

    def note(self, name, it):
        with self.result.lock: self.result.has["kept"][name] = it


def measured(result, note=lambda crate, step, code: None, kept=None):
    """prove.py's `run`, which also notes the time and the peak memory. `kept` is for steps that a later run may take."""
    def run(words, cwd):
        start = time.time()
        name = f"{words[words.index('--crate-name') + 1]} {words[1]}"
        before = kept and kept.key(words, cwd)
        if kept and (origin := kept.take(name, before)):
            with result.lock: result.has["reused"][name] = origin
            print(f"  {name}: from run {origin}", flush=True)
            result.step_from(name, time.time() - start); note(*name.split(), 0)
            return 0, ""
        if kept:
            with result.lock: result.has["anew"][name] = kept.why(name, before)
        code, text, usage = one_step.run(words, cwd)
        step, crate = words[1], words[words.index("--crate-name") + 1]
        if kept and one_step.accepted(code): kept.keep(name, words, cwd, before, text)
        result.command(name, code, time.time() - start, usage)
        note(crate, step, code)
        if code < 0: text += f"\nended by signal {-code}, which may mean too little memory"
        return code, text
    return run


def may_keep(job):
    """Jobs whose steps a later run may take. The wrong variants always run, but for those of part `darwin`, and `recheck` always reads
    all terms."""
    return re.search(r"-(ground|theorems|all|shared)(-|$)|^x86-tests-|^darwin-wrong-", job) is not None


class Lines(io.TextIOBase):
    """Prints on, and gives each whole line to a function."""
    def __init__(self, to, see): self.to, self.see, self.rest = to, see, ""
    def write(self, text):
        self.to.write(text); self.to.flush()
        *lines, self.rest = (self.rest + text).split("\n")
        for line in lines: self.see(line)
        return len(text)
    def flush(self): self.to.flush()


def is_big(prove, crate):
    """Whether upstream gives the crate's proof more memory than most. A theorem takes more with each thread, so these get one,
    except for ARM64: there the largest took 2.2 GB with one, of 16."""
    if not getattr(prove, "UNMEASURED", False): return False
    with open(f"{REPO}/rattle/{folder_of(prove.CRATES[crate][0])}/BUILD.bazel") as f: return bool(re.search(r"\n    (large = True|proof_megabytes = )", f.read()))


def given(Proof, prove):
    """A Proof whose interfaces and contracts come from the ground job of this run."""
    class Given(Proof):
        def have(self, crate, *ends):
            gone = [e for e in ends if not os.path.exists(f"{self.out}/{crate}.{e}")]
            if gone: raise prove.Surprise(f"the ground job left no {crate}.{gone[0]}")
        def interface(self, crate): self.have(crate, "interface", "codegen-interface")
        def contracts(self, crate): self.have(crate, "contracts"); return 0, ""
        def theorem(self, crate):
            threads = prove.THREADS
            if is_big(prove, crate): prove.THREADS = "1"
            try: super().theorem(crate)
            finally: prove.THREADS = threads
    return Given


def x86_all(prove, Proof, tree, crates, result):
    """The theorems of these crates. Unlike in the other jobs, one that is refused doesn't keep the rest from being tried.
    The contracts of crates that X86_TOPS don't reach aren't in the ground, so they are made here."""
    own, proof = Proof(tree, prove.OUT + "/proved"), given(Proof, prove)(tree, prove.OUT + "/proved")
    needed = [d for d in prove.CRATES if any(d == c or d in prove.below(c) for c in crates)]
    found = prove.parts.left_out(own, prove.CRATES, needed, prove.THEOREMS)
    if gone := prove.parts.told(found): raise prove.Surprise(gone)
    def note(crate, step, code):
        if step in ("theorem", "typing"): result.step(f"x86 {crate} {step}", "refused" if code else "accepted")
    prove.run = measured(result, note, result.keeps)
    memory = lambda c: int(attribute(rule_of(folder_of(prove.CRATES[c][0]), c), "proof_megabytes") or 0)
    refused = []
    for crate in sorted(crates, key=memory):  # the largest last, since one that takes all memory can end the job
        try:
            for d in [*prove.below(crate), crate]:
                if os.path.exists(f"{own.out}/{d}.contracts"): continue
                own.interface(d)
                code, said = own.contracts(d)
                if code: raise prove.Surprise(f"{d} contracts was refused:\n{said[:6000]}")
            proof.theorem(crate)
        except prove.Surprise as e:
            refused.append(crate)
            for s in ("theorem", "typing"):
                if f"x86 {crate} {s}" not in result.has["steps"]: result.step(f"x86 {crate} {s}", "not tried")
            print(f"REFUSED: {crate}: {e}", flush=True)
    if refused: raise prove.Surprise(f"refused, with the reasons in the log: {', '.join(refused)}")


def outcome(prove, crate, step, found):
    """`accepted`, or how many of the crate's modules that is about, as prove.py says it."""
    return prove.parts.verdict(crate, found) if step in ("contracts", "theorem", "typing") else "accepted"


def logic(prove, proof, side, result):
    """The logic, one layer after another with all threads. With JOBS over 1 the steps after it get half as many each."""
    own = proof.must
    def must(layer, step, *more):
        own(layer, step, *more)
        if step == "logic": result.step(f"{side} {layer} logic")
    proof.must = must
    proof.logic()
    if prove.JOBS > 1: prove.THREADS = str(max(1, int(prove.THREADS) // 2))


def ground(prove, Proof, tree, result):
    """Everything below the theorems: the logic, and each crate's interfaces and contracts, in prove.py's order."""
    if os.path.exists(prove.OUT + "/proved"): raise prove.Surprise("there are results here already")
    proof = Proof(tree, prove.OUT + "/proved")
    side = result.has["job"].split("-")[0]
    found = prove.parts.left_out(proof, prove.CRATES, list(prove.CRATES), prove.THEOREMS)
    if said := prove.parts.differs(found, prove.OUT, True): raise prove.Surprise(said)
    result.has["left_out"] = found
    result.step(f"{side} modules left out are the recorded ones")
    prove.parts.left_out = lambda *_: found  # `prove` asks again, below, when it has no THEOREMS
    def note(crate, step, code):
        if not code and step != "logic": result.step(f"{side} {crate} {step}", outcome(prove, crate, step, found))
    prove.run = measured(result, note, result.keeps)
    logic(prove, proof, side, result)
    crates, prove.THEOREMS = list(prove.THEOREMS), {}  # with none, `prove` stops at the contracts
    prove.prove(proof, crates)


def run_script(job, out, result):
    """performs/prove.py's or quick/prove.py's own steps: what is below the theorems, some theorems, or some of the wrong variants."""
    import layers
    part = job.split("-")[0]
    its = load_script(part, out)
    prove, tree = its.prove, its.OUT + "/tree"
    (its.lay_out_all if part == "quick" else prove.lay_out)(tree)
    if job.endswith("-ground") and os.path.exists(its.OUT + "/proved"): raise prove.Surprise("there are results here already")
    proof = prove.Proof(tree, its.OUT + "/proved")
    found = its.left_out(proof)
    def note(crate, step, code):
        if step != "logic": result.step(f"{part} {crate} {step}", "refused" if code else outcome(prove, crate, step, found))
    prove.run = measured(result, note, result.keeps)
    def must(crate, step):
        if said := its.check(proof, crate, step): raise prove.Surprise(f"{crate} {step} was refused:\n{said[:6000]}")
    if job.endswith("-ground"):
        result.has["left_out"] = found
        result.step(f"{part} modules left out are the recorded ones")
        logic(prove, proof, part, result)
        layers.together([(c, prove.below(c), lambda c=c: must(c, "contracts")) for c in its.crates_needed()], prove.JOBS)
    elif "-theorems" in job:
        for crate in script_theorems(its, job): must(crate, "theorem")
    else:
        prove.run, failed = measured(result), []
        for variant in script_wrong(its, job):
            name = variant_name(part, variant, getattr(its, "UNORDERED", ()))
            try: its.one_wrong(tree, proof, variant)
            except prove.Surprise as e: failed.append(variant[0]); result.step(name, "shows nothing"); print(f"FAILED: {e}", flush=True)
            else: result.step(name)
        if failed: raise prove.Surprise(f"wrong variants that show nothing, with the reasons in the log: {'; '.join(failed)}")


def snapshot(tree):
    """Each link of the tree with what it points to, and each file with what is in it."""
    found = {}
    for at, folders, files in os.walk(tree):
        for n in folders + files:
            path = os.path.join(at, n)
            if os.path.islink(path): found[path] = ("link", os.readlink(path))
            elif n in files:
                with open(path, "rb") as f: found[path] = ("file", f.read())
            else: found[path] = ("folder", None)
    return found


def put_back(tree, before):
    """prove.py's functions change the tree, and most don't put it back if they stop. The next row must see none of that."""
    now = snapshot(tree)
    for path in sorted(set(now) | set(before), key=len):  # a folder before what is in it
        kind, it = before.get(path, (None, None))
        if now.get(path) == (kind, it) and os.path.lexists(path): continue
        if os.path.isdir(path) and not os.path.islink(path): shutil.rmtree(path)
        elif os.path.lexists(path): os.remove(path)
        if kind == "link": os.symlink(it, path)
        elif kind == "folder": os.makedirs(path, exist_ok=True)
        elif kind == "file":
            with open(path, "wb") as f: f.write(it)


# Rows that prove.py builds together, so that nothing says which of them a failure is about.
TOGETHER_BUILT = ("WRONG_CODE", "WRONG_ORDER")


def row_name(listed, row):
    """A row of one of prove.py's lists, by the name that its function prints."""
    return f"a wrong step in {row[1]}" if listed == "WRONG_STEPS" else row[1] if listed == "WRONG_THREADS" else row[0]


def one_by_one(prove, what, call, lists, done, bad, back):
    """Runs one of prove.py's functions for wrong variants. It stops at its first bad row, so then it runs again for the rows after that
    one, until none are left. Each bad row is added to `bad`. `lists` are those of prove.py's that the function reads, in the order in
    which it tries their rows, and `done` has the names that it has printed. `back` puts the tree back."""
    while True:
        try: return call()
        except prove.Surprise as e:
            said = str(e)
            print(f"FAILED: {said}", flush=True)
            back()
        left = [(listed, row_name(listed, row)) for listed in lists for row in getattr(prove, listed) if row_name(listed, row) not in done]
        named = [it for it in left if said.startswith(it[1].removeprefix("a wrong step in ") + ":")]
        # The rows are tried in turn, so the first that has printed nothing is the bad one, unless the message names another.
        first = (named or left or [(None, what)])[0]
        unknown = first[0] in TOGETHER_BUILT or said.startswith("the control") or first[0] == "WRONG_STEPS" and not named
        if not left or unknown:  # nothing says which row it is, or one more run would end the same way
            bad.append(f"{what}: all of {', '.join(name for _, name in left)}" if left else what)
            return None
        bad.append(first[1])
        for listed in lists:
            setattr(prove, listed, [row for row in getattr(prove, listed) if row_name(listed, row) not in done and (listed, row_name(listed, row)) != first])
        if not any(getattr(prove, listed) for listed in lists): return None


def wrong(prove, tree, job, result):
    unseen, done, bad = of_order(prove), set(), []
    def see(line):
        if m := re.fullmatch(r"accepted: control, (.*)", line): done.add(m[1]); result.step(said_accepted(prove, m[1]) if m[1] in unseen else f"arm64 control accepted: {about}{m[1]}")
        elif m := re.fullmatch(r"refused in [^:]*: (.*)", line): done.add(m[1]); result.step(f"arm64 wrong one refused: {about}{m[1]}")
    about = ""
    prove.run = measured(result)
    proof = prove.Proof(tree, prove.OUT + "/proved")
    its = group(prove, job)
    of = lambda kind: {n for k, n in its if k == kind}
    prove.WRONG_WORDS = [w for w in prove.WRONG_WORDS if w[0] in of("word")]
    prove.WRONG_THEOREMS = [w for w in prove.WRONG_THEOREMS if w[0] in of("theorem")]
    system = [w for w in getattr(prove, "WRONG_SYSTEM", ()) if w[0] in of("system")]
    threads = [w for w in getattr(prove, "WRONG_THREADS", ()) if w[1] in of("threads")]
    before = snapshot(tree)
    def tried(what, call, *lists): one_by_one(prove, what, call, lists, done, bad, lambda: put_back(tree, before))
    with contextlib.redirect_stdout(Lines(sys.stdout, see)):
        if prove.WRONG_WORDS: tried("wrong_words", lambda: prove.wrong_words(tree, proof), "WRONG_WORDS")
        if prove.WRONG_THEOREMS: tried("wrong_theorems", lambda: prove.wrong_theorems(tree, proof), "WRONG_THEOREMS")
        if system: prove.WRONG_SYSTEM = system; tried("wrong_system", lambda: prove.wrong_system(tree, proof), "WRONG_SYSTEM")
        if threads: prove.WRONG_THREADS = threads; tried("wrong_threads", lambda: prove.wrong_threads(), "WRONG_THREADS")
        for name in SINGLE:
            if name in of("single"): tried(SINGLE[name], lambda: getattr(prove, name)(tree, proof))
        for name in of("several"):
            about = SEVERAL[name][0] + ", "
            tried(name, lambda: getattr(prove, name)(tree, proof), *(l for l in SEVERAL[name][1] if hasattr(prove, l)))
    if bad: raise prove.Surprise(f"wrong variants that failed or show nothing, with the reasons in the log: {'; '.join(bad)}")


def darwin_base(prove, proof, kept):
    """What every row of darwin/tests/wrong.py rests on: the compiler, the key of arm64_darwin's contracts, which has all that is below
    the crate, the files of the two crates whose texts rows change, and the lines that try a row and judge it."""
    seen = []
    run, prove.run = prove.run, lambda words, cwd: (seen.append((words, cwd)), (0, ""))[1]
    try: proof.contracts("arm64_darwin")
    finally: prove.run = run
    found = kept.key(*seen[-1])
    if not found: return None
    files = {}
    for crate in (os.path.dirname(os.path.dirname(DARWIN)), ARM64 + "/../macho"):
        for at, _, names in os.walk(os.path.realpath(crate)):
            for n in names:
                p = os.path.join(at, n)
                if p != os.path.realpath(DARWIN) and "__pycache__" not in p: files[os.path.relpath(p, REPO)] = sum_of(p)
    with open(DARWIN) as f: text = f.read()
    checker = hashlib.sha256(text[text.index("\nproof = prove.Proof"):].encode()).hexdigest()
    return [found[0], sorted(files.items()), checker, sum_of(ARM64 + "/refused.py"), STEP]


def darwin_key(base, name):
    its = darwin_rows()
    row = [its["alarms"], its["rings"]] if name == "alarms" else [its["controls"].get(name) or its["wrong"][name], name in its["premises"], name in its["controls"]]
    return hashlib.sha256(json.dumps([base, name, row], default=sorted).encode()).hexdigest()


def darwin_wrong(prove, tree, job, result):
    """Runs darwin/tests/wrong.py, as it is, for the job's rows. A row that an earlier run saw with the same key is taken from it."""
    proof, kept = prove.Proof(tree, prove.OUT + "/proved"), result.keeps
    prove.run = measured(result)
    proof.logic()
    base = kept and darwin_base(prove, proof, kept)
    keys, todo = {}, []
    for name in group(prove, job):
        entry = f"darwin row {name}"
        keys[name] = base and darwin_key(base, name)
        old = kept and kept.old.get(entry)
        if old and keys[name] and old["key"] == keys[name] and old.get("step") == STEP:
            with result.lock: result.has["reused"][entry] = old["run"]
            kept.note(entry, old)
            print(f"  {name}: from run {old['run']}", flush=True)
            result.step(darwin_step(name))
            continue
        todo.append(name)
        if kept:
            with result.lock:
                result.has["anew"][entry] = ("there is no earlier run to take from" if not kept.earlier else "the earlier run has no result of it"
                                             if entry not in kept.all else "the row, a file that it rests on or the checker has changed")
    if not todo: return
    good, alarm = {}, []
    def see(line):
        for name in todo:
            if line.startswith((f"ok  {name}: ", f"BAD {name}: ")): good[name] = line.startswith("ok ")
        if re.fullmatch(r"\d+ errors", line) or line.startswith(("ALARM: ", "BROKEN: ")): alarm.append(line)
        if "alarms" in todo and line.startswith(("passed: ", "FAILED: ")): good["alarms"] = not alarm
    old, sys.argv = sys.argv, [DARWIN, prove.OUT, *todo]
    try:
        with contextlib.redirect_stdout(Lines(sys.stdout, see)):
            with open(DARWIN) as f: code = compile(f.read(), DARWIN, "exec")
            exec(code, {"__file__": DARWIN, "__name__": "__main__"})
    except SystemExit as e:
        if isinstance(e.code, str): raise prove.Surprise(f"wrong.py: {e.code}")
    finally: sys.argv = old
    for name in todo:
        result.step(darwin_step(name), "accepted" if good.get(name) else "shows nothing" if name in good else "not tried")
        if kept and keys[name] and good.get(name):
            kept.note(f"darwin row {name}", {"run": result.has["run"], "commit": result.has["commit"], "from_nothing": FROM_NOTHING, "step": STEP,
                                             "key": keys[name], "exact": "", "said": False, "files": {}, "reads": {}})
    if bad := [n for n in todo if not good.get(n)]: raise prove.Surprise(f"wrong variants that failed or show nothing, with the reasons in the log: {'; '.join(bad)}")


def model(prove, result):
    """The second half of prove.py's wrong_model, which --slow asks for. The first half needs an ARM64 Mac."""
    prove.run = measured(result)
    tree = prove.OUT + "/wrong-tree"
    prove.lay_out(tree)
    if hasattr(prove, "lay_wrong_model"): prove.lay_wrong_model(tree)
    else: prove.changed(tree, prove.EXECUTE, [(old, new) for _, old, new, _ in prove.WRONG_MODEL])
    proof = prove.Proof(tree, prove.OUT + "/wrong")
    proof.logic()
    for crate in [*prove.below("arm64_theory"), "arm64_theory"]:
        proof.interface(crate)
        code, said = proof.contracts(crate)
        if code and crate != "arm64_theory": raise prove.Surprise(f"{crate} was refused:\n{said[:3000]}")
    # An older script has no lemmas by name, and then the module has to do.
    if hasattr(prove, "not_in_claim"): missing = {name for name, *_ in prove.WRONG_MODEL for it in prove.not_in_claim(tree, said) if it.startswith(name + ": ")}
    else: missing = {name for name, *_, module in prove.WRONG_MODEL if module not in prove.refused_in(said)}
    bad = []
    for name, *_, module in prove.WRONG_MODEL:
        if code and name not in missing: result.step(f"arm64 wrong model refused by the proofs: {name}"); print(f"refused in {module}: {name}")
        else: bad.append(f"{name}, in {module}")
    if bad: raise prove.Surprise(f"the wrong model wasn't refused: {'; '.join(bad)}")


def hardware(prove, result):
    if (sys.platform, os.uname().machine) != ("darwin", "arm64"): raise prove.Surprise("only an ARM64 Mac can run these instructions")
    done, bad = set(), []
    def see(line):
        if m := re.fullmatch(r"refused by this Mac in \d+ of \d+ cases: (.*)", line): done.add(m[1]); result.step(f"hardware wrong model refused: {m[1]}")
        elif line.startswith("the model agrees with this Mac"): result.step("hardware model agrees")
        elif line.startswith("refused"): raise prove.Surprise(f"a line that no step comes from: {line}")
    with contextlib.redirect_stdout(Lines(sys.stdout, see)):
        prove.hardware()
        one_by_one(prove, "wrong_model", lambda: prove.wrong_model(False), ("WRONG_MODEL", "WRONG_RICHER"), done, bad, lambda: None)  # each lays a tree of its own
    if bad: raise prove.Surprise(f"wrong models that this Mac didn't show: {'; '.join(bad)}")
    own_checks.run_memory(result)


def recheck(prove, result, part=""):
    """For the baseline with wrong ones. For a script of its own only the statements, as --wrong changes the baseline's."""
    said, name = io.StringIO(), f"{part} recheck".strip()
    options = ["--of", os.path.dirname(SCRIPTS[part][0])] if part else ["--wrong"]
    p = subprocess.Popen([sys.executable, "-B", ARM64 + "/recheck.py", prove.OUT, *options], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    start = time.time()
    for line in p.stdout:
        print(line, end="", flush=True); said.write(line)
        if line.startswith("accepted by the kernel (both): "): result.step(name + " statements")
    _, status, usage = os.wait4(p.pid, 0)
    p.returncode = code = os.waitstatus_to_exitcode(status)
    result.command(" ".join(["recheck", *options]), code, time.time() - start, usage)
    if code or not part and "refused by the kernel" not in said.getvalue():
        raise prove.Surprise(f"recheck.py: exit status {code}\n{said.getvalue()[-3000:]}")
    if not part: result.step("recheck wrong ones refused")


def run(job, out):
    for name in ("RATTLE_STORE", "RATTLE_REAL", "COPY_LAYERS"):
        if name in os.environ: raise SystemExit(f"{name} is set, and this check uses no store")
    os.makedirs(out, exist_ok=True)
    prove = load(out)
    import layers
    assert not layers.COPIES
    result, start = Result(job, out), time.time()
    earlier = os.path.abspath(os.environ["EARLIER"]) if os.environ.get("EARLIER") else ""
    result.keeps = Kept(result, earlier or None) if may_keep(job) and "rattle" in result.has["used"] else None
    if os.path.exists(out + "/used.json"): result.has["used"] |= json.load(open(out + "/used.json"))
    tree = prove.OUT + "/tree"
    try:
        if job.startswith(("arm64", "darwin")) and job != "arm64-model":
            prove.only_contracts(); prove.lay_out(tree); prove.fits_together(tree)
        if job == "arm64-ground": ground(prove, prove.Proof, tree, result); own_checks.run_mac_tables(result, prove)
        elif job.endswith("-recheck"): recheck(prove, result, job.split("-")[0])
        elif job.split("-")[0] in SCRIPTS: run_script(job, out, result)
        elif job == "arm64-model": model(prove, result)
        elif job.startswith("arm64-wrong-"): wrong(prove, tree, job, result)
        elif job.startswith("darwin-wrong-"): darwin_wrong(prove, tree, job, result)
        elif job == "hardware": hardware(prove, result)
        elif job == "recheck": recheck(prove, result)
        elif job == "x86-original": own_checks.run_original(result)
        elif job == "library": run_library(result, out)
        elif job == "antt-tests": own_checks.run_tests(result); own_checks.run_numbers(result)
        else:
            Proof = prove.Proof
            if job.startswith("x86"): Proof = for_x86(prove, kind_of(job)); lay_out_x86(prove, tree)
            if job == "x86-ground": ground(prove, Proof, tree, result)
            elif kind_of(job) in ("x86-all", "x86-tests", "x86-shared"): x86_all(prove, Proof, tree, group(prove, job), result)
            else:
                side = job.split("-")[0]
                found, left_out = {}, prove.parts.left_out
                def kept(*words): found.update(left_out(*words)); return found
                prove.parts.left_out = kept
                prove.run = measured(result, lambda crate, step, code: result.step(f"{side} {crate} {step}", "refused" if code else outcome(prove, crate, step, found)), result.keeps)
                prove.prove(given(Proof, prove)(tree, prove.OUT + "/proved"), group(prove, job))
        planned = fresh("steps", job).splitlines()
        if more := [s for s in result.has["steps"] if s not in planned]: raise prove.Surprise(f"not in the plan, so `expected` lacks them: {', '.join(more)}")
        missing = [s for s in planned if not result.has["steps"].get(s, "").startswith("accepted")]
        if missing: raise prove.Surprise(f"no result for {', '.join(missing)}")
    except prove.Surprise as e:
        result.has["fault"] = str(e)[:20000]; result.write()
        sys.exit(f"FAILED: {job}: {e}")
    result.has["scripts"] = scripts()
    result.has["finished"] = True; result.has["seconds"] = round(time.time() - start); result.write()
    print(f"{job}: all {len(result.has['steps'])} steps have the result that they should")


# ---------------------------------------------------------------------------------------------------- between jobs

def sum_of(path):
    with open(path, "rb") as f: return hashlib.file_digest(f, "sha256").hexdigest()


def pack(job, out, archive):
    """A ground job hands on all of proved/, and the others only what their own steps wrote. A job that has failed gives no sum, so none
    of this run's jobs can start from it. It is for a later run, which may take the steps that were accepted."""
    result = json.load(open(f"{out}/{job}.json"))
    names = sorted(os.listdir(out + "/proved")) if os.path.isdir(out + "/proved") else []
    own = {n for it in result["kept"].values() for n in it["files"]}
    if not job.endswith("-ground"): names = [n for n in names if ".theorem" in n or n in own]
    if not result["finished"]: names = [n for n in names if n in own]
    if not names: raise SystemExit("nothing to pack")
    subprocess.run(["tar", "--create", "--use-compress-program", "zstd -T0 -3", "--file", archive, "--directory", out, *(f"proved/{n}" for n in names)], check=True)
    result["made"][os.path.basename(archive)] = sum_of(archive)
    with open(f"{out}/{job}.json", "w") as f: json.dump(result, f, indent=1)
    # GitHub reads what is printed here as outputs, and takes no other lines.
    if result["finished"]: print(f"sum={result['made'][os.path.basename(archive)]}")
    else: print(f"{job} didn't finish, so no job of this run may use this", file=sys.stderr)


def on_main(run, repo):
    """Whether the run was started on main. A branch's run is made by that branch's own workflow, which could note anything, so its steps don't count.
    This isn't in tools.py, since the tools' key has that file."""
    import tools
    return json.loads(tools.gh("api", f"repos/{repo}/actions/runs/{run}"))["head_branch"] == "main"


def earlier(job, folder):
    """What the newest run with this very compiler left of the job. To put a check together it is the run with the most steps that count.
    A fault here only means that all steps run."""
    if job.startswith("darwin-wrong-"): return earlier_rows(job, folder)
    import tools
    repo, own = os.environ["GITHUB_REPOSITORY"], sum_of(os.environ["RATTLE"])
    def said_by(run):
        """The run's result, if it has steps to take."""
        shutil.rmtree(folder, ignore_errors=True)
        tools.download(run, f"result-{job}", folder + "/said", repo)
        with open(f"{folder}/said/{job}.json") as f: said = json.load(f)
        if (said["job"], said["run"], said["used"].get("rattle")) != (job, run, own) or not said.get("kept") or not said["made"].get(job + ".tar.zst"): return None
        if not said.get("finished"): print(f"  run {run}: {job} failed or didn't end there, so nothing is taken from it"); return None
        return said
    def found():
        runs = (run for run in tools.runs_with(f"result-{job}", repo) if run != os.environ["RUN"])
        if not TOGETHER:
            for run in runs:
                if said := said_by(run): yield said
            return
        old = []
        for run in dict.fromkeys([pin.pin()["run"], *runs]):  # the pin's own first, as many runs may have come after it
            try:
                if run != pin.pin()["run"] and not on_main(run, repo): continue
                if (said := said_by(run)) and (n := sum(counts({"run": run, **it}) for it in said["kept"].values())): old.append((n, said))
            except (OSError, subprocess.SubprocessError) as e: print(f"  run {run} has no result to read any more: {e}")
        for _, said in sorted(old, key=lambda it: -it[0]): yield said
    try:
        for said in found():
            run, sum_ = said["run"], said["made"][job + ".tar.zst"]
            shutil.rmtree(folder, ignore_errors=True)
            try: tools.download(run, job, folder + "/in", repo)
            except subprocess.CalledProcessError: continue  # it is kept for a shorter time than the result
            with contextlib.redirect_stdout(sys.stderr): unpack(f"{folder}/in/{job}.tar.zst", folder, sum_)
            with open(folder + "/result.json", "w") as f: json.dump(said, f)
            print(f"{job}: run {run} has {len(said['kept'])} steps by the same compiler, of commit {said['commit']}")
            return
    except (Exception, SystemExit) as e:
        print(f"::warning::{job}: an earlier run couldn't be read, so every step runs: {e} {getattr(e, 'stderr', '') or ''}")
    shutil.rmtree(folder, ignore_errors=True)
    print(f"{job}: no earlier run with this compiler has steps to take")


def earlier_rows(job, folder):
    """The rows of part `darwin` that the newest finished runs with this very compiler saw. Rows move between the jobs when one is added,
    so each job reads all of their results. Nothing but the results is read."""
    import tools
    kept = {}
    try:
        repo, own = os.environ["GITHUB_REPOSITORY"], sum_of(os.environ["RATTLE"])
        for i in range(GROUPS["darwin-wrong"]):
            name = f"darwin-wrong-{i + 1}"
            first = [pin.pin()["run"]] if TOGETHER else []
            for run in dict.fromkeys([*first, *tools.runs_with(f"result-{name}", repo)]):
                if run == os.environ["RUN"]: continue
                try:
                    if TOGETHER and run not in first and not on_main(run, repo): continue
                    shutil.rmtree(folder, ignore_errors=True)
                    tools.download(run, f"result-{name}", folder + "/said", repo)
                    with open(f"{folder}/said/{name}.json") as f: said = json.load(f)
                except (OSError, ValueError, subprocess.SubprocessError) as e: print(f"  run {run} has no result to read any more: {e}"); continue
                if (said["job"], said["run"], said["used"].get("rattle")) != (name, run, own) or not said.get("finished"): continue
                for entry, it in said.get("kept", {}).items():
                    if not TOGETHER or counts({"run": run, **it}): kept.setdefault(entry, {"run": run, **it})
                break
    except (Exception, SystemExit) as e: print(f"::warning::{job}: earlier runs couldn't be read, so rows run: {e}")
    shutil.rmtree(folder, ignore_errors=True)
    if not kept: print(f"{job}: no earlier run with this compiler has rows to take"); return
    os.makedirs(folder)
    with open(folder + "/result.json", "w") as f: json.dump({"run": "", "used": {"rattle": own}, "kept": kept}, f)
    print(f"{job}: earlier runs have {len(kept)} rows by the same compiler")


def unpack(archive, out, sum=None):
    """Without a sum, the verdict compares it with what the job that made it has noted."""
    found = sum_of(archive)
    if sum is not None and found != sum: raise SystemExit(f"{archive} has the sum {found}, not {sum or 'any that was given'}")
    os.makedirs(out, exist_ok=True)
    subprocess.run(["tar", "--extract", "--use-compress-program", "zstd -d", "--file", archive, "--directory", out], check=True)
    used = json.load(open(out + "/used.json")) if os.path.exists(out + "/used.json") else {}
    with open(out + "/used.json", "w") as f: json.dump(used | {os.path.basename(archive): found}, f)
    os.remove(archive)


def unpack_or_fetch(archive, out, sum=None):
    """`unpack`, but on GitHub a damaged download is fetched again from this run, at most twice. Then it is refused. An archive
    without a sum has only zstd's own check here."""
    import tools
    for left in (2, 1, 0):
        try: return unpack(archive, out, sum)
        except (SystemExit, subprocess.CalledProcessError, OSError) as e:
            if not left or sum == "" or "GITHUB_RUN_ID" not in os.environ: raise
            folder, file = os.path.split(archive)
            print(f"::warning::{file} is damaged, so it is fetched again: {e}", file=sys.stderr, flush=True)
            if os.path.exists(archive): os.remove(archive)
            try: tools.download(os.environ["GITHUB_RUN_ID"], file.removesuffix(".tar.zst"), folder, os.environ["GITHUB_REPOSITORY"])
            except subprocess.CalledProcessError as gone: print(f"::warning::{gone} {gone.stderr or ''}", file=sys.stderr, flush=True)


# ---------------------------------------------------------------------------------------------------- the verdict

def parts_of(results):
    """What the steps of a crate with modules left out have to say, from the lists of the ground jobs."""
    return {f"{r['job'].split('-')[0]} {crate} {step}": load().parts.verdict(crate, r["left_out"])
            for r in results if "left_out" in r for crate, (_, gone) in r["left_out"].items() if gone for step in ("contracts", "theorem", "typing")}


def origins(results): return sorted({run for r in results for run in r.get("reused", {}).values()})


def lists(side, at):
    """The sums of the files that steps read and no step makes: the lists of the logic's sums, and the modules of a crate with modules
    left out that lose lines. prove.py writes them from the commit's sources. So the verdict works them out by itself, in prove.py's
    own way and without running a step, and trusts no job's word for them."""
    os.makedirs(at, exist_ok=True); at = os.path.realpath(at)
    load(at).ANTT = shutil.which("true")  # laying out the tree prints a crate's source with it, which isn't logic
    if side in SCRIPTS: its = load_script(side, at); prove = its.prove; (its.lay_out_all if side == "quick" else prove.lay_out)(at + "/tree"); Proof = prove.Proof
    elif side == "x86": prove = load(at); Proof = for_x86(prove); lay_out_x86(prove, at + "/tree")
    else: prove = load(at); prove.only_contracts(); prove.lay_out(at + "/tree"); Proof = prove.Proof
    proof = Proof(at + "/tree", at + "/proved")
    proof.logic(lambda *_: None)
    for crate in prove.CRATES:
        for part, prefix in (("specs", ""), ("lemmas", "Lemmas/")): proof.antt(crate, part, prefix)
    import layers  # beside prove.py, which `load` has put in the path
    modules = [os.path.basename(p) for p in glob.glob(glob.escape(at) + "/proved/*.antt")]
    return {n: sum_of(f"{at}/proved/{n}") for n in [*(f"hashes-{l}" for l in layers.LAYERS), *modules]}


def lists_read(results):
    """`lists` of each side of the check that read one of those files. Each has a process of its own, as they change prove.py in different ways."""
    found = {}
    for side in sorted({r["job"].split("-")[0] for r in results for it in r.get("kept", {}).values() if any(n.startswith("hashes-") or n.endswith(".antt") for n in it.get("reads", {}))}):
        with tempfile.TemporaryDirectory() as at:
            r = subprocess.run([sys.executable, "-B", os.path.abspath(__file__), "lists", side, at], capture_output=True, text=True, env={**os.environ, "GENERATED": os.environ.get("GENERATED", "/none")})
        # Without them, whatever read one is a fault.
        if r.returncode: print(f"::error::the lists of {side}: {r.stderr[-3000:]}", file=sys.stderr, flush=True)
        else: found[side] = json.loads(r.stdout.splitlines()[-1])
    return found


def other_scripts(results):
    """Where a job loaded a script that isn't the commit's own, by the verdict's copy of the commit, or doesn't say which ones tried its wrong variants."""
    ours = functools.cache(lambda p: sum_of(f"{REPO}/{p}") if os.path.isfile(f"{REPO}/{p}") else "")
    silent = [f"{r['job']}: doesn't say which scripts it loaded" for r in results if "-wrong-" in r["job"] and r["finished"] and not r.get("scripts")]
    return silent + [f"{r['job']}: ran {p} with the sum {sum}, and the commit has {ours(p) or 'no such file'}" for r in results for p, sum in r.get("scripts", {}).items() if ours(p) != sum]


def behind_the_variants(results):
    """The scripts below compiler/ that the jobs with wrong variants loaded, by part."""
    found = {}
    for r in results:
        if "-wrong-" in r["job"]: found.setdefault(r["job"].split("-")[0], {}).update({p: sum for p, sum in r.get("scripts", {}).items() if p.startswith("rattle/compiler/")})
    return found


def origin(it):
    """Where a step that was taken comes from, as its entry says and no more."""
    if counts(it): said = "from nothing" if "from_nothing" in it else "from nothing, as pin.json says of that run"
    else: said = "not from nothing" if "from_nothing" in it else "origin not recorded"
    return f"run {it['run']}, " + (f"commit {it['commit'][:9]}, " if it.get("commit") else "") + said


def reuse(results):
    """What was taken from earlier runs and what ran, in short, and then each step."""
    from collections import Counter
    taken = [(r["job"], name, r.get("kept", {}).get(name)) for r in results for name in r.get("reused", {})]
    ran = [(r["job"], name, why) for r in results for name, why in r.get("anew", {}).items()]
    always = sum(len(r["commands"]) for r in results) - len(taken) - len(ran)
    where = Counter(origin(it) if it else "origin not recorded" for _, _, it in taken)
    whys = Counter(part for _, _, why in ran for part in why.split("; "))
    said = ["### Taken from earlier runs, and run now", "",
            f"{len(taken)} steps are accepted with the store: an earlier run proved them with the same key, and nothing proved them again here. "
            f"{len(ran)} that could have been taken ran now, and {always} more are never taken.", ""]
    said += [f"- {n} from {it}" for it, n in where.most_common()] + ([""] if where else [])
    said += ["Why steps ran, most common first:", "", *(f"- {n}: {it}" for it, n in whys.most_common(20))] if ran else []
    if len(whys) > 20: said += [f"- and {len(whys) - 20} more reasons, in the list below"]
    each = ["", "<details><summary>Each step</summary>", "", "| Job | Step | Key | Where from, or why it ran |", "| --- | --- | --- | --- |"]
    each += [f"| {job} | {name} | {it['key'] if it else ''} | {origin(it) if it else 'origin not recorded'} |" for job, name, it in sorted(taken, key=lambda t: t[:2])]
    each += [f"| {job} | {name} | | ran now: {why[:600]} |" for job, name, why in sorted(ran)]
    return said + [""], each + ["", "</details>", ""]


def broken(results, tools, lists={}):
    """Where a check that is put together has something of unknown origin: another checker, a step taken that doesn't count, or one that
    read a file which no step here made or took, and which isn't the list in `lists` for its side."""
    its = pin.pin()
    found = [f"{name} has the sum {sum or 'of nothing'}, and pin.json says {its[name]}" for name, sum in tools.items() if sum != its[name]]
    made = {(n, sum) for r in results for it in r.get("kept", {}).values() for n, sum in it["files"].items()}
    for r in results:
        for name, it in r.get("kept", {}).items():
            taken = r["reused"].get(name)
            if taken and (it["run"] != taken or not counts(it)): found.append(f"{r['job']}: {name} is from run {taken}, and doesn't count as proved from nothing")
            if not taken and it["run"] != r["run"]: found.append(f"{r['job']}: {name} is noted as from run {it['run']}, and not as taken")
            found += [f"{r['job']}: {name} read a {n} that no step here made or took" for n, sum in it.get("reads", {}).items()
                      if (n, sum) not in made and lists.get(r["job"].split("-")[0], {}).get(n) != sum]
        found += [f"{r['job']}: {name} was taken, and nothing says from where" for name in r.get("reused", {}) if name not in r.get("kept", {})]
    return found


def faults(want, results, needs, commit, run, tools, may_reuse=False):
    """Everything that keeps this from being a pass. `want` has each job with its steps."""
    ids = {"plan"} | {re.sub(r"-\d+$", "", job) for job in want}  # GitHub's jobs, each with all of its groups
    if ids - {"plan", "hardware", "library"}: ids.add("build")
    found = [f"job {name}: {needs[name]['result'] if name in needs else 'the verdict did not wait for it'}"
             for name in sorted(ids | set(needs)) if needs.get(name, {}).get("result") != ("success" if name in ids else "skipped")]
    by_job = {}
    for r in results:
        if r["job"] in by_job: found.append(f"{r['job']}: two results")
        by_job[r["job"]] = r
        if (r["commit"], r["run"]) != (commit, run): found.append(f"{r['job']}: a result of commit {r['commit']} in run {r['run']}")
        if not r["finished"]: found.append(f"{r['job']}: didn't finish. {r.get('fault', 'It was ended from outside')[:1500]}")
    made = {name: sum for r in results for name, sum in r["made"].items()}
    for r in results:
        for name, sum in r["used"].items():
            if name == "antt" and r["job"] == "hardware": continue  # that job is on a Mac, and builds its own
            if sum != (tools | made).get(name): found.append(f"{r['job']}: used {name} with the sum {sum}, which no job of this run made")
        if r["job"] not in ("hardware", "antt-tests", "library") and not {"rattle", "antt"} <= set(r["used"]): found.append(f"{r['job']}: doesn't say which compiler it used")
        if r.get("reused") and not may_reuse: found.append(f"{r['job']}: steps of runs {', '.join(origins([r]))}, and this run may take none")
    in_part = parts_of(results)
    for job, steps in want.items():
        if job not in by_job: found.append(f"{job}: no result at all")
        for step in steps:
            got = by_job.get(job, {"steps": {}})["steps"].get(step, "missing")
            should = in_part.get(step, "accepted")
            if got != should: found.append(f"{step} ({job}): {got}" + (f", and not `{should}`" if got.startswith("accepted") else ""))
    for r in results:
        found += [f"{step} ({r['job']}): a step that isn't in the list" for step in r["steps"] if step not in want.get(r["job"], [])]
    return found


def table(results):
    lines = ["| Job | Command | Exit | Seconds | CPU seconds | Peak MiB |", "| --- | --- | --- | --- | --- | --- |"]
    for r in sorted(results, key=lambda r: r["job"]):
        lines += [f"| {r['job']} | {name} | {code} | {s} | {cpu} | {peak} |" for name, code, s, cpu, peak in r["commands"]]
    return "\n".join(lines)


def verdict(parts, folder, needs):
    results = [json.load(open(os.path.join(at, n))) for at, _, names in os.walk(folder) for n in sorted(names) if n.endswith(".json")]
    commit, run = os.environ["COMMIT"], os.environ["RUN"]
    tools = {k: os.environ.get(k.upper() + "_SUM", "") for k in ("rattle", "antt", "antt_core")}
    want = expected(parts)
    needs, from_mac = json.load(open(needs)), ""
    if TOGETHER and "hardware" in want and needs.get("hardware", {}).get("result") == "skipped":
        import hardware as mac  # taken here once more, and not on the plan's word
        try: results.append(mac.take(want["hardware"]) | {"commit": commit, "run": run}); from_mac = pin.pin()["run"]; needs["hardware"] = {"result": "success"}
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as e: print(f"::error::the test on a Mac: {e} {getattr(e, 'stderr', '') or ''}", file=sys.stderr, flush=True)
    found = faults(want, results, needs, commit, run, tools, os.environ.get("REUSE") in ("yes", "together"))
    found += other_scripts([r for r in results if not (from_mac and r["job"] == "hardware")])  # that one ran the pinned commit's
    if TOGETHER: found += broken(results, tools, lists_read(results))
    reused, count = sum(len(r.get("reused", {})) for r in results), sum(len(r["commands"]) for r in results)
    is_full = set(parts) >= set(PARTS) and not reused
    lists = [r["left_out"] for r in results if "left_out" in r]
    in_part = [f"{c} ({n - len(gone)} of {n} modules)" for l in lists for c, (n, gone) in l.items() if gone]
    full = "ACCEPTED: the full check for ARM64 and macOS" + (f", with crates accepted in part: {', '.join(in_part)}" if in_part else "")
    head = "FAILED" if found else full if is_full else ("ACCEPTED" + (f", {reused} OF {count} STEPS REUSED from runs {', '.join(origins(results))}" if reused else "") + f", BUT THIS IS NO FULL CHECK{' FROM NOTHING' if reused else ''}: "
        + ("the parts " if reused else "only ") + ' '.join(parts)) + (f". Accepted in part: {', '.join(in_part)}" if in_part else "")
    if TOGETHER and not found:
        head = (f"ACCEPTED, PUT TOGETHER FROM STEPS PROVED FROM NOTHING: {count - reused} of {count} steps ran now, and {reused} are from "
                f"{'runs ' + ', '.join(origins(results)) if reused else 'no other run'}" + ("" if set(parts) >= set(PARTS) else f". ONLY THE PARTS {' '.join(parts)}")
                + (f". Accepted in part: {', '.join(in_part)}" if in_part else ""))
    if from_mac and not found: head += f". The model's test on a Mac didn't run now, and is from run {from_mac}, as nothing that it rests on has changed"
    rests = [f"{' and '.join(above)} rest on {c}, which has no theorem" for c, above in UNPROVED.items()] if "x86" in parts else []
    if rests and not found: head += ". " + ". ".join(rests)
    source = os.environ.get("TOOLS_FROM", "")
    built = f"run {source} built from the same input, so it wasn't built again," if source else "this run built"
    its = pin.pin()
    by = (f"The proofs were checked by a fixed `rattle` for x86-64 Linux with the sum {tools['rattle']}, built from commit {its['commit']}. "
          f"This run also built the commit's own, with the sum {os.environ.get('NEW_SUM', '')}, and that one checked nothing here. "
          "**So the pinned compiler accepts the new sources. Whether the new one accepts them is said by the next full run.**\n\n"
          + (f"The run from nothing, {its['run']}, didn't note how it ran its steps. By reading its source, the command, the folder and the exit code are the same as "
             "now, but its steps saw the runner's whole environment, and not a fixed list of variables.\n\n" if its.get("seed_step") else "")
          + (f"**Run {its['run']} ended red, in jobs that no run takes from, those with wrong variants and the second checks, and in no other.** Nothing was taken from them, and all of those of the parts named here ran now:\n\n"
             + "".join(f"- `{n}`: {why}\n" for n, why in its["red"].items()) + "\n" if its.get("red") else "") if TOGETHER else
          f"The proofs were checked by a `rattle` for x86-64 Linux with the sum {tools['rattle']}, which {built} for that commit. ")
    # A run with no fault ends green. Whether it was the full check is said apart from that: here, as an output, and in the name of the job `answer`.
    full_check = "yes" if is_full and not found else "no"
    if to := os.environ.get("GITHUB_OUTPUT"):
        short = "FAILED" if found else f"ACCEPTED, {reused} of {count} steps reused, {'the full check' if is_full else 'no full check from nothing'}"
        with open(to, "a") as f: f.write(f"said={short}\nfull={full_check}\n")
    said = [f"## {head}", "", f"full: {full_check}. Commit {commit}. {sum(map(len, want.values()))} steps expected in {len(want)} jobs, {len(found)} faults.", "",
            by +
            "**The compiler that we ship for the Mac didn't run here, so a pass says nothing about that binary.**", ""]
    for part, (path, about, _) in SCRIPTS.items():
        if part not in parts and os.path.exists(f"{ARM64}/{path}"): said += [f"**What {path} proves of {about} wasn't checked here**" + (f": that is part `{part}`." if has_script(part) else "."), ""]
    if more := not_here(parts): said += ["What isn't in this about x86-64:", "", *("- " + m for m in more), ""]
    said += ["```", *found[:200], "```", ""] if found else []
    if unseen := sorted(s for r in results for s in r["steps"] if " wrong one accepted: " in s):
        said += ["Wrong changes that no theorem here catches. The scripts list them, and ask that they are accepted:", "", *(f"- {s.replace(' wrong one accepted', '')}" for s in unseen), ""]
    if behind := behind_the_variants(results):
        said += ["The scripts that the jobs with wrong variants loaded:", "", *(f"- `{part}`: " + ", ".join(f"{p.removeprefix('rattle/compiler/')} ({sum[:16]})" for p, sum in sorted(its.items())) for part, its in sorted(behind.items())), ""]
    said += [*told_library(parts), ""]
    if tests := own_checks.told(results): said += [*tests, ""]
    if in_part: said += ["Modules that no step here was given:", "", "```", *(load().parts.told(l) for l in lists if any(g for _, g in l.values())), "```", ""]
    short, each = reuse(results)
    if reused: said += short
    print("\n".join(said))
    if to := os.environ.get("GITHUB_STEP_SUMMARY"):  # GitHub takes 1 MiB of it at most
        with open(to, "a") as f: f.write("\n".join(said + (each if reused and len("\n".join(each)) < 500_000 else [])) + "\n" + table(results)[:400_000] + "\n")
    sys.exit(1 if found else 0)


def main():
    match sys.argv[1:]:
        case ["plan", parts]:
            its = asked(parts)
            print("parts=" + " ".join(its))
            for p in PARTS + MORE: print(f"{p}={'yes' if p in its else 'no'}")
            for k, n in GROUPS.items(): print(f"{k + '-groups' * (k in MORE)}={json.dumps(list(range(1, n + 1)))}")
        case ["unchecked"]: its = same_unchecked(); print(f"UNCHECKED.md names each of the {len(its)} crates whose theorem isn't checked on ARM64")
        case ["shared"]: print("\n".join(shared()))
        case ["steps", job]: print("\n".join(steps_of(job)))
        case ["expected", parts]:
            for job, steps in expected(asked(parts)).items():
                for step in steps: print(f"{job}\t{step}")
        case ["run", job, out]: run(job, out)
        case ["pack", job, out, archive]: pack(job, out, archive)
        case ["unpack", archive, out, *sum] if len(sum) < 2: unpack_or_fetch(archive, out, *sum)
        case ["earlier", job, folder]: earlier(job, folder)
        case ["lists", side, at]: print(json.dumps(lists(side, at)))
        case ["verdict", parts, folder, needs]: verdict(asked(parts), folder, needs)
        case _: sys.exit(__doc__)


if __name__ == "__main__": main()
