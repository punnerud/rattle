#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""prove.py OUT: proves the arm64 baseline's theorems, and sees wrong variants refused.

It is written after roscopeco/rattle's prove.py and layer.py (see README.md). It takes $RATTLE, the compiler,
and $ANTT, and writes only in OUT, whose disk needs 5 GB. It lays out the tree in OUT/tree as links, with `over/` in front of the
compiler's own files, so that nothing in the repository changes."""
import importlib.util, functools, hashlib, os, re, shutil, struct, subprocess, sys, time
import layers, parts, raw_code

HERE = os.path.dirname(os.path.realpath(__file__))
REPO = os.path.realpath(HERE + "/../../../..")
B = "compiler/backend/"
A = B + "arm64/"
RATTLE, ANTT = (os.path.realpath(os.environ[k]) for k in ("RATTLE", "ANTT"))
if len(sys.argv) < 2 or sys.argv[1].startswith("-") or sys.argv[2:] not in ([], ["--slow"]):
    sys.exit("usage: prove.py OUT [--slow]")
OUT = os.path.realpath(sys.argv[1])
THREADS = os.environ.get("THREADS", "1")
JOBS = int(os.environ.get("JOBS", "1"))  # steps at once, each with THREADS
LIBRARY = "core os access heap global alloc std".split()

# Each crate's folder and what it depends on, in order.
CRATES = {}
for line in f"""
core library/core
os library/os core
access library/access core os
global library/global core
alloc library/alloc core global
heap library/heap core access os
std library/std core access alloc global heap os
std_lemmas compiler/lemmas/std core std
goal_lemmas compiler/lemmas/goals core std_lemmas std
limits compiler/limits core goal_lemmas std
base compiler/base core goal_lemmas std_lemmas limits std
stack compiler/base/stack core goal_lemmas limits std
encoding compiler/encoding core base goal_lemmas std_lemmas limits std
mir compiler/mir core base stack encoding goal_lemmas std_lemmas limits std
layout {B}abi/layout core base stack goal_lemmas std_lemmas limits mir std
pool compiler/pool core goal_lemmas limits std
object {B}object core base encoding goal_lemmas std_lemmas limits pool std
assembler {B}x86/assembler core object base goal_lemmas limits std
runtime_words {B}runtime/words core goal_lemmas std
arm64_runtime_words {A}runtime_words core goal_lemmas runtime_words std
arm64_decoding {A}decoding core std std_lemmas goal_lemmas limits base object assembler runtime_words arm64_runtime_words
arm64_processor {A}processor core std std_lemmas goal_lemmas limits base object assembler arm64_decoding
arm64_order {A}order core std std_lemmas goal_lemmas
arm64_theory {A}theory core os access heap global alloc std std_lemmas goal_lemmas limits base object assembler arm64_decoding arm64_processor
table_listings {B}abi/tables/listings core assembler std
table_linking {B}abi/tables/linking core object assembler std
recipes {B}abi/tables/recipes core layout table_linking object assembler base goal_lemmas limits mir std
tables {B}abi/tables core table_listings recipes object assembler base goal_lemmas limits std
x64_refinement {B}codegen/baseline/refinement core layout object assembler mir std
x64_backend {B}codegen/baseline core layout recipes x64_refinement object assembler base stack encoding goal_lemmas std_lemmas limits mir std
wide_run {B}codegen/optimizing/run core std
o3_interface {B}codegen/common/interface core layout recipes x64_refinement x64_backend wide_run object assembler arm64_processor mir std
link {B}link core object base goal_lemmas std_lemmas limits pool std
runtime {B}runtime core object assembler runtime_words base goal_lemmas limits std
memo compiler/base/memo core goal_lemmas std
walk compiler/base/walk core base goal_lemmas limits std
parallel compiler/pool/parallel core base goal_lemmas std_lemmas limits pool std
types compiler/types core base memo walk encoding goal_lemmas std_lemmas limits pool parallel std
foreign {B}abi/ffi/foreign core base encoding goal_lemmas limits mir types std
adapters {B}abi/ffi/adapters core foreign layout object runtime_words assembler base encoding goal_lemmas limits mir std
hosted {B}abi/ffi/hosted core adapters object runtime assembler base goal_lemmas limits std
x64_linking {B}codegen/common/linking core layout tables table_linking table_listings x64_refinement x64_backend o3_interface link object runtime assembler base mir std
arm64_linking {A}linking core layout tables table_linking table_listings x64_refinement x64_backend o3_interface x64_linking object assembler arm64_processor base mir std
arm64_loading {A}loading core layout tables table_linking table_listings x64_refinement x64_backend o3_interface x64_linking object assembler arm64_processor link arm64_linking base mir std
arm64_witness {A}witness core layout tables table_linking table_listings x64_refinement x64_backend o3_interface x64_linking object assembler arm64_processor arm64_linking base mir std
arm64_theorems {A}theorems core layout tables table_linking table_listings x64_refinement x64_backend o3_interface x64_linking object assembler arm64_processor arm64_theory arm64_decoding arm64_order link arm64_linking arm64_loading arm64_witness base mir std
macho_image {B}macho/image core link object base goal_lemmas pool std
machine {B}x86/machine core std_lemmas std
ids {B}codegen/optimizing/ir/ids core machine goal_lemmas std_lemmas std
wide_limits compiler/limits/optimizing core goal_lemmas std
mid {B}codegen/optimizing/ir/mid core ids wide_run machine goal_lemmas std_lemmas wide_limits std
o3_graph {B}codegen/common/graph core layout recipes x64_refinement x64_backend o3_interface ids mid wide_run object machine base goal_lemmas mir std
codegen {B}codegen core hosted layout tables table_linking recipes x64_refinement x64_backend o3_graph o3_interface x64_linking link object runtime assembler base encoding goal_lemmas std_lemmas limits mir pool parallel std arm64_processor arm64_theory arm64_linking arm64_loading arm64_witness arm64_theorems
arm64_darwin {A}darwin core layout tables table_linking table_listings x64_refinement x64_backend o3_interface x64_linking object assembler arm64_processor arm64_theory link macho_image arm64_linking arm64_loading arm64_witness arm64_order arm64_theorems base mir std
""".split("\n"):
    if line: CRATES[line.split()[0]] = line.split()[1:]

# What each crate below is proved for, in this order. The names are looked for in its sources.
THEOREMS = {
    "arm64_decoding": ["the words are decoded as specified"],
    "runtime_words": ["the functions give the specified words"],
    "arm64_runtime_words": ["the runtime's words are decoded as specified"],
    "arm64_order": ["words_in_turns"],
    "arm64_theory": ["arm64_follows"],
    "assembler": ["the assembler writes the specified bytes"],
    "runtime": ["the runtime's functions write the specified routines"],
    "adapters": ["its functions meet their contracts"],
    "hosted": ["its functions meet their contracts"],
    "layout": ["its functions meet their contracts"],
    "object": ["its functions meet their contracts"],
    "link": ["its functions meet their contracts"],
    "table_listings": ["its functions meet their contracts"],
    "table_linking": ["its functions meet their contracts"],
    "recipes": ["the recipes' functions write the specified code"],
    "tables": ["the tables' functions write the specified routines"],
    "x64_refinement": ["its functions meet their contracts"],
    "x64_backend": ["the baseline generator's functions write the specified code"],
    "o3_interface": ["its functions meet their contracts"],
    "arm64_processor": ["its lemmas and proofs"],
    "x64_linking": ["its proofs, without the modules in left_out.tsv"],
    "arm64_linking": ["its lemmas and proofs"],
    "arm64_loading": ["can_be_started"],
    "arm64_witness": ["its lemmas and proofs"],
    "arm64_theorems": ["arm64_implements", "linked_implements", "a_host", "add_checked_implements", "never_race_in_turns", "runs_in_turns"],
    "adapters": ["its functions meet their contracts"],
    "hosted": ["its functions meet their contracts"],
    "o3_graph": ["its functions meet their contracts"],
    "codegen": ["whole programs have code that does what their MIR says"],
    "macho_image": ["the writer makes a file that is linked"],
    "arm64_darwin": ["parses", "linked_image", "begins", "ends_at_exit", "a_whole_program", "sum_ends_with_55", "still_darwin", "never_race_on_macos", "is_image", "asks"],
}

# The original's proofs about a whole process of x86's Linux. They don't hold here yet, so they and the lines
# that name them are left out. Nothing that is proved here uses them.
WAITS = "Compiled Functions Holes Loads Locals Recipes Runtime Serving Statics Stubs Tables Theorem Values Words".split()

# The logic's libraries: the folders of //bazel's own lists, and then the backend's.
LOGIC_SETS = ("compiler_logic", "stated_logic", "logic", "linux_logic")
LOGIC = [("RattleScripts", "build/scripts"), ("RattleBehavior", B + "refinement/behavior"), ("RattleInstances", B + "refinement/instances"),
         ("RattleFunction", B + "refinement/function"), ("RattleThreads", B + "refinement/threads"),
         ("RattleUsable", B + "abi/layout/usable"), ("RattleTables", B + "abi/tables/model"),
         ("RattleTableRuntime", B + "abi/tables/runtime"), ("RattleTableAssembly", B + "abi/tables/assembly"),
         ("RattleTableCache", B + "abi/tables/cache"), ("RattleLists", "compiler/base/lists"),
         ("RattleLemmas", "compiler/lemmas")]
X86_LOGIC = [("RattleX86" + n.capitalize(), f"{B}refinement/model/{n}")
          for n in "words arithmetic floats decoding execution instructions process".split()]


class Surprise(Exception): pass


def run(words, cwd):
    r = subprocess.run(words, cwd=cwd, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def files(folder, end=""):
    for at, folders, names in os.walk(folder, followlinks=True):
        for name in names:
            if name.endswith(end): yield os.path.relpath(os.path.join(at, name), folder)


def fields_are_fresh():
    """What the lemmas about the runtime's words say about fields is written from the decoder's tests, so it may be stale."""
    spec = importlib.util.spec_from_file_location("fields", HERE + "/runtime_words/fields.py")
    fields = importlib.util.module_from_spec(spec); spec.loader.exec_module(fields)
    found = fields.stale()
    if found: raise Surprise(f"run runtime_words/fields.py, as the decoder's tests have changed since it wrote {', '.join(found)}")


def lay_out(tree):
    """Writes the tree of links, and the sources that the build computes from others."""
    fields_are_fresh()
    if said := raw_code.differs(): raise Surprise(f"code is made from bytes where raw_code.tsv doesn't list it:\n{said}")
    links = {name: f"{REPO}/{name}" for name in ("antt", "x86-model")}
    absent = set(open(HERE + "/over/absent").read().split())
    over = set(files(HERE + "/over")) - {"absent", "README.md"}
    links |= {f"rattle/{name}": f"{REPO}/rattle/{name}" for name in ("antt", "bazel", "library", "logic")}
    folders = layers.outermost(f for f in [c[0] for c in CRATES.values()] + [f for _, f in LOGIC + X86_LOGIC] + [A + "model"] if f.startswith("compiler/"))
    ours = {f"{folder}/{f}" for folder in folders for f in files(f"{REPO}/rattle/{folder}")}
    unknown = {f for f in absent if not os.path.exists(f"{REPO}/rattle/{f}")}
    assert not unknown, unknown
    links |= {f"rattle/{f}": f"{HERE}/over/{f}" if f in over else f"{REPO}/rattle/{f}" for f in (ours | over) - absent}
    layers.link(tree, links)
    call_table(tree)
    # What computes a run of MIR is among the tests of the machine, and the rest of those isn't needed.
    scripts = f"{tree}/rattle/build/scripts/src"
    os.makedirs(scripts)
    os.symlink(f"{REPO}/rattle/logic/semantics/machine/tests/src/Script.antt", scripts + "/Script.antt")
    open(scripts + "/Lib.antt", "w").write("pub mod Script\n")
    listing = f"{B}abi/tables/listings"
    os.makedirs(f"{tree}/rattle/{listing}/src")
    printed = subprocess.run([ANTT, "nf", "--whole", "--no-cache", f"{REPO}/rattle/{B}abi/tables/assembly/src/Print.antt", "text"],
                             capture_output=True, text=True)
    if printed.returncode: raise Surprise("the listings: " + printed.stderr[:2000])
    header = open(f"{REPO}/rattle/{listing}/line.rt").read()
    open(f"{tree}/rattle/{listing}/src/lib.rt", "w").write(header + printed.stdout.replace('"', ""))


def call_table(tree):
    """As bootstrap/steps.sh's write_call_table."""
    out = f"{tree}/rattle/build/call-table/src"
    lock = [l.split() for l in open(REPO + "/rattle/logic/linux/table/model.lock") if l.strip()]
    modules = []
    for sum, file in lock:
        module = file.split("/", 3)[3]
        modules.append(module)
        lines = open(f"{REPO}/x86-model/{file}").read().split("\n")
        end = next(i for i, l in enumerate(lines) if not re.fullmatch(r"--( [^\r]*)?", l))
        marks = [i for i in range(end) if re.match(r"-- (SPDX-License-Identifier: |Modified by )", lines[i])]
        start = marks[-1] + 1 if marks and lines[0].startswith("-- Copyright ") else 0
        body = "\n".join(lines[start:])
        if hashlib.sha256(body.encode()).hexdigest() != sum: raise Surprise(f"{file} differs from model.lock")
        os.makedirs(os.path.dirname(f"{out}/{module}"), exist_ok=True)
        open(f"{out}/{module}", "w").write(re.sub(r"\bX86(User)?\.([A-Z])", r"RattleCallTable.\2", body))
    for module in modules:
        parent = out
        for part in module.removesuffix(".antt").split("/"):
            to = parent + "/Lib.antt"
            line = f"pub mod {part}\n"
            has = os.path.exists(to) and line in open(to).readlines()
            if not os.path.exists(parent + ".antt") and not has: open(to, "a").write(line)
            parent += "/" + part


def fits_together(tree):
    """Finds, in seconds, files of ours beside a source from over/ that they don't fit: each name that a proof file takes
    from a crate has to be in that crate's sources, and each module has to have a file."""
    sources, wrong = {}, []
    def words(crate):
        if crate not in sources:
            at = f"{tree}/rattle/{CRATES[crate][0]}/src"
            its = [f for f in files(at) if f.endswith((".rt", ".rs"))]
            reached, todo = set(), ["lib.rt"]
            while todo:  # only what `mod` lines lead to, as a file that no line names isn't in the crate
                f = todo.pop()
                if f in reached or f not in its: continue
                reached.add(f)
                folder = "" if f == "lib.rt" else f.rsplit(".", 1)[0] + "/"
                for m in re.findall(r"^\s*(?:pub(?:\([^)]*\))? )?mod (\w+)\s*[;{]", open(f"{at}/{f}").read(), re.M):
                    todo += [f"{folder}{m}.rt", f"{folder}{m}.rs", f"{folder}{m}/mod.rt"]
            text = "\n".join(open(f"{at}/{f}").read() for f in reached)
            sources[crate] = set(re.findall(r"\w+", text))
        return sources[crate]
    for crate, (folder, *_) in CRATES.items():
        if crate in LIBRARY or crate in ("std_lemmas", "goal_lemmas"): continue
        for part in ("specs", "lemmas", "proofs"):
            at = f"{tree}/rattle/{folder}/{part}"
            for f in files(at, ".antt"):
                if crate == "x64_linking" and set(re.findall(r"\w+", f)) & set(WAITS): continue
                text = re.sub(r"--.*", "", open(f"{at}/{f}").read())
                for other, block in re.findall(r"^(?:pub )?from Rattle\.(\w+)\.types(?: \{[^}]*\})? use\s+((?:[^\n]+,\s+)*[^\n]+)", text, re.M):
                    if other not in CRATES or other in LIBRARY: continue
                    for name in re.split(r",\s+", block.strip()):
                        name = name.split(" as ")[0].strip()
                        gone = [w for w in name.split("-") if w not in ("impl", "Type") and re.fullmatch(r"\w+", w) and w not in words(other)]
                        if gone: wrong.append(f"{folder}/{part}/{f}: {other} has no {name}")
                for other, module in re.findall(r"^(?:pub )?(?:from|use) Rattle\.(\w+)\.specs\.([\w.]+)", text, re.M):
                    if other not in CRATES: continue
                    path = module.replace(".", "/")
                    base = f"{tree}/rattle/{CRATES[other][0]}"
                    places = [f"{base}/specs/{path}"] + [f"{base}/lemmas/{path[7:]}"] * path.startswith("Lemmas/")
                    if path != "Lemmas" and not any(os.path.exists(p + ".antt") or os.path.isdir(p) for p in places):
                        wrong.append(f"{folder}/{part}/{f}: there is no {other}.specs.{module}")
    if wrong:
        raise Surprise("over/ and the compiler's files don't fit together. Leave ours out in over/absent, or bring over/ "
                       "up to date:\n  " + "\n  ".join(sorted(set(wrong))))


def libraries():
    text = open(REPO + "/rattle/bazel/BUILD.bazel").read()
    known = dict(re.findall(r'name = "([^"]+)",\s*folder = "([^"]+)"', open(REPO + "/rattle/antt/BUILD.bazel").read()))
    found = []
    for name in LOGIC_SETS:
        block = re.search(r'\n    name = "%s",(.*?)\n\)' % name, text, re.S)[1]
        for label, library in re.findall(r'"//([^"]*)": "([^"]*)"', block):
            folder = "build/call-table" if label == "logic/linux/table" else label
            if label.startswith("antt:"): folder = "antt/" + known[label[5:]]
            found.append((library, folder))
    model = [("X86", "../x86-model/x86/antt/X86"), ("X86User", "../x86-model/x86-user/antt/X86User")]
    # Ours is last, so that an edit to it changes only the last layer.
    all = [(n, f + "/src") for n, f in found + LOGIC] + model + [(n, f + "/src") for n, f in X86_LOGIC + [(layers.MODEL, A + "model")]]
    return all, layers.split(all, len(found))


@functools.cache
def below(crate):
    order = []
    for d in CRATES[crate][1:]:
        for e in below(d) + [d]:
            if e not in order: order.append(e)
    return order


def sources(crate, *folders):
    """The crate's files in these folders, in order, as lay_out links them: from over/ where it has one, and not those in over/absent.
    This needs no tree and no compiler."""
    absent, found = set(open(HERE + "/over/absent").read().split()), {}
    for root in (REPO + "/rattle", HERE + "/over"):
        for folder in folders:
            at = f"{CRATES[crate][0]}/{folder}"
            found |= {f"{at}/{f}": f"{root}/{at}/{f}" for f in files(f"{root}/{at}")}
    return [found[f] for f in sorted(found) if f not in absent]


def is_ours(crate):
    """Whether a file of ours reaches it. The others have the original's theorems about the same sources and logic."""
    own = [*files(HERE + "/over"), *open(HERE + "/over/absent").read().split()]
    return any(CRATES[c][0].startswith(A) or any(f.startswith(CRATES[c][0] + "/") for f in own) for c in below(crate) + [crate])


def has_code(crate):
    """Whether it has functions, or answers about them, which only `theorem` reads."""
    if any(f.endswith(".antt") for f in sources(crate, "proofs")): return True
    return any(f.endswith(".rt") and re.search(r"\bfn \w", open(f).read()) for f in sources(crate, "src"))


def theorems_needed(crates):
    """Those that get `theorem`, which runs `typing` after it: they have code, and a file of ours reaches them. A theorem takes the
    contracts of the crates below as given, so one that is left out here is a hole in what is said of those above."""
    return [c for c in crates if is_ours(c) and has_code(c)]


def words_of(out, crate, step, words, end):
    target = [] if step == "logic" else ["--target", "x86_64-linux"]
    return [step, *target, "--library-crates", ",".join(LIBRARY), "--crate-name", crate, "--output", f"{out}/{end}", *words]


class Proof:
    """The proofs of one tree, with their outputs in one folder."""
    def __init__(self, tree, out):
        self.tree, self.out, self.src = tree, out, tree + "/rattle"
        os.makedirs(out, exist_ok=True)

    def step(self, crate, step, words, end):
        start = time.time()
        code, said = run([RATTLE, *words_of(self.out, crate, step, words, end)], self.src)
        if not code: print(f"  {crate} {step}: {time.time() - start:.0f} s", flush=True)
        return code, said

    def must(self, *step):
        code, said = self.step(*step)
        if code: raise Surprise(f"{step[0]} {step[1]} was refused:\n{said[:60000]}")

    def logic(self, check=None):
        check = check or (lambda layer, words, end: self.must(layer, "logic", ["--threads", THREADS, *words], end))
        lines = []
        for name, folder in libraries()[0]:
            its = sorted(files(f"{self.src}/{folder}", ".antt"), key=str.encode)
            text = b"".join(open(f"{self.src}/{folder}/{f}", "rb").read() + b"\0" for f in its)
            lines.append(f"{name} {hashlib.sha256(struct.pack('<Q', len(text)) + text).hexdigest()} {' '.join(its)}\n")
        layers.check(self.out, *libraries(), lines, check)

    def interfaces(self, crate):
        return [w for d in CRATES[crate][1:] for w in ("--interface", f"{self.out}/{d}.interface",
                                                       "--codegen-interface", f"{self.out}/{d}.codegen-interface")]

    def source(self, crate): return f"{CRATES[crate][0]}/src/lib.rt"

    def interface(self, crate):
        for step in ("interface", "codegen-interface"):
            self.must(crate, step, [*self.interfaces(crate), self.source(crate)], f"{crate}.{step}")

    def antt(self, crate, folder, prefix, only=""):
        at = f"{CRATES[crate][0]}/{folder}"
        words = []
        for f in sorted(files(f"{self.src}/{at}", ".antt")):
            if only and f != only + ".antt" and not f.startswith(only + "/"): continue
            module = f.removeprefix("Lemmas/").split("/")[0].removesuffix(".antt")
            if crate == "x64_linking" and module in WAITS and (folder == "lemmas" or f.startswith("Lemmas/")): continue
            path = f"{at}/{f}"
            if crate == "x64_linking" and folder == "specs" and f == "Lemmas.antt":
                path = self.out + "/x64_linking.Lemmas.antt"
                kept = [l for l in open(f"{self.src}/{at}/{f}") if not (l.startswith("pub mod ") and l.split()[2] in WAITS)]
                open(path, "w").write("".join(kept))
            words += ["--antt", f"{prefix}{f}={path}"]
        return words

    @functools.cache
    def reads_model(self, crate):
        """Whether a file of over/ makes a crate outside our folder import the ARM64 model."""
        at = f"{self.src}/{CRATES[crate][0]}"
        return any(re.search(rf"^(from|use|unfoldable pub from) {layers.MODEL}\.", open(f"{at}/{f}").read(), re.M) for f in files(at, ".antt"))

    def words(self, crate):
        about_arm64 = any(CRATES[c][0].startswith(A) or self.reads_model(c) for c in below(crate) + [crate])
        layer = layers.layer_of(crate, LIBRARY, f"{self.src}/{CRATES[crate][0]}/BUILD.bazel", about_arm64)
        logic = ["--checked-logic", layers.folder(self.out, layer), *layers.words(self.out, layer, *libraries())]
        return ["--threads", THREADS, *logic, *self.interfaces(crate),
                *(w for d in below(crate) for w in ("--contracts", f"{self.out}/{d}.contracts"))]

    def contracts(self, crate):
        return self.step(crate, "contracts", [
            *self.words(crate), *self.antt(crate, "specs", ""), *self.antt(crate, "lemmas", "Lemmas/"),
            *self.antt(crate, "proofs", "../proofs/", "Impls"), "--untracked", self.source(crate)], crate + ".contracts")

    def theorem(self, crate):
        build = f"{self.src}/{CRATES[crate][0]}/BUILD.bazel"
        if re.search(r"\n    (unproved|axioms) = ", open(build).read()): raise Surprise(f"{crate} asks for something unproved")
        self.must(crate, "theorem", [*self.words(crate), "--contracts", f"{self.out}/{crate}.contracts",
                                     *self.antt(crate, "proofs", ""), "--untracked", self.source(crate)], crate + ".theorem")
        self.typing(crate)

    def typing(self, crate):
        """What the theorem assumes: that its MIR has the types it says, and that its statics and thread locals start as described.
        A program's verdict checks that again, but a library gets none. It reads the theorem, and no source or interface."""
        kept, words = [], iter(self.words(crate))
        for flag in words:
            value = next(words)  # each has one
            if flag not in ("--interface", "--codegen-interface"): kept += [flag, value]
        self.must(crate, "typing", [*kept, f"{self.out}/{crate}.theorem"], crate + ".typing")


def only_contracts():
    """The crates below that get no `theorem` here. `contracts` doesn't read their proofs, so it accepts no function.
    Nothing of ours may reach them: only then are the original's theorems about the same sources and logic."""
    ours = [*files(HERE + "/over"), *open(HERE + "/over/absent").read().split()]
    # Folders of crates can lie in each other. This asks for too much then, which is safe.
    changed = {c for c, (folder, *_) in CRATES.items() if folder.startswith(A) or any(f.startswith(folder + "/") for f in ours)}
    rest = [c for c in dict.fromkeys(d for crate in THEOREMS for d in below(crate)) if c not in THEOREMS]
    reached = [c for c in rest if changed & {c, *below(c)}]
    if reached: raise Surprise(f"over/ or arm64/ reaches these, so they need their own line in THEOREMS: {', '.join(reached)}")
    return rest


def prove(proof, only=None):
    """`only` names the crates to prove, in place of all in THEOREMS. Then it's no full check."""
    names = " ".join(open(f"{HERE}/{f}").read() for d in ("theory", "order", "linking", "loading", "witness", "theorems", "darwin") for f in
                     (f"{d}/{g}" for g in files(f"{HERE}/{d}", ".antt")))
    for name in (n for all in THEOREMS.values() for n in all if " " not in n):
        if not re.search(rf"^ *pub {name} :", names, re.M): raise Surprise(f"no {name} in the sources")
    # A theorem that asks for the proof about the processor isn't the result.
    for f in files(HERE + "/theorems", ".antt"):
        if re.search(r"\bFollows\b(?! use (arm64_follows|Chip|Runs, advances, arrives)$)", open(f"{HERE}/theorems/{f}").read(), re.M): raise Surprise(f"theorems/{f} names Follows")
    wanted = [c for c in CRATES if not only or any(c in below(d) + [d] for d in only)]
    found = parts.left_out(proof, CRATES, wanted, THEOREMS)
    if said := parts.differs(found, OUT, not only): raise Surprise(said)
    if said := parts.told(found): print(said, flush=True)
    def contracts(crate):
        code, said = proof.contracts(crate)
        if code: raise Surprise(f"{crate} contracts was refused:\n{said[:60000]}")
    def theorem(crate):
        proof.theorem(crate)
        print(f"{parts.verdict(crate, found)}: {', '.join(THEOREMS[crate])}", flush=True)
        print(f"typing {parts.verdict(crate, found)}: the types and first values in {crate}", flush=True)
    tasks, done = [], []
    for crate in only or THEOREMS:
        for d in below(crate) + [crate]:
            if d in done: continue
            tasks.append((d + " interface", [e + " interface" for e in below(d)], lambda d=d: proof.interface(d)))
            tasks.append((d + " contracts", [d + " interface", *(e + " contracts" for e in below(d))], lambda d=d: contracts(d)))
            done.append(d)
        if crate in THEOREMS: tasks.append((crate + " theorem", [crate + " contracts"], lambda crate=crate: theorem(crate)))
    layers.together(tasks, JOBS)
    return found


ENCODING = "over/" + B + "x86/assembler/specs/Encoding.antt"
# What to change, and the module in the lemmas of decoding, processor or theory that has to refuse it.
WRONG_WORDS = [
    ("SUB for SUBS", "alu_words Sub r = [ three_registers 0xEB000000", "alu_words Sub r = [ three_registers 0xCB000000", "Arithmetic"),
    ("NOP for CFINV after ADDS", "0xAB000000 r r 17, 0xD500401F ]", "0xAB000000 r r 17, 0xD503201F ]", "Arithmetic"),
    ("a return that pops 16 bytes", "pop_word = 0xF8408490", "pop_word = 0xF8410490", "Decoding"),
    ("no barrier after a CASAL that fails", ", 0x54000040, 0xD50339BF ]", " ]", "Atomic"),
    ("a barrier for stores after a CASAL that fails", "0x54000040, 0xD50339BF", "0x54000040, 0xD5033ABF", "Atomic"),
    ("a barrier after a CASAL that stores", "0x54000040, 0xD50339BF", "0x54000041, 0xD50339BF", "Atomic"),
    ("a call that pushes the wrong address", "[ next_word 6, 0x98000091", "[ next_word 5, 0x98000091", "Control"),
    ("the wrong opposite of a condition", "inverted_code AboveOrEqual = 3", "inverted_code AboveOrEqual = 2", "Control"),
    ("a short jump over a branch with the same condition", "[ 0x54000040 + inverted_code c ]", "[ 0x54000040 + condition_code c ]", "Control"),
    ("a short jump one word further than `B` reaches", "ltb ((distance + 4 + 2 ^ 27) % 2 ^ 32) (2 ^ 28)", "ltb ((distance + 4 + 2 ^ 27) % 2 ^ 32) (2 ^ 28 + 4)", "Control"),
    ("a division of 63 steps", "0xD2800810", "0xD28007F0", "Division"),
    ("CSEL with its sources swapped", "[ three_registers 0x9A800000 (number r) (number from) (number r)",
     "[ three_registers 0x9A800000 (number r) (number r) (number from)", "Registers"),
    ("LDURSB for LDURB", "words_of (Load r w a) = access_words 0x38400000", "words_of (Load r w a) = access_words 0x38800000", "Memory"),
    ("LDR for LDAR", "words_of (LoadAcquire r w a) = ordered_words 0x08DFFC00", "words_of (LoadAcquire r w a) = ordered_words 0x39400000", "Ordered"),
    ("STR for STLR", "words_of (StoreRelease w a r) = ordered_words 0x089FFC00", "words_of (StoreRelease w a r) = ordered_words 0x39000000", "Ordered"),
]
# The lemma about lengths names this opcode too. Changed along with it, the refusal comes from the lemma about loads.
ALONG = {"LDURSB for LDURB": [(ENCODING.replace("specs/Encoding", "lemmas/Words"),
                               "few_words (Load r w a) = omega only (few_access 0x38400000",
                               "few_words (Load r w a) = omega only (few_access 0x38800000")]}
# LDUR for LDAR, with everything that names the word changed along. To one thread it does the same, so only `Orders` refuses it.
PLAIN = "words_of (LoadAcquire r w a) = ordered_words 0x08DFFC00", "words_of (LoadAcquire r w a) = ordered_words 0x38400000"
ORDERED = "theory/lemmas/Ordered.antt"
PLAIN_ALONG = [
    ("decoding/lemmas/Decoding.antt", "decode (place_word 0x08DFFC00 w (number r)) ≡ some (richer (load_acquire (log_of w) (number r) 16))",
     "decode (place_word 0x38400000 w (number r)) ≡ some (ldr (size_for w) unscaled (number r) 16 0)"),
    ("theory/lemmas/Follows.antt", "(opcode ≤ 0x08DFFC00)", "(opcode ≤ 0x38400000)"),
    ("theory/lemmas/Follows.antt", "ordered_accesses 0x08DFFC00 w", "ordered_accesses 0x38400000 w"),
    (ORDERED, "ordered_code (LoadAcquire r w _) = place_word 0x08DFFC00", "ordered_code (LoadAcquire r w _) = place_word 0x38400000"),
    (ORDERED, "use Arm64.RicherRuns\n", "use Arm64.Execute\nfrom Arm64.Decode use unscaled\nuse Arm64.RicherRuns\n"
     "use Rattle.arm64_processor.specs.Lemmas.Operands\nfrom Rattle.arm64_decoding.specs.Lemmas.Decoding use size_for\n"
     "from Rattle.arm64_theory.specs.Lemmas.Memory use same_count\n"),
    (ORDERED, "(is_load_acquire w r) refl\n      (may_access rights tt (rw (same_bytes w, address) allowed))",
     "(is_load_acquire w r) refl\n      (may_access rights tt (rw (same_count w, Operands.there now.registers address) allowed))"),
    (ORDERED, "loaded : RicherRuns.load_bytes (2 ^ log_of w) (now.registers.x 16 % 2 ^ 64) now.bytes ≡ value",
     "loaded : Execute.load (Execute.byte_count (size_for w)) (Execute.access_address unscaled 16 0 now.registers) now.bytes ≡ value"),
    (ORDERED, "        rw (same_bytes w, address) (\n          same_load", "        rw (same_count w, Operands.there now.registers address) (\n          Operands.same_load"),
]
ANY_WORD = ("processor/specs/Chip.antt", "\nOrders _ = ⊥", "\nOrders _ = Unit")
ALONG["LDUR for LDAR, where any word may make an atomic access"] = [*PLAIN_ALONG, ANY_WORD]
ALONG["LDUR for LDAR, in all that names it"] = PLAIN_ALONG
WRONG_WORDS += [
    ("LDUR for LDAR, where any word may make an atomic access", *PLAIN, None),
    ("LDUR for LDAR, in all that names it", *PLAIN, "Ordered"),
]
# What the assembler gives when an instruction has no encoding. A byte that nothing refuses would get into a program.
WRITER = "over/" + B + "x86/assembler/src/assembler.rt"
ODD_CODE = ("    Code::new(vec![0; 8], vec![address])", "    let _ = address;\n    Code::new(vec![0], Vec::new())")
FIELDS = "../object/specs/Stubs.antt"
WORD_WITH_STUB = ("suits_stub NearWord = false", "suits_stub NearWord = true")
REFERENCES = "over/" + B + "x86/assembler/specs/Assembler.antt"
FIELD_WITH_STUB = ("field_for _ = NearWord", "field_for _ = Near")
# A word that another thread may be storing, read with LDR.
LINES = "../abi/tables/src/line.rt"
PLAIN_LOAD = ("asm.emit(Instruction::load_shared(to, from))", "asm.emit(Instruction::Mov(to, assembler::Source::Mem(from)))")
EXECUTE = "model/src/Execute.antt"
WRONG_MODEL = [
    ("CFINV does nothing", "set_registers cfinv _ s = record s { c = not s.c }", "set_registers cfinv _ s = record s { c = s.c }", "Arithmetic"),
    ("CSEL swaps its sources", "with_reg d (cond (holds condition s) (reg s n) (reg s m)) s\nset_registers (movz",
     "with_reg d (cond (holds condition s) (reg s m) (reg s n)) s\nset_registers (movz", "Registers"),
    ("a post-index load moves first", "access_address post n _ s = base s n",
     "access_address post n imm9 s = wrap (base s n + signed 9 imm9)", "Control"),
    ("SBFM forgets the sign", "with_reg d (signed (imms + 1) (reg s n)) s", "with_reg d (reg s n % 2 ^ (imms + 1)) s", "Registers"),
    ("SWPAL doesn't store", "set_bytes (swpal size own _ n) s bytes = stored (byte_count size) (base s n) (reg s own) bytes",
     "set_bytes (swpal size own _ n) s bytes = bytes", "Atomic"),
    ("UMULH gives the low half", "with_reg d (reg s n * reg s m / 2 ^ 64) s", "with_reg d (wrap (reg s n * reg s m)) s", "More"),
]

# The same for what no proof here uses yet, so only this Mac refuses it. The last says which of `richer.py`'s kinds has it.
# The runs of compare.py. Those after the fourth are of what Quick writes most, and of the stack pointer.
RUNS_HERE = [(1, []), (2, []), (3, []), (4, ["richer"]), (5, ["richer", "move"]), (6, ["richer", *"sum bitwise constant field extended extract".split()]),
             (7, ["richer", *"lanes lanes lanes whole mix pair order few".split()]), (8, ["richer", *"copy tbz pair move order few".split()]),
             (9, ["richer", *"rare rare sumi extended select bitwise".split()])]
RICHER, RUNS = "model/src/Richer.antt", "model/src/RicherRuns.antt"
WRONG_RICHER = [
    ("an access through SP needs no alignment", "model/src/Execute.antt", "|| eqb (s.sp % 16) 0)", "|| true)", "pair"),
    ("an access through SP needs a multiple of 8", "model/src/Execute.antt", "eqb (s.sp % 16) 0", "eqb (s.sp % 8) 0", "pair"),
    ("every access needs an aligned SP", "model/src/Execute.antt", "(not (uses_stack i) || eqb (s.sp % 16) 0)", "eqb (s.sp % 16) 0", "at"),
    ("TBZ jumps where the bit is set", RUNS, "(cond is_set there (not there))", "(cond is_set (not there) there)", "tbz"),
    ("MVNI doesn't invert", RICHER, "(2 ^ 32 - 1 - (at w 16 3 * 32 + at w 5 5))", "(at w 16 3 * 32 + at w 5 5)", "few"),
    ("SUB from SP adds", RUNS, "let other = cond subtracts (flipped 64 b) b in\n    let carry = cond subtracts 1 0 in", "let other = cond subtracts b b in\n    let carry = cond subtracts 0 0 in", "at"),
    ("CMP writes SP", RUNS, "(with_reg d result s)) (with_base d result s)", "(with_base d result s)) (with_base d result s)", "at"),
    ("a shifted constant isn't shifted", RICHER, "(sum_constant_at (bit w 30) (bit w 29) (at w 10 12 * cond (bit w 22) 4096 1) d n)", "(sum_constant_at (bit w 30) (bit w 29) (at w 10 12) d n)", "at"),
    ("SXTX is SXTW", RUNS, "let count = 8 * 2 ^ (extension % 4) in", "let count = min 32 (8 * 2 ^ (extension % 4)) in", "extended"),
    ("no extension spreads the sign", RUNS, "cond (leb 4 extension) (extended count 64 part) part * 2 ^ amount", "part * 2 ^ amount", "extended"),
    ("LDP swaps its registers", RUNS, "pair_loaded 8 t u (address_of place s) with_reg", "pair_loaded 8 u t (address_of place s) with_reg", "pair"),
    ("STP swaps its registers", RUNS, "(reg s u) (stored 8 (address_of place s) (reg s t) bytes)", "(reg s t) (stored 8 (address_of place s) (reg s u) bytes)", "pair"),
    ("LDP of vectors has eight bytes each", RUNS, "pair_loaded 16 t u", "pair_loaded 8 t u", "pair"),
    ("STP of vectors stores one", RUNS, "stored 16 ((address_of place s + 16) % 2 ^ 64) (vector s u)\n      (stored 16 (address_of place s) (vector s t) bytes)", "stored 16 (address_of place s) (vector s t) bytes", "pair"),
    ("a pair's offset isn't scaled", RICHER, "signed 7 (at w 15 7) * size % 2 ^ 64", "signed 7 (at w 15 7) % 2 ^ 64", "pair"),
    ("a pair's base doesn't move", RUNS, "set_richer (pair false place _ _) _ s = moves_base place s", "set_richer (pair false place _ _) _ s = s", "pair"),
    ("AXFLAG keeps C where V is set", RUNS, "c = s.c && not s.v; v = false }", "c = s.c; v = false }", "few"),
    ("AXFLAG leaves Z", RUNS, "z = s.z || s.v", "z = s.z", "few"),
    ("MOVI of 0 sets a bit", RICHER, "(fill true 0 0 d)", "(fill true 0 1 d)", "few"),
    ("DMB clears the flags", RUNS, "set_richer barrier _ s = s", "set_richer barrier _ s = record s { n = false; z = false; c = false; v = false }", "few"),
    ("FCMEQ keeps the upper half", RUNS, "(paired_floats fcmeq f (one n) (one m)) s", "(paired_floats fcmeq f (one n) (one m) + vector s n / 2 ^ 64 * 2 ^ 64) s", "same"),
]


def changed(tree, file, pairs):
    """Puts a changed copy in the tree, in place of the link."""
    text = open(f"{HERE}/{file}").read()
    for old, new in pairs:
        if text.count(old) != 1: raise Surprise(f"{file} has {text.count(old)} of: {old}")
        text = text.replace(old, new)
    at = f"{tree}/rattle/{file[5:] if file.startswith('over/') else A + file}"
    os.remove(at)
    open(at, "w").write(text)
    return at


# Some variants bring a proof for what the wrong code really does, so that only the claim that it makes false is left to fail. The proof in the repository
# would be refused too, but only since it names what the right code does. Those of the stub and the body are accepted with the right code. The plain load
# has a lemma that its words are others than those that the listing asks for. It has to be accepted, so the function's refusal is the only error.
PROOFS = {
    "a plain load of a shared word": ("../abi/tables/proofs/Answers/Line.antt", [
        ("""pub line-add-bind-requires : goal""",
         """here : Address
here = record { base = Rcx; offset = pos 0 }

length_of_shared : length (encode (load_shared Rax here)) ≡ 8
unfolding encode code_bytes here Rattle.object.specs.Code.little_endian
length_of_shared = refl

length_of_plain : length (encode (Mov Rax (Mem here))) ≡ 4
unfolding encode code_bytes here Rattle.object.specs.Code.little_endian
length_of_plain = refl

a_plain_load_is_another : encode (load_shared Rax here) ≡ encode (Mov Rax (Mem here)) → ⊥
a_plain_load_is_another same =
    let lengths : 8 ≡ 4 = sym length_of_shared ∙ ap length same ∙ length_of_plain in
    absurd (cc only lengths)

pub line-add-bind-requires : goal"""),
        ("""from Rattle.assembler.specs.Lemmas.Appends use appends_nothing
""",
         """from Rattle.assembler.specs.Encoding use code_bytes, encode
from Rattle.assembler.specs.Instructions use Address, Mem, Mov, Rax, Rcx
from Rattle.assembler.specs.Lemmas.Appends use appends_nothing
from Rattle.assembler.specs.Targets use load_shared
from RattleIntegers.Integer use pos
"""),
        ("""from native.List use drop, drop_of_length-le, take
""",
         """from native.List use drop, drop_of_length-le, length, take
"""),
        ('from std.Path use subst,', 'from std.Path use ap, refl, subst,'),
    ]),
    "a stub with a number that is no Word": ("../abi/ffi/adapters/proofs/Answers/Pushed.antt", [
        ("""    let is : known.borrow-extend_from_slice-2.new ≡ start.bytes ++ little_endian 4 known.bits-2.result =
      appended known.extend_from_slice-2.ensures.value ∙ grind_qf only known.to_le_bytes-2.ensures.value in
    let all : AreWords known.borrow-extend_from_slice-2.new =
      subst AreWords (sym is) (one_more before known.bits-2.ensures.is_word) in""",
         """    let is = appended known.extend_from_slice-2.ensures.value ∙ ap (λ more. start.bytes ++ more) known.to_le_bytes-2.ensures.value in
    let all : AreWords known.borrow-extend_from_slice-2.new =
      subst AreWords (sym is) (one_more before known.bits-2.ensures.is_word) in"""),
    ]),
    "a body with its thunk's symbol": ("../codegen/proofs/Answers/Output.antt", [
        ("""output-define_body-returns known = elim known.match-thunk.branch [
  | inl way ↦ grind usual
""",
         """output-define_body-returns known = elim known.match-thunk.branch [
  | inl way ↦ rw way.in-Some.is (adds_less way.define.ensures.value λ _ defined. record { body = defined; label = tt })
"""),
    ]),
}


def with_proof(tree, name):
    """Puts the variant's own proof in the tree, if it has one, and gives what takes it out again."""
    if name not in PROOFS: return lambda: None
    file, pairs = PROOFS[name]
    at = changed(tree, file, pairs)
    def back(): os.remove(at); os.symlink(os.path.realpath(f"{HERE}/{file}"), at)
    return back


def refused_in(said): return set(re.findall(r"--> \S*arm64/(?:decoding|processor|theory|theorems)/lemmas/(\w+)\.antt", said))


def wrong_words(tree, proof):
    keep = OUT + "/wrong"
    shutil.rmtree(keep, ignore_errors=True)
    subprocess.run(["cp", "-cRp" if sys.platform == "darwin" else "-Rp", proof.out, keep], check=True)
    wrong = Proof(tree, keep)
    for name, old, new, module in [("only a comment", "-- ## Instructions\n", "-- ## The instructions\n", None), *WRONG_WORDS]:
        edits = {}
        for file, a, b in [(ENCODING, old, new), *ALONG.get(name, [])]: edits.setdefault(file, []).append((a, b))
        ats = [(changed(tree, file, pairs), file) for file, pairs in edits.items()]
        for crate in ("assembler", "arm64_decoding", "arm64_processor", "arm64_theory"):
            code, said = wrong.contracts(crate)
            if code: break
        for at, file in ats: os.remove(at); os.symlink(f"{HERE}/{file}", at)
        if module is None:
            if code: raise Surprise(f"the control was refused:\n{said[:3000]}")
            print(f"accepted: control, {name}", flush=True)
        elif not code: raise Surprise(f"accepted, but wrong: {name}")
        elif module not in refused_in(said): raise Surprise(f"{name}: refused, but not in {module}:\n{said[:3000]}")
        else: print(f"refused in {module}: {name}", flush=True)
    shutil.rmtree(keep)
    return sum(1 for *_, module in WRONG_WORDS if module)


# Where one form of a constant or a sum ends and the next begins. What the specification and the lemmas say is changed in all three files alike, so that
# only the claim about the numbers at the limit is left to fail. Each has the text that the refusal shows, which is in the processor's lemmas.
FORMS = (ENCODING, ENCODING.replace("specs/Encoding", "lemmas/Words"), "processor/lemmas/Operands.antt")
WRONG_LIMITS = [
    ("ADD with 4096 in its twelve bits", "ltb n 4096", "ltb n 4097"),
    ("SUB with 4096 in its twelve bits", "ltb (2 ^ 64 - 4096) n", "ltb (2 ^ 64 - 4097) n"),
    ("MOVZ alone for 2 ^ 16", "ltb n (2 ^ 16)", "ltb n (2 ^ 16 + 1)"),
    ("MOVZ and one MOVK for 2 ^ 32", "ltb n (2 ^ 32)", "ltb n (2 ^ 32 + 1)"),
    ("MOVN alone for 2 ^ 64 - 2 ^ 16 - 1", "leb (2 ^ 64 - 2 ^ 16) n", "leb (2 ^ 64 - 2 ^ 16 - 1) n"),
    ("MOVN and one MOVK for 2 ^ 64 - 2 ^ 32 - 1", "leb (2 ^ 64 - 2 ^ 32) n", "leb (2 ^ 64 - 2 ^ 32 - 1) n"),
    ("MOVN of the number itself, so not all ones for 2 ^ 64 - 1", "(2 ^ 64 - 1 - n)", "(n)"),
    ("the third part of four is left out, as if it were always zero", "0xF2800000 d n 2", "0xF2800000 d n 1"),
]
# What the lemmas say of the changed form, where that isn't the same text.
LIMITS_ALONG = {
    "ADD with 4096 in its twelve bits": [("lt_of_ltb n 4096", "lt_of_ltb n 4097")],
    "SUB with 4096 in its twelve bits": [("lt_of_ltb (2 ^ 64 - 4096) n", "lt_of_ltb (2 ^ 64 - 4097) n")],
    "MOVZ alone for 2 ^ 16": [("lt_of_ltb n (2 ^ 16)", "lt_of_ltb n (2 ^ 16 + 1)")],
    "MOVZ and one MOVK for 2 ^ 32": [("lt_of_ltb n (2 ^ 32)", "lt_of_ltb n (2 ^ 32 + 1)")],
    "MOVN alone for 2 ^ 64 - 2 ^ 16 - 1": [("le_of_leb (2 ^ 64 - 2 ^ 16) n", "le_of_leb (2 ^ 64 - 2 ^ 16 - 1) n")],
    "MOVN and one MOVK for 2 ^ 64 - 2 ^ 32 - 1": [("le_of_leb (2 ^ 64 - 2 ^ 32) n", "le_of_leb (2 ^ 64 - 2 ^ 32 - 1) n")],
    "the third part of four is left out, as if it were always zero": [("is_movk d n 2", "is_movk d n 1")],
}
# The same limits in the code, which has to write what the specification says.
ENCODER = "over/" + B + "x86/assembler/src/encode.rt"
WRONG_ENCODER = [
    ("only a comment in the encoder", "/// Adds a constant to a register, through", "/// Adds a constant to one register, through", None),
    ("the encoder puts 4096 in ADD's twelve bits", "if n < 4096 {", "if n <= 4096 {", "encode-sum"),
    ("the encoder puts 4096 in SUB's twelve bits", "n > 0xFFFF_FFFF_FFFF_F000", "n >= 0xFFFF_FFFF_FFFF_F000", "encode-sum"),
    ("the encoder takes MOVZ alone for 2 ^ 16", "if n < 1 << 16 {", "if n <= 1 << 16 {", "encode-constant"),
    ("the encoder takes MOVN alone for one number more", "n >= 0xFFFF_FFFF_FFFF_0000", "n >= 0xFFFF_FFFF_FFFE_FFFF", "encode-constant"),
]
# Short jumps don't reach in a function of 128 MiB, which has to be refused so that it is compiled again with long ones.
WRONG_WRITER = [
    ("a function of 128 MiB keeps its short jumps", "self.bytes.len() >= NEAR_LIMIT as usize", "self.bytes.len() > NEAR_LIMIT as usize", "finish"),
    ("a short jump that nobody notes", "self.has_near = self.has_near | is_near_form(op);", "self.has_near = self.has_near;", "jump_as"),
    ("a table's entry in the long form", "self.jump_as(RelativeOp::Jump, label);", "self.jump_as(in_form(self.is_far, RelativeOp::Jump), label);", "jump_entry"),
]


def wrong_limits(tree, proof):
    keep = OUT + "/wrong"
    for name, old, new in WRONG_LIMITS:
        shutil.rmtree(keep, ignore_errors=True)
        subprocess.run(["cp", "-cRp" if sys.platform == "darwin" else "-Rp", proof.out, keep], check=True)
        wrong, ats = Proof(tree, keep), []
        for file in FORMS:
            text = open(f"{HERE}/{file}").read()
            if old not in text and file != FORMS[1]: raise Surprise(f"{file} hasn't: {old}")
            for a, b in [*LIMITS_ALONG.get(name, []), (old, new)]: text = text.replace(a, b)
            at = f"{tree}/rattle/{file[5:] if file.startswith('over/') else A + file}"
            os.remove(at); open(at, "w").write(text); ats.append((at, file))
        try:
            for crate in ("assembler", "arm64_decoding", "arm64_processor"):
                code, said = wrong.contracts(crate)
                if code: break
        finally:
            for at, file in ats: os.remove(at); os.symlink(f"{HERE}/{file}", at)
        if not code: raise Surprise(f"accepted, but wrong: {name}")
        if refused_in(said) != {"Operands"}: raise Surprise(f"{name}: refused, but not only in Operands:\n{said[:3000]}")
        print(f"refused in Operands: {name}", flush=True)
    for file, name, old, new, why in [(ENCODER, *it) for it in WRONG_ENCODER] + [(WRITER, *it) for it in WRONG_WRITER]:
        shutil.rmtree(keep, ignore_errors=True)
        subprocess.run(["cp", "-cRp" if sys.platform == "darwin" else "-Rp", proof.out, keep], check=True)
        wrong, at = Proof(tree, keep), changed(tree, file, [(old, new)])
        try:
            code, said = wrong.contracts("assembler")
            if code: raise Surprise(f"{name}: refused before its functions were read:\n{said[:3000]}")
            try: wrong.theorem("assembler")
            except Surprise as e: said = str(e)
            else: said = ""
        finally: os.remove(at); os.symlink(f"{HERE}/{file}", at)
        if why is None:
            if said: raise Surprise(f"the control was refused:\n{said[:3000]}")
            print(f"accepted: control, {name}", flush=True)
        elif not said: raise Surprise(f"accepted, but wrong: {name}")
        elif set(re.findall(r"\bencode-[a-z_]+" if file == ENCODER else r"\bassembler-impl-Assembler-([a-z_]+)", said)) != {why}: raise Surprise(f"{name}: refused, but not only in {why}:\n{said[:3000]}")
        else: print(f"refused in {why}: {name}", flush=True)
    shutil.rmtree(keep)
    return len(WRONG_LIMITS), sum(1 for *_, why in WRONG_ENCODER + WRONG_WRITER if why)


LINKING = "theorems/lemmas/Linking.antt"
OTHER_CHIP = ("\nmod _ (source", """
from Rattle.assembler.specs.Follows use Chip, Follows
from Prim.Native.Nat use ◌%◌, ◌^◌

abbrev other_chip : Chip
other_chip = record arm64_chip { link = λ registers. registers.x 29 % 2 ^ 64 }

mod _ (source""")
OTHER_FOLLOWS = ("\nmod _ (source", """
other_follows : Follows other_chip
other_follows = arm64_follows

mod _ (source""")
PREMISE = "(region : Region) where"
# What the last crate must not take, each with an edit that only prepares it and has to be accepted.
WRONG_THEOREMS = [
    ("another processor, only named", [OTHER_CHIP], None),
    ("the proof for another processor", [OTHER_CHIP, OTHER_FOLLOWS], "Linking"),
    ("a theorem about another processor", [OTHER_CHIP, ("(processor_of arm64_chip (abi", "(processor_of other_chip (abi")], "Linking"),
    ("a theorem that asks for the proof", [("\nmod _ (source", "\nfrom Rattle.assembler.specs.Follows use Follows\n\nmod _ (source"),
                                           (PREMISE, "(region : Region)\n    (follows : Follows arm64_chip) where")], "Witness"),
    # Several accesses in one instruction.
    ("an atomic access in several pieces", [("    → ¬ Orders i\n    → (action", "    → ¬ ⊥\n    → (action")], "Acting"),
    ("a piece that loads something else than what is there", [("× (n ≡ seen a)\n    pub", "× (n ≡ n)\n    pub")], "Acting"),
    ("a store of which a piece may be missing", [("≡ true → HasWritten log a\n\nsame", "≡ true → stores_to (access_of i s) a ≡ true\n\nsame")], "Acting"),
    ("a load of which a piece may be missing", [("≡ true → HasRead log a\n  pub", "≡ true → loads_from (access_of i s) a ≡ true\n  pub")], "Acting"),
    ("an update that loads nothing", [("seen left = locks (part_of seen address size)", "seen left = locks no_patch")], "AtOnce"),
    ("an STLR that later stores may pass", [("patch = part_of left address size; is_unordered = false })\none_of", "patch = part_of left address size; is_unordered = true })\none_of")], "AtOnce"),
    # Threads in turns are a run of the original's process, and a safe source has no race.
    ("a store that lands where another thread reads plainly, if it is atomic", [("lets_write one a ≡ true → is_update one ≡ true)", "lets_write one a ≡ true → ¬ IsPlain one)")], "InProcess"),
    ("two atomics that are only known to share the byte where they meet", [("      → (b : ℕ) → lets_read (atomic part) b ||", "      → (b : ℕ) → b ≡ a → lets_read (atomic part) b ||")], "InProcess"),
    ("a source that may mix sizes", [("mod _ (never_mixes : ¬ MayMix source) where", "mod _ (never_mixes : source ≡ source) where")], "InProcess"),
    # Pages that a thread gives back.
    ("a thread may still use a page that is gone", [("    pub isnt_stable : (id : ThreadId) → now.stable id address ≡ false", "    pub isnt_stable : (id : ThreadId) → now.stable id address ≡ now.stable id address")], "Landed"),
    ("a page may be given back twice", [("× ((a : ℕ) → in_range (whole_pages part) a ≡ true → ¬ (IsGone host now a))", "× ((a : ℕ) → a ≡ a → ¬ (IsGone host now a))")], "Freed"),
    ("a call that keeps its pages gives them back", [("(removes_pages result (landed.nothing_waits t))", "(keeps_pages result (landed.nothing_waits t))"), ("in_kernel, ready, removes_pages,", "in_kernel, keeps_pages, ready,")], "Freed"),
    ("a mapped page may be the program's own", [("abbrev pub IsApart : Process processor → Type 0\n  IsApart now = (address : ℕ) → now.mapped address || now.leaving address ≡ true", "abbrev pub IsApart : Process processor → Type 0\n  IsApart now = (address : ℕ) → now.mapped address && now.leaving address ≡ true")], "Unmapped"),
    ("the turns free a page that the process keeps", [("abbrev pub asked_for : Registers → Range\nasked_for s = range (s.x 0 % 2 ^ 64) (s.x 1 % 2 ^ 64)", "abbrev pub asked_for : Registers → Range\nasked_for s = range (s.x 0 % 2 ^ 64) (s.x 1 % 2 ^ 32)")], "Asking"),
    ("two threads may give back one page", [("(IsGone host next a × ¬ (IsGone host now a))\n    pub", "(IsGone host next a × (IsGone host now a → IsGone host now a))\n    pub")], "Tabled"),
    # The kernel's table, and the two steps that a call has.
    ("a page's zeros are taken to be there before they are stored", [("left = λ a. in_range (cleared r) a }", "left = λ _. false }"), ("          left_in = λ _ left. left;\n", "          left_in = λ _ left. absurd (false≢true left);\n")], "InProcess"),
    ("a mapping has zeros for one page less than the table gives", [("(cond (eqb word no_pages) 0 (pages_in macos size * 2 ^ 14))\n\nabbrev pub cleared", "(cond (eqb word no_pages) 0 ((pages_in macos size - 1) * 2 ^ 14))\n\nabbrev pub cleared")], "Asking"),
    ("a mapping has zeros for one page more", [("(cond (eqb word no_pages) 0 (pages_in macos size * 2 ^ 14))\n\nabbrev pub cleared", "(cond (eqb word no_pages) 0 ((pages_in macos size + 1) * 2 ^ 14))\n\nabbrev pub cleared")], "Asking"),
    ("a call that unmaps may give half a page", [("× (s.x 1 % 2 ^ 64 % 2 ^ 14 ≡ 0)", "× (s.x 1 % 2 ^ 64 % 2 ^ 13 ≡ 0)")], "Asking"),
    ("the system may stand at a call's second step", [("pub asks_nothing : (s : Registers) → IsSecond (word_at s.pc) → host.kernel.service_at s ≡ none", "pub asks_nothing : (s : Registers) → IsSecond (word_at s.pc) → host.kernel.service_at s ≡ host.kernel.service_at s")], "InProcess"),
    ("a mapping may be refused where the kernel gives a page", [("mapped_result word = cond (eqb word no_pages) (negsuc 0) (pos word)", "mapped_result word = cond (eqb word no_pages) (negsuc 0) (negsuc 0)")], "InProcess"),
    ("a byte may differ for no reason", [("(now.memory.ram a ≡ s.memory a) ⊎ (IsGone host now a ⊎ (2 ^ 65 ≤ a))", "(now.memory.ram a ≡ s.memory a) ⊎ (IsGone host now a ⊎ (2 ^ 46 ≤ a))")], "InProcess"),
    ("a word of the model may ask the system", [("decode (word_at s.pc) ≡ some i\n        → host.kernel.service_at s ≡ none", "decode (word_at s.pc) ≡ none\n        → host.kernel.service_at s ≡ none")], "InProcess"),
    ("the system may give another answer than the run has", [("host.kernel.Resumes asker (result_of s) (returned (next_in_call (s.x 0) s))", "host.kernel.Resumes asker (negsuc 1) (returned (next_in_call (s.x 0) s))")], "InProcess"),
    ("the last call before an access may have any answer", [("    → n ≤ parts.number t ((run", "    → n < parts.number t ((run")], "InProcess"),
    ("a thread may be asleep", [("sleeps_at address (now.tasks id) ≡ false\n", "sleeps_at address (now.tasks id) ≡ sleeps_at address (now.tasks id)\n")], "Landed"),
    ("a call without memory may be any call", [("  pub only_returns : OnlyReturns service\n", "  pub only_returns : service ≡ service\n")], "InProcess"),
    ("a thread may ask the system on its way to a goal", [("→ host.kernel.service_at cpu.registers ≡ none)", "→ host.kernel.service_at cpu.registers ≡ host.kernel.service_at cpu.registers)")], "Moving"),
    ("the processor alone may find other bytes than the process has", [("      → now.tasks t ≡ ready cpu.registers → now.memory.ram ≡ cpu.bytes\n", "      → now.tasks t ≡ ready cpu.registers → now.memory.ram ≡ now.memory.ram\n")], "Moving"),
    ("a wake may wake a thread", [("wakes_some (λ _. false) result", "wakes_some (λ _. true) result"), ("from std.Bool use false, false≢true\n", "from std.Bool use false, false≢true, true\n")], "Others"),
    ("a wait's answer may be another than the run has", [("(pos 0) (returned_from_others s))", "(negsuc 1) (returned_from_others s))")], "InProcess"),
    ("a looser kernel may lack an answer that the first gives", [("host.kernel.Resumes before result after ⊎ Also", "Also before result after ⊎ Also")], "Looser"),
    ("a word of the model may stand outside the image", [("        → decode (word_at address) ≡ some i → ⊥)", "        → decode (word_at address) ≡ some i → i ≡ i)")], "InProcess"),
    ("the pieces needn't reach all of a program's memory", [("(is_wide : table_at macos + table_size macos ≤ parts.limit)", "(is_wide : 2 ^ 46 ≤ parts.limit)")], "InProcess"),
    ("the pieces needn't reach all of the kernel's table", [("(is_wide : table_at macos + table_size macos ≤ parts.limit)", "(is_wide : table_at macos + 1 ≤ parts.limit)")], "InProcess"),
    ("a store may stay in the buffer", [("one_step id landed.goes_on (flushes it [] waits)", "(_, stays)")], "Landed"),
    ("a thread may act while its own stores wait", [("    pub nothing_waits : (id : ThreadId) → now.memory.buffers id ≡ []", "    pub nothing_waits : (id : ThreadId) → now.memory.buffers id ≡ now.memory.buffers id")], "Landed"),
    ("a step's log leaves out its last piece", [("→ AreAll i s found_here (log_of first count h)", "→ AreAll i s found_here (log_of first (count - 1) h)")], "Pieces"),
    ("a piece may have other bytes than the step finds", [("    pub is_found : (k a : ℕ) → first ≤ k → k < parts.first t (suc n) → does_load does_it && has k a ≡ true", "    pub is_found : (k a : ℕ) → first ≤ k → k < parts.first t (suc n) → does_load does_it ≡ true")], "Pieces"),
    ("a safe source that may mix sizes", [("(never_mixes : ¬ MayMix source)\n", "(never_mixes : source ≡ source)\n")], "Safe"),
    ("a source that nothing says is safe", [("(safe : IsSafe source)", "(safe : source ≡ source)")], "Safe"),
]


def wrong_theorems(tree, proof):
    keep = OUT + "/wrong"
    for name, edits, module in WRONG_THEOREMS:
        shutil.rmtree(keep, ignore_errors=True)
        subprocess.run(["cp", "-cRp" if sys.platform == "darwin" else "-Rp", proof.out, keep], check=True)
        file = f"theorems/lemmas/{module}.antt" if module in ("Acting", "Asking", "AtOnce", "Freed", "Granted", "InProcess", "Landed", "Looser", "Moving", "Others", "Pieces", "Safe", "Tabled", "Unmapped") else LINKING
        at = changed(tree, file, edits)
        code, said = Proof(tree, keep).contracts("arm64_theorems")
        os.remove(at); os.symlink(f"{HERE}/{file}", at)
        if module is None:
            if code: raise Surprise(f"the control was refused: {name}:\n{said[:3000]}")
            print(f"accepted: control, {name}", flush=True)
        elif not code: raise Surprise(f"accepted, but wrong: {name}")
        elif module not in refused_in(said): raise Surprise(f"{name}: refused, but not in {module}:\n{said[:3000]}")
        else: print(f"refused in {module}: {name}", flush=True)
    shutil.rmtree(keep)
    return sum(1 for *_, module in WRONG_THEOREMS if module)


# Four encodings that do the same to one thread. Everything that names the word is changed along, and `Orders` lets any word make an atomic
# access, so the baseline's own theorem takes each of them. What the other threads see is another thing, and only `Ordering` and
# `Fenced` say it. Each pair is changed wherever it stands in the file.
FENCED, LISTED, FORMED, ORDERING = "order/lemmas/Fenced.antt", "order/lemmas/Listed.antt", "theorems/lemmas/Formed.antt", "theorems/lemmas/Ordering.antt"
ATOMIC, DECODING = "theory/lemmas/Atomic.antt", "decoding/lemmas/Decoding.antt"
# STUR for STLR, as PLAIN_ALONG is LDUR for LDAR.
PLAIN_STORE = "words_of (StoreRelease w a r) = ordered_words 0x089FFC00", "words_of (StoreRelease w a r) = ordered_words 0x38000000"
STORE_ALONG = [
    (DECODING, "decode (place_word 0x089FFC00 w (number r)) ≡ some (richer (store_release (log_of w) (number r) 16))",
     "decode (place_word 0x38000000 w (number r)) ≡ some (str (size_for w) unscaled (number r) 16 0)"),
    ("theory/lemmas/Follows.antt", "(opcode ≤ 0x08DFFC00)", "(opcode ≤ 0x38000000)"),
    ("theory/lemmas/Follows.antt", "ordered_accesses 0x089FFC00 w", "ordered_accesses 0x38000000 w"),
    (ORDERED, "ordered_code (StoreRelease w _ r) = place_word 0x089FFC00", "ordered_code (StoreRelease w _ r) = place_word 0x38000000"),
    PLAIN_ALONG[4],
    (ORDERED, "(is_store_release w r) refl\n      (may_access rights tt (rw (same_bytes w, address) allowed))",
     "(is_store_release w r) refl\n      (may_access rights tt (rw (same_count w, Operands.there now.registers address) allowed))"),
    (ORDERED, "rw (same_bytes w, address, reads_register r (is_no_hole r) stands, stands.bytes)\n              (same_store",
     "rw (same_count w, Operands.there now.registers address, reads_register r (is_no_hole r) stands, stands.bytes)\n              (Operands.same_store"),
]
# `Formed` and `Ordering` name the word too. The last pair leaves nothing to refuse but the event itself.
ALONG["STUR for STLR, where any word may make an atomic access"] = [*STORE_ALONG, ANY_WORD]
ALONG["STUR for STLR, in all that names it"] = STORE_ALONG
WRONG_WORDS += [
    ("STUR for STLR, where any word may make an atomic access", *PLAIN_STORE, None),
    ("STUR for STLR, in all that names it", *PLAIN_STORE, "Ordered"),
]
def named_along(old, new, kind, code):
    return [(FORMED, old, new), (ORDERING, old, new),
            (ORDERING, "use same_count\n", "use same_count\nfrom Rattle.arm64_processor.specs.Lemmas.Operands use there\n"),
            (ORDERING, f"(is_{code} w r)\n        λ s. ap ({kind} true (s.x 16 % 2 ^ 64)) (same_bytes w))",
             f"(is_{code} w r)\n        λ s. rw (there s refl, same_count w) refl)")]
def respelled(old, new, more): return [(file, old, new) for file in (ENCODING, FORMED, LISTED, FENCED, ATOMIC, DECODING)] + more
def weaker(kind, code): return [(ORDERING, f"ordered_as ({code}) = some (λ s. {kind} true", f"ordered_as ({code}) = some (λ s. {kind} false")]
LOAD_FOR_ACQUIRE = [(ENCODING, *PLAIN), *PLAIN_ALONG, ANY_WORD, *named_along("0x08DFFC00", "0x38400000", "loads", "load_acquire")]
STORE_FOR_RELEASE = [(ENCODING, *PLAIN_STORE), *STORE_ALONG, ANY_WORD, *named_along("0x089FFC00", "0x38000000", "stores", "store_release")]
# Name, edits, the module and the lemmas where it has to be refused. `ORDERS_LOST` are refused as any word may make an atomic access.
ORDERS_LOST = {"not_orders", "atomic_is_ordered"}
WRONG_ORDERS = [
    ("any word may make an atomic access", [ANY_WORD], ORDERS_LOST),
    ("LDUR for LDAR, and the claim is a plain load", LOAD_FOR_ACQUIRE + weaker("loads", "LoadAcquire _ w _"), ORDERS_LOST),
    ("LDUR for LDAR", LOAD_FOR_ACQUIRE, ORDERS_LOST | {"is_ordered"}),
    ("STUR for STLR, and the claim is a plain store", STORE_FOR_RELEASE + weaker("stores", "StoreRelease w _ _"), ORDERS_LOST),
    ("STUR for STLR", STORE_FOR_RELEASE, ORDERS_LOST | {"is_ordered"}),
    ("the barrier after a CASAL that stores, and not after one that fails", respelled("0x54000040", "0x54000041", [
        (DECODING, "≡ some (branch_if 0 2)", "≡ some (branch_if 1 2)"), (ATOMIC, "holds 0 now", "holds 1 now")]), {"encodes", "is_exchange"}),
    ("a NOP for the barrier after a CASAL that fails", respelled("0xD50339BF", "0xD503201F", [
        (DECODING, "≡ some (richer barrier)", "≡ some hint")]), {"leads_to_barrier", "meets_by"}),
]


def refused_lemmas(tree, said):
    """The lemmas that the errors are in. A lemma of a file stands at its edge, or two in if it's in a `mod`, and its helpers further in."""
    found = set()
    for file, line in re.findall(r"^ *--> (\S+\.antt):(\d+):", said, re.M):
        above = open(f"{tree}/rattle/{file}").read().split("\n")[:int(line)]
        found.add(next((m[1] for l in reversed(above) if (m := re.match(r"(?:  )?(?:pub )?(?:abbrev )?([\w'-]+) :(?: |$)", l))), f"{file}:{line}"))
    return found


def wrong_orders(tree, proof):
    keep = OUT + "/wrong"
    shutil.rmtree(keep, ignore_errors=True)
    subprocess.run(["cp", "-cRp" if sys.platform == "darwin" else "-Rp", proof.out, keep], check=True)
    wrong = Proof(tree, keep)
    crates = []  # those that the edits may reach, with what `arm64_order` needs first
    for last in ("arm64_theory", "arm64_order", "arm64_theorems"):
        crates += [c for c in below(last) + [last] if c not in crates and ("assembler" in [c, *below(c)] or c.startswith("arm64_"))]
    for name, pairs, lemmas in WRONG_ORDERS:
        texts, ats = {}, []
        for file, old, new in pairs:
            text = texts.get(file) or open(f"{HERE}/{file}").read()
            if old not in text: raise Surprise(f"{file} has no: {old}")
            texts[file] = text.replace(old, new)
        for file, text in texts.items():
            at = f"{tree}/rattle/{file[5:] if file.startswith('over/') else A + file}"
            os.remove(at); open(at, "w").write(text); ats.append((at, file))
        try:
            for crate in crates:
                code, said = wrong.contracts(crate)
                if code and crate not in ("arm64_order", "arm64_theorems"): raise Surprise(f"{name}: {crate} refused it, so nothing is said of the order:\n{said[:3000]}")
                if code: break
            refused = refused_lemmas(tree, said)
        finally:
            for at, file in ats: os.remove(at); os.symlink(f"{HERE}/{file}", at)
        if not code: raise Surprise(f"accepted, but wrong: {name}")
        if refused != lemmas: raise Surprise(f"{name}: refused in {refused}, and not in {lemmas}:\n{said[:6000]}")
        print(f"refused in {', '.join(sorted(lemmas))}: {name}", flush=True)
        if os.environ.get("KEEP_TEXTS"): open(os.environ["KEEP_TEXTS"], "a").write(f"== {name}\n{said}\n")
    shutil.rmtree(keep)
    return len(WRONG_ORDERS)


def odd_code(tree, proof):
    """Code of one byte has to be refused where it is made, as neither the linker nor the last theorem asks for whole words."""
    keep = OUT + "/wrong"
    shutil.rmtree(keep, ignore_errors=True)
    subprocess.run(["cp", "-cRp" if sys.platform == "darwin" else "-Rp", proof.out, keep], check=True)
    wrong = Proof(tree, keep)
    at = changed(tree, WRITER, [ODD_CODE])
    code, said = wrong.contracts("assembler")
    if code: raise Surprise(f"the code of one byte was refused too early:\n{said[:3000]}")
    try: wrong.theorem("assembler")
    except Surprise as e: said = str(e)
    else: raise Surprise("accepted, but wrong: code of one byte that can be loaded")
    os.remove(at); os.symlink(f"{HERE}/{WRITER}", at)
    refused = set(re.findall(r"assembler-[\w-]*-clause[\w-]*|assembler-not_loadable[\w-]*", said))
    if not refused or any("not_loadable" not in name for name in refused):
        raise Surprise(f"code of one byte: refused, but not only in not_loadable:\n{said[:3000]}")
    print("refused in not_loadable: code of one byte that can be loaded", flush=True)
    shutil.rmtree(keep)


def word_with_stub(tree, proof):
    """A reference from ARM64 code can't go through the linker's x86 stub."""
    keep = OUT + "/wrong"
    shutil.rmtree(keep, ignore_errors=True)
    subprocess.run(["cp", "-cRp" if sys.platform == "darwin" else "-Rp", proof.out, keep], check=True)
    at = changed(tree, FIELDS, [WORD_WITH_STUB])
    code, said = Proof(tree, keep).contracts("object")
    os.remove(at); os.symlink(os.path.realpath(f"{HERE}/{FIELDS}"), at)
    if not code: raise Surprise("accepted, but wrong: a stub for a NearWord")
    if not re.search(r"--> \S*object/lemmas/Stubs\.antt", said): raise Surprise(f"a stub for a NearWord: refused, but not in Stubs:\n{said[:3000]}")
    print("refused in Stubs: a stub for a NearWord", flush=True)
    shutil.rmtree(keep)


def field_with_stub(tree, proof):
    """The generator's references can't have a field that the linker may give an x86 stub."""
    keep = OUT + "/wrong"
    shutil.rmtree(keep, ignore_errors=True)
    subprocess.run(["cp", "-cRp" if sys.platform == "darwin" else "-Rp", proof.out, keep], check=True)
    at = changed(tree, REFERENCES, [FIELD_WITH_STUB])
    code, said = Proof(tree, keep).contracts("assembler")
    os.remove(at); os.symlink(os.path.realpath(f"{HERE}/{REFERENCES}"), at)
    if not code: raise Surprise("accepted, but wrong: a reference that may get a stub")
    if not re.search(r"--> \S*assembler/lemmas/Symbols\.antt", said): raise Surprise(f"a reference that may get a stub: refused, but not in Symbols:\n{said[:3000]}")
    print("refused in Symbols: a reference that may get a stub", flush=True)
    shutil.rmtree(keep)


# What the routines' crates must not do, and what the refusal has to say, which names the claim that it makes false. Each crate promises that its code is made
# of `Word`s, so a word that is none has to be refused where it gets in. The first is a control.
MACOS, START, WORDS, PUSHED = "../runtime/src/macos_arm64.rt", "../runtime/src/macos_arm64/start.rt", "../runtime/words/src/others.rt", "../abi/ffi/adapters/src/pushed.rt"
WRONG_ROUTINES = [
    ("only a comment in the words", "runtime_words", WORDS, "/// `br xn`.", "/// `br xn`, to an address.", None),
    ("a Word that is of no form", "runtime_words", WORDS, "/// `br xn`.",
     "/// No form's.\npub fn odd() -> Word {\n    Word { bits: 1 }\n}\n\n/// `br xn`.", "IsWord 1"),
    ("a routine with a number that is no Word", "runtime", MACOS, "&words.word(index).bits().to_le_bytes()",
     "&(words.word(index).bits() | 1).to_le_bytes()", "bit_or known.bits.result 1"),
    ("a routine that isn't made of words", "runtime", MACOS, 'definitions.push(routine(Runtime::Wake, "_wake", &calling(routines::WAKE), entry));',
     'definitions.push(crate::routine(Runtime::Wake, "_wake", crate::breakpoint()));', "macos_arm64-object-loop-call-init-goal"),
    ("a start that ends in something else", "runtime", MACOS, "asm.append(&code_of(&pushed::tail(), main));",
     "asm.append(&crate::breakpoint());", "macos_arm64-start_code-returns-goal"),
    # The claim is about how many words the frame has. That they keep C's registers isn't said yet: M7.6.
    ("a frame for C without q14 and q15", "runtime", START, "for pair in 0..4u32 {\n        w.put(runtime_words::stp_q(", "for pair in 0..3u32 {\n        w.put(runtime_words::stp_q(",
     "macos_arm64-start-open_c_frame-returns-goal"),
    ("a stub with a number that is no Word", "adapters", PUSHED, "&runtime_words::b(0).bits().to_le_bytes()",
     "&(runtime_words::b(0).bits() % 4 + 1).to_le_bytes()", "but the expected type `AreWords (known.after-match-before.bytes ++ little_endian (natural 4) (known.bits-2.result % 4 + 1))`"),
]


def wrong_routines(tree, proof):
    keep = OUT + "/wrong"
    for name, crate, file, old, new, why in WRONG_ROUTINES:
        shutil.rmtree(keep, ignore_errors=True)
        subprocess.run(["cp", "-cRp" if sys.platform == "darwin" else "-Rp", proof.out, keep], check=True)
        wrong = Proof(tree, keep)
        at, back = changed(tree, file, [(old, new)]), with_proof(tree, name)
        try:
            wrong.interface(crate)
            code, said = wrong.contracts(crate)
            if code: raise Surprise(f"{name}: refused before its functions were read:\n{said[:3000]}")
            try: wrong.theorem(crate)
            except Surprise as e: said = str(e)
            else: said = ""
        finally: os.remove(at); os.symlink(os.path.realpath(f"{HERE}/{file}"), at); back()
        if why is None:
            if said: raise Surprise(f"the control was refused:\n{said[:3000]}")
            print(f"accepted: control, {name}", flush=True)
        elif not said: raise Surprise(f"accepted, but wrong: {name}")
        elif why not in said: raise Surprise(f"{name}: refused, but not for {why}:\n{said[:3000]}")
        else: print(f"refused in the claim `{why}`: {name}", flush=True)
    shutil.rmtree(keep)
    return sum(1 for *_, why in WRONG_ROUTINES if why)


def plain_load(tree, proof):
    """What the tables' functions write is compared with their listings, and those ask for LDAR."""
    keep = OUT + "/wrong"
    shutil.rmtree(keep, ignore_errors=True)
    subprocess.run(["cp", "-cRp" if sys.platform == "darwin" else "-Rp", proof.out, keep], check=True)
    wrong = Proof(tree, keep)
    at, back = changed(tree, LINES, [PLAIN_LOAD]), with_proof(tree, "a plain load of a shared word")
    code, said = wrong.contracts("tables")
    if code: raise Surprise(f"the plain load was refused too early:\n{said[:3000]}")
    try: wrong.theorem("tables")
    except Surprise as e: said = str(e)
    else: raise Surprise("accepted, but wrong: a plain load of a shared word")
    os.remove(at); os.symlink(os.path.realpath(f"{HERE}/{LINES}"), at); back()
    if "line-add-returns" not in said or "found 1 error" not in said: raise Surprise(f"a plain load of a shared word: refused, but not in `add`:\n{said[:3000]}")
    print("refused in `add`: a plain load of a shared word", flush=True)
    shutil.rmtree(keep)


RUNS, PROGRAM = "theorems/specs/Runs.antt", "over/" + B + "codegen/specs/Program.antt"
# What `codegen`'s lemmas must not take. The first is a control.
WRONG_PROGRAMS = [
    ("a comment about whole programs", RUNS, [("-- It is less than x86's", "-- It says less than x86's")], None),
    ("an image of nearly 4 GiB", RUNS, [("use ℕ, ◌≤◌", "use ℕ, ◌+◌, ◌≤◌"), ("image_size objects ≤ MAX_OFFSET", "image_size objects ≤ MAX_OFFSET + MAX_OFFSET")], "Theorem"),
    ("a program that isn't closed, as only the empty one is asked about", PROGRAM,
     [("Closed.IsClosed (program_of limits crates)", "Closed.IsClosed (program_of limits [])")], "Theorem"),
]
# What its functions must not do, the function, and where its contract is refused: at its answer in proofs/, or at the goal
# itself where the original needs no answer. No two are about the same function or answer.
WRONG_CODE = [
    ("a body with its thunk's symbol", "../codegen/src/output.rt", "Some(_) => define(declared, Symbol::Function(id),",
     "Some(_) => define(declared, Symbol::Thunk(id),", "define_body",
     "error: expected type `Defines whole (Function known.args.id) (Code known.args.body)`, but this has type `HasPart (symbol-Symbol-make-Thunk known.args.id"),
    ("pieces that use one copy are said to use none", "../codegen/src/copies/used.rt", "if used.len() > 0 {", "if used.len() > 1 {", "check_none", "codegen/proofs/Answers/Copies/Used.antt"),
    ("a program that starts at main's thunk", "../codegen/src/linked.rt", "Ok(declared.with_symbol(Symbol::Function(main)))",
     "Ok(declared.with_symbol(Symbol::Thunk(main)))", "entry_point", "`linked-entry_point` has goals"),
]


# What is said of macOS's answers, in `arm64_darwin`. Two of the changes are in files of `arm64_theorems`, which has to accept the first.
WRONG_MACOS = [
    ("only a comment in `Chosen`", "darwin/lemmas/Chosen.antt", [("-- SPDX-License-Identifier: Apache-2.0\n", "-- SPDX-License-Identifier: Apache-2.0\n-- .\n")], None),
    ("an import may change X19", "theorems/lemmas/InProcess.antt", [("pub kept : (number : ℕ) → 19 ≤ number", "pub kept : (number : ℕ) → 20 ≤ number")], "Answers"),
    ("the looser kernel may give an answer of another form", "darwin/lemmas/Loosest.antt", [
        ("AtCall service before × Returns service before result after", "AtCall service before × Returns service before (negsuc 5) after"), ("from RattleIntegers.Integer use ℤ", "from RattleIntegers.Integer use negsuc, ℤ")], "Loosest"),
    ("the looser kernel may answer another call so", "darwin/lemmas/Loosest.antt", [
        ("× (s.pc ≡ address_of (symbol_of call)) ×", "× (s.pc ≡ address_of (symbol_of maps_pages)) ×")], "Loosest"),
    ("the second step of a mapping stands at an unmapping", "darwin/lemmas/Chosen.antt", [("to_give (cond (eqb first to_take) to_clear 0)", "to_give (cond (eqb first to_take) to_give 0)")], "Chosen"),
    ("outside the image stands a NOP", "darwin/lemmas/Chosen.antt", [("(word_there a % 2 ^ 32) 0)))\n", "(word_there a % 2 ^ 32) 0xD503201F)))\n")], "Chosen"),
    ("the import's stand-in is an ordinary word", "darwin/lemmas/Chosen.antt", [
        ("      cond (is_unmap a) to_spoil", "      cond (is_unmap a) 0xD503201F"), ("unmaps_here : chosen a ≡ to_spoil", "unmaps_here : chosen a ≡ 0xD503201F")], "Chosen"),
]


def wrong_macos(tree, proof):
    keep = OUT + "/wrong"
    for name, file, edits, module in WRONG_MACOS:
        shutil.rmtree(keep, ignore_errors=True)
        subprocess.run(["cp", "-cRp" if sys.platform == "darwin" else "-Rp", proof.out, keep], check=True)
        at, wrong = changed(tree, file, edits), Proof(tree, keep)
        code, said = wrong.contracts("arm64_theorems") if file.startswith("theorems/") else (0, "")
        if code: raise Surprise(f"{name}: refused before `arm64_darwin`:\n{said[:3000]}")
        code, said = wrong.contracts("arm64_darwin")
        os.remove(at); os.symlink(f"{HERE}/{file}", at)
        if module is None:
            if code: raise Surprise(f"the control was refused:\n{said[:3000]}")
            print(f"accepted: control, {name}", flush=True)
        elif not code: raise Surprise(f"accepted, but wrong: {name}")
        elif not re.search(rf"--> \S*arm64/darwin/lemmas/{module}\.antt", said): raise Surprise(f"{name}: refused, but not in {module}:\n{said[:3000]}")
        else: print(f"refused in {module}: {name}", flush=True)
    shutil.rmtree(keep)
    return sum(1 for *_, module in WRONG_MACOS if module)


def wrong_programs(tree, proof):
    keep = OUT + "/wrong"
    def fresh():
        shutil.rmtree(keep, ignore_errors=True)
        subprocess.run(["cp", "-cRp" if sys.platform == "darwin" else "-Rp", proof.out, keep], check=True)
        return Proof(tree, keep)
    def back(at, file): os.remove(at); os.symlink(os.path.realpath(f"{HERE}/{file}"), at)
    for name, file, edits, module in WRONG_PROGRAMS:
        wrong = fresh()
        text = open(f"{HERE}/{file}").read()
        at = f"{tree}/rattle/{file[5:] if file.startswith('over/') else A + file}"
        for old, new in edits:
            if old not in text: raise Surprise(f"{file} has no: {old}")
            text = text.replace(old, new)
        os.remove(at); open(at, "w").write(text)
        code, said = wrong.contracts("arm64_theorems") if file == RUNS else (0, "")
        if code: raise Surprise(f"{name}: refused before `codegen`:\n{said[:3000]}")
        code, said = wrong.contracts("codegen")
        back(at, file)
        if module is None:
            if code: raise Surprise(f"the control was refused:\n{said[:3000]}")
            print(f"accepted: control, {name}", flush=True)
        elif not code: raise Surprise(f"accepted, but wrong: {name}")
        elif not re.search(rf"--> \S*codegen/lemmas/{module}\.antt", said): raise Surprise(f"{name}: refused, but not in {module}:\n{said[:3000]}")
        else: print(f"refused in {module}: {name}\n    {said.strip().splitlines()[0][:300]}", flush=True)
    wrong = fresh()
    ats = [(changed(tree, file, [(old, new)]), file) for _, file, old, new, *_ in WRONG_CODE]
    proofs = [with_proof(tree, name) for name, *_ in WRONG_CODE]
    code, said = wrong.contracts("codegen")
    if code: raise Surprise(f"the wrong code was refused too early:\n{said[:3000]}")
    try: wrong.theorem("codegen")
    except Surprise as e: said = str(e)
    else: raise Surprise("accepted, but wrong: " + ", ".join(name for name, *_ in WRONG_CODE))
    for at, file in ats: back(at, file)
    for own in proofs: own()
    if said.count("\nerror: ") != len(WRONG_CODE): raise Surprise(f"the wrong code has another number of errors:\n{said[:6000]}")
    for name, *_, function, claim in WRONG_CODE:
        if claim not in said: raise Surprise(f"{name}: not refused in {claim}:\n{said[:6000]}")
        print(f"refused in the contract of {function}: {name}", flush=True)
    shutil.rmtree(keep)
    return sum(1 for *_, module in WRONG_PROGRAMS if module) + len(WRONG_CODE)


# A thread local of the source starts as zero. The theorem takes what is said of it here as given.
FIRST_VALUE = {
    "BUILD.bazel": "",
    "src/lib.rt": "#[thread_local] static COUNT: u8;\n",
    "proofs/Invariants.antt": """from RattleDescriptions.ThreadLocal use ThreadLocalItem
from RattleIntegers.Integer use pos
from RattleLanguage.Syntax use Ty, u8
from RattleLanguage.Value use Value
from RattleOwnership.Builtin use Scalar
from RattleOwnership.Model use number

abbrev pub COUNT {𝓁} : ThreadLocalItem {𝓁}
COUNT = record { type = λ _. Scalar (Ty.int u8); model = number 0; value = λ _. Value.int u8 (pos 0) }
"""}


def first_value(tree, proof):
    """A wrong description of how a thread local starts: `theorem` accepts it, so only `typing` can refuse it."""
    keep, crate, folder = OUT + "/wrong", "first_value", A + "first_value"
    shutil.rmtree(keep, ignore_errors=True)
    subprocess.run(["cp", "-cRp" if sys.platform == "darwin" else "-Rp", proof.out, keep], check=True)
    wrong = Proof(tree, keep)
    CRATES[crate] = [folder, "core"]
    try:
        for value in (0, 1):
            for name, text in FIRST_VALUE.items():
                at = f"{tree}/rattle/{folder}/{name}"
                os.makedirs(os.path.dirname(at), exist_ok=True)
                open(at, "w").write(text.replace("pos 0", f"pos {value}"))
            code, said = wrong.contracts(crate)
            if code: raise Surprise(f"the thread local that starts as {value} was refused too early:\n{said[:3000]}")
            try: wrong.theorem(crate)
            except Surprise as e: said = str(e)
            else: said = ""
            if value == 0:
                if said: raise Surprise(f"the control was refused: {said[:3000]}")
                print("accepted: control, a thread local's first value", flush=True)
            elif not said: raise Surprise("accepted, but wrong: a thread local's first value")
            elif not said.startswith(f"{crate} typing was refused") or not re.search("COUNT.*type and first value", said):
                raise Surprise(f"a thread local's first value: refused, but not by `typing` for that:\n{said[:3000]}")
            else: print("refused in typing: a thread local's first value", flush=True)
    finally:
        del CRATES[crate]
        shutil.rmtree(f"{tree}/rattle/{folder}", ignore_errors=True)
    shutil.rmtree(keep)


def compare(model, seed, count, *more):
    r = subprocess.run([sys.executable, "-B", model + "/tests/compare.py", ANTT, str(count), *more], capture_output=True, text=True,
                       env={**os.environ, "SEED": str(seed)})
    agree = re.search(r"^(\d+) of (\d+) cases agree", r.stdout, re.M)
    if not agree: raise Surprise("no comparison: " + (r.stdout + r.stderr)[-3000:])
    return int(agree[1]), r


def hardware(count=1500):
    """The model against this Mac. compare.py finds the logic from its own place in the tree, so it runs in the real one."""
    total = 0
    for seed, more in RUNS_HERE:
        agree, r = compare(HERE + "/model", seed, count, *more)
        if r.returncode or agree != count: raise Surprise(f"the model differs from this Mac:\n{r.stdout[:3000]}")
        total += agree
    print(f"the model agrees with this Mac in {total} of {total} cases", flush=True)
    return total


def wrong_model(slow):
    """Each error by itself against this Mac, and with `slow` all of them against the proofs."""
    tree = OUT + "/wrong-tree"
    for name, old, new, _ in WRONG_MODEL:
        lay_model(tree)
        changed(tree, EXECUTE, [(old, new)])
        agree, r = compare(f"{tree}/rattle/{A}model", 1, 1500)
        if not r.returncode or agree == 1500: raise Surprise(f"this Mac didn't show: {name}")
        print(f"refused by this Mac in {1500 - agree} of 1500 cases: {name}", flush=True)
    for name, file, old, new, kind in WRONG_RICHER:
        lay_model(tree)
        changed(tree, file, [(old, new)])
        # A model that AnTT refuses by itself would show nothing.
        r = subprocess.run([ANTT, "check", "-j", "1", f"{tree}/rattle/{A}model"], capture_output=True, text=True)
        if r.returncode: raise Surprise(f"no model: {name}\n{(r.stdout + r.stderr)[-2000:]}")
        agree, r = compare(f"{tree}/rattle/{A}model", 1, 300, "richer", kind)
        if not r.returncode or agree == 300: raise Surprise(f"this Mac didn't show: {name}")
        print(f"refused by this Mac in {300 - agree} of 300 cases: {name}", flush=True)
    shutil.rmtree(tree)
    if slow:
        lay_out(tree)
        changed(tree, EXECUTE, [(old, new) for _, old, new, _ in WRONG_MODEL])
        proof = Proof(tree, OUT + "/wrong")
        proof.logic()
        for crate in below("arm64_theory") + ["arm64_theory"]:
            proof.interface(crate)
            code, said = proof.contracts(crate)
            if code and crate != "arm64_theory": raise Surprise(f"{crate} was refused:\n{said[:3000]}")
        missing = {m for *_, m in WRONG_MODEL} - refused_in(said) if code else {"all"}
        if missing: raise Surprise(f"the wrong model wasn't refused in {missing}")
        print(f"refused by the proofs: all {len(WRONG_MODEL)}, in {', '.join(sorted(refused_in(said)))}", flush=True)
        shutil.rmtree(tree); shutil.rmtree(OUT + "/wrong")
    return len(WRONG_MODEL) + len(WRONG_RICHER)


def lay_model(tree):
    """Only what compare.py reads: the model as a copy, with links to the libraries."""
    shutil.rmtree(tree, ignore_errors=True)
    os.makedirs(f"{tree}/rattle/{A}")
    shutil.copytree(HERE + "/model", f"{tree}/rattle/{A}model")
    os.symlink(REPO + "/antt", tree + "/antt"); os.symlink(REPO + "/rattle/logic", tree + "/rattle/logic")


def wrong_order():
    """The list in order/'s own script."""
    spec = importlib.util.spec_from_file_location("order_check", HERE + "/order/tests/check.py")
    its = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(its)
    return its.WRONG


WRONG_ORDER = wrong_order()


def order(tree=None, proof=None):
    """The wrong variants of order/, and its litmus tests on this Mac. AnTT alone checks them, so they need neither the tree nor its proofs."""
    r = subprocess.run([sys.executable, "-B", HERE + "/order/tests/check.py"], capture_output=True, text=True, env={**os.environ, "ANTT": ANTT})
    if r.returncode: raise Surprise("order/: " + (r.stdout + r.stderr)[-3000:])
    print(r.stdout, end="", flush=True)
    return r.stdout.count("\nrefused in ")


def main():
    slow = sys.argv[2:] == ["--slow"]
    rest = only_contracts()
    os.makedirs(OUT, exist_ok=True)
    tree = OUT + "/tree"
    for old in ("proved", "wrong", "wrong-tree"): shutil.rmtree(f"{OUT}/{old}", ignore_errors=True)  # no cache
    lay_out(tree)
    fits_together(tree)
    proof = Proof(tree, OUT + "/proved")
    proof.logic()
    found = prove(proof)
    words = wrong_words(tree, proof)
    limits, in_code = wrong_limits(tree, proof)
    theorems = wrong_theorems(tree, proof)
    orders = wrong_orders(tree, proof)
    odd_code(tree, proof)
    word_with_stub(tree, proof)
    field_with_stub(tree, proof)
    plain_load(tree, proof)
    programs = wrong_programs(tree, proof)
    routines = wrong_routines(tree, proof)
    macos = wrong_macos(tree, proof)
    first_value(tree, proof)
    variants = order()
    cases = hardware() if sys.platform == "darwin" else 0
    model = wrong_model(slow) if sys.platform == "darwin" else 0
    in_part = [f"{c} ({count - len(gone)} of {count} modules)" for c, (count, gone) in found.items() if gone]
    print(f"{len(THEOREMS)} of {len(found)} crates have their theorems accepted here, and then their types and first values, with no axiom and nothing marked unproved in them. "
          f"Accepted in part: {', '.join(in_part) or 'none'}. "
          f"{words} wrong encodings, {limits} wrong limits of a form and {in_code} in the encoder, {theorems} wrong last theorems, {orders} that only other threads could tell, {variants} wrong variants of order/, {macos} of what is said of macOS's answers, code of one byte, a stub for a NearWord, a reference that may get a stub, a plain load of a shared word, {routines} routines that aren't made of words, a thread local's wrong first value, {programs} wrong programs and {model} wrong models are refused, "
          f"{'by the proofs too' if slow else 'by this Mac only: --slow asks the proofs'}. {cases} cases agree with this processor.\n"
          f"The {len(rest)} other crates below have only their contracts checked here: {', '.join(rest)}. Nothing of ours reaches them. "
          "Their theorems aren't checked by this script: targets.py checks the library's, and the x86 build's own `theorem` steps the others'. "
          "Those of core, alloc and std leave out the modules that their BUILD.bazel lists as unproved.\n"
          "All of it is about the sources as for x86_64-linux.")


if __name__ == "__main__":
    try: main()
    except Surprise as e: sys.exit(f"FAILED: {e}")
