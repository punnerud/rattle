#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""prove.py OUT: proves the arm64 baseline's theorems, and sees wrong variants refused.

It is written after roscopeco/rattle's prove.py and layer.py (see README.md). It takes $RATTLE, the compiler,
and $ANTT, and writes only in OUT, whose disk needs 5 GB. It lays out the tree in OUT/tree as links, with `over/` in front of the
compiler's own files, so that nothing in the repository changes."""
import importlib.util, functools, hashlib, os, re, shutil, struct, subprocess, sys, time
import layers, parts, raw_code, refused, variants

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
arm64_leaving {A}leaving core goal_lemmas std
arm64_theory {A}theory core os access heap global alloc std std_lemmas goal_lemmas limits base object assembler arm64_decoding arm64_processor arm64_leaving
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
linux {B}refinement/linux core std
runtime_theory {B}runtime/theory core linux x64_refinement link object runtime assembler base std
x64_linking {B}codegen/common/linking core layout tables table_linking table_listings x64_refinement x64_backend o3_interface link object runtime runtime_theory assembler base mir std
arm64_loading {A}loading core layout tables table_linking table_listings x64_refinement x64_backend o3_interface x64_linking runtime runtime_theory object assembler arm64_processor link base mir std
arm64_witness {A}witness core layout tables table_linking table_listings x64_refinement x64_backend o3_interface x64_linking runtime runtime_theory object assembler arm64_processor link base mir std
arm64_theorems {A}theorems core layout tables table_linking table_listings x64_refinement x64_backend o3_interface x64_linking runtime runtime_theory object assembler arm64_processor arm64_theory arm64_decoding arm64_order link arm64_loading base mir std
macho_image {B}macho/image core link object base goal_lemmas pool std
machine {B}x86/machine core std_lemmas std
ids {B}codegen/optimizing/ir/ids core machine goal_lemmas std_lemmas std
wide_limits compiler/limits/optimizing core goal_lemmas std
mid {B}codegen/optimizing/ir/mid core ids wide_run machine goal_lemmas std_lemmas wide_limits std
o3_graph {B}codegen/common/graph core layout recipes x64_refinement x64_backend o3_interface ids mid wide_run object machine base goal_lemmas mir std
codegen {B}codegen core hosted layout tables table_linking recipes x64_refinement x64_backend o3_graph o3_interface x64_linking link object linux runtime runtime_theory assembler base encoding goal_lemmas std_lemmas limits mir pool parallel std arm64_processor arm64_theory arm64_loading arm64_witness arm64_theorems
mir_library {B}bodies core foreign layout codegen object base memo encoding goal_lemmas std_lemmas limits mir pool std
evidence {B}passes/common/evidence core goal_lemmas std
lanes {B}build/lanes core layout recipes mir_library codegen x64_backend object evidence base goal_lemmas limits mir pool parallel std
mac_objects {B}build/mac core codegen x64_linking lanes object runtime base goal_lemmas limits pool std
arm64_darwin {A}darwin core layout tables table_linking table_listings x64_refinement x64_backend o3_interface x64_linking runtime runtime_words arm64_runtime_words linux runtime_theory object assembler arm64_processor arm64_theory link macho_image arm64_loading arm64_witness arm64_order arm64_theorems mac_objects base mir std
""".split("\n"):
    if line: CRATES[line.split()[0]] = line.split()[1:]

# What each crate below is proved for, in this order. The names are looked for in its sources.
THEOREMS = {
    "arm64_decoding": ["the words are decoded as specified"],
    "runtime_words": ["the functions give the specified words"],
    "arm64_runtime_words": ["the runtime's words are decoded as specified"],
    "arm64_order": ["words_in_turns"],
    "arm64_leaving": ["the check of finished code finds each word that isn't by the rule"],
    "arm64_theory": ["arm64_follows", "baseline_leaves_high", "filled_low", "relocated_low"],
    "assembler": ["the assembler writes the specified bytes"],
    "runtime": ["the runtime's functions write the specified routines"],
    "layout": ["its functions meet their contracts"],
    "object": ["its functions meet their contracts"],
    "link": ["its functions meet their contracts"],
    "table_listings": ["its functions meet their contracts"],
    "table_linking": ["its lemmas and proofs"],
    "recipes": ["the recipes' functions write the specified code"],
    "tables": ["the tables' functions write the specified routines"],
    "x64_refinement": ["its lemmas and proofs"],
    "x64_backend": ["the baseline generator's functions write the specified code"],
    "o3_interface": ["its lemmas and proofs"],
    "arm64_processor": ["its lemmas and proofs"],
    "x64_linking": ["its proofs, without the modules in left_out.tsv"],
    "runtime_theory": ["its proofs, without the modules in left_out.tsv"],
    "arm64_loading": ["can_be_started"],
    "arm64_witness": ["its lemmas and proofs"],
    "arm64_theorems": ["arm64_implements", "linked_implements", "never_race_in_turns", "runs_in_turns", "by_baseline", "by_optimizers", "atomics_on_each_thread"],
    "adapters": ["its functions meet their contracts"],
    "hosted": ["its functions meet their contracts"],
    "o3_graph": ["its functions meet their contracts"],
    "codegen": ["whole programs have code that does what their MIR says"],
    "macho_image": ["the writer makes a file that is linked"],
    "arm64_darwin": ["does_wait", "does_wake", "runs_unmap", "runs_unmap_nothing", "stays_inside", "leaves_none", "freed_is_inside", "does_unmap", "does_kept_unmap", "follows_if_kept", "does_kept_wait", "does_kept_wake", "parses", "linked_image", "begins", "ends_at_exit", "a_whole_program", "sum_ends_with_55", "threaded_program_follows", "threaded_program_runs", "threaded_ends_with_42", "program_follows", "stack_is_given", "table_program_follows", "table_program_runs", "saying_program_follows", "saying_program_runs", "hearing_program_follows", "hearing_program_runs", "panics_is_outside", "a_host", "add_checked_implements", "does_kept_spawn", "has_spawn", "unmaps_no_stack", "runs_apart", "may_give_the_stack", "hold_together", "starts_one", "runs_beside_it", "handed_program_follows", "handed_program_runs", "adapter_runs", "asking_program_follows", "asking_program_runs", "copying_is_not_covered", "still_darwin", "never_race_on_macos", "is_image", "asks", "starting", "on_main_step", "no_other_step", "keeps_measures", "keeps_a_page", "moves_nothing", "keeps_darwin", "takes", "measures_strings", "copies_strings", "records_bounds", "main_begins_ending", "ends_with", "loads_main", "swaps_and_goes", "raises", "near_moves", "sized_keeps", "yields_keeps", "picks_sizes", "moves_only", "moves_make_room", "gives_back", "compares_names", "finds_setting", "reads_digits", "reads_setting", "given_entered", "closed_entered", "sizes_it", "guards_it", "fails_it", "looks", "settles_it", "maps_stack", "silent_adds_none", "isn't_barrier", "every_function_is_named", "words_agree", "has_named", "source_theorem", "handed_starts", "does_listed", "does_named_read", "does_named_write", "does_named_exit", "does_covered_row", "six_words", "runs_ending", "named_program_follows", "keeps_by_check", "has_named_stubs", "does_report", "runs_report", "macos_ignore_trace", "report_agrees", "report_refers", "report_code", "has_report", "by_name_refers", "by_name_code", "witness_keeps", "start_runs", "main_follows", "every_run_from_dyld", "fair_runs_from_main"],
}

# Crates of the original whose files about x86 or its Linux are left out here, with every file that needs one of
# them and the lines that name them. A theorem that needed one would be refused: the module isn't there.
# The modules named here are left out too. `Bridge` runs the small machine on a chip, which over/'s `Follows` says in
# another way. `Stubs` is about the linker's x86 code for a far call, and over/absent has the lemma that it needs.
# `linux` keeps what is about the table of calls, and not what is about an x86 process.
PARTLY = {"linux": set(), "runtime_theory": {"Lemmas.Bridge"}, "x64_linking": {"Lemmas.Stubs"}}

# The logic's libraries: the folders of //bazel's own lists, and then the backend's.
LOGIC_SETS = ("compiler_logic", "stated_logic", "logic", "linux_logic")
LOGIC = [("RattleDarwin", "logic/darwin"), ("RattleMacos", "logic/macos/calls"), ("RattleScripts", "build/scripts"), ("RattleBehavior", B + "refinement/behavior"), ("RattleInstances", B + "refinement/instances"),
         ("RattleFunction", B + "refinement/function"), ("RattleThreads", B + "refinement/threads"),
         ("RattleUsable", B + "abi/layout/usable"), ("RattleTables", B + "abi/tables/model"),
         ("RattleTableRuntime", B + "abi/tables/runtime"), ("RattleTableAssembly", B + "abi/tables/assembly"),
         ("RattleTableCache", B + "abi/tables/cache"), ("RattleLists", "compiler/base/lists"),
         ("RattleLemmas", "compiler/lemmas"), ("RattleBehaviorTests", B + "refinement/behavior/tests")]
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


def left_out(tree, crate):
    """The modules of a crate in PARTLY that name a crate which isn't in CRATES or a module that is left out, and those
    that need them."""
    if crate not in PARTLY: return set()
    names, needs, elsewhere = {}, {}, {}
    for part, prefix in (("specs", ""), ("lemmas", "Lemmas/")):
        at = f"{tree}/rattle/{CRATES[crate][0]}/{part}"
        for f in files(at, ".antt"):
            module = (prefix + f).removesuffix(".antt").replace("/", ".")
            used = re.findall(r"^\s*(?:pub )?(?:from|use) Rattle\.(\w+)(?:\.specs\.([\w.]+))?", open(f"{at}/{f}").read(), re.M)
            names[module] = {c for c, _ in used}
            needs[module] = {m for c, m in used if c == crate}
            elsewhere[module] = set(used)
    out = PARTLY[crate] | {m for m in names if names[m] - set(CRATES)}
    for other in PARTLY.keys() & below(crate):
        gone = left_out(tree, other)
        out |= {m for m in names if elsewhere[m] & {(other, g) for g in gone}}
    while more := {m for m in names if m not in out and needs[m] & out}: out |= more
    return out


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
        without = left_out(tree, crate)
        for part in ("specs", "lemmas", "proofs"):
            at = f"{tree}/rattle/{folder}/{part}"
            for f in files(at, ".antt"):
                if ("Lemmas." * (part == "lemmas") + f.removesuffix(".antt").replace("/", ".")) in without: continue
                if part == "proofs" and without: continue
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
    target = ["--target", "x86_64-linux"]  # the logic step too, since the list of libraries is the target's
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
        if code: raise Surprise(f"{step[0]} {step[1]} was refused:\n{said[:1000000]}")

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
        words, without = [], left_out(self.tree, crate)
        every = {("Lemmas/" * (part == "lemmas") + f).removesuffix(".antt").replace("/", ".")
                 for part in ("specs", "lemmas") for f in files(f"{self.src}/{CRATES[crate][0]}/{part}", ".antt")}
        def stays(module): return module not in without or any(m.startswith(module + ".") and m not in without for m in every)
        for f in sorted(files(f"{self.src}/{at}", ".antt")):
            if only and f != only + ".antt" and not f.startswith(only + "/"): continue
            module = ("Lemmas/" * (folder == "lemmas") + f).removesuffix(".antt").replace("/", ".")
            path = f"{at}/{f}"
            text = open(f"{self.src}/{path}").read()
            # A module that is left out keeps the lines that name those of its own which stay.
            inside = "" if module == "Lib" else module + "."
            stay = [m for m in re.findall(r"^pub mod (\w+)\n", text, re.M) if stays(inside + m)]
            if folder == "proofs": kept = text
            elif module in without: kept = "".join(f"pub mod {m}\n" for m in stay)
            else: kept = re.sub(r"^pub mod (\w+)\n", lambda m: m[0] if m[1] in stay else "", text, flags=re.M)
            if folder != "proofs" and module in without and not stay: continue
            if kept != text:
                path = f"{self.out}/{crate}.{module}.antt"
                open(path, "w").write(kept)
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


# The uses of a module called Follows that a theorem's file may have. `Allows` and `Chip` of the assembler's say what rights allow and what
# a processor is, and are let through from that module only.
FOLLOWS_USED = r"(?! use (arm64_follows|Chip|Runs, advances, arrives)$)(?!(?<=assembler\.specs\.Follows) use Allows, Chip$)"


def names_follows(text):
    """Whether a theorem's file asks for the proof about the processor."""
    return bool(re.search(r"\bFollows\b" + FOLLOWS_USED, text, re.M))


def prove(proof, only=None):
    """`only` names the crates to prove, in place of all in THEOREMS. Then it's no full check."""
    names = " ".join(open(f"{HERE}/{f}").read() for d in ("theory", "order", "loading", "witness", "theorems", "darwin") for f in
                     (f"{d}/{g}" for g in files(f"{HERE}/{d}", ".antt")))
    for name in (n for all in THEOREMS.values() for n in all if " " not in n):
        if not re.search(rf"^ *pub {name} :", names, re.M): raise Surprise(f"no {name} in the sources")
    # A theorem that asks for the proof about the processor isn't the result.
    for f in files(HERE + "/theorems", ".antt"):
        if names_follows(open(f"{HERE}/theorems/{f}").read()): raise Surprise(f"theorems/{f} names Follows")
    wanted = [c for c in CRATES if not only or any(c in below(d) + [d] for d in only)]
    found = parts.left_out(proof, CRATES, wanted, THEOREMS)
    if said := parts.differs(found, OUT, not only): raise Surprise(said)
    if said := parts.told(found): print(said, flush=True)
    def contracts(crate):
        code, said = proof.contracts(crate)
        if code: raise Surprise(f"{crate} contracts was refused:\n{said[:1000000]}")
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
    ("a return that pops 16 bytes", "pop_word = 0xF8408490", "pop_word = 0xF8410490", "Decoding"),
    ("the wrong opposite of a condition", "inverted_code AboveOrEqual = 3", "inverted_code AboveOrEqual = 2", "Control"),
    ("a short jump one word further than `B` reaches", "ltb ((distance + 4 + 2 ^ 27) % 2 ^ 32) (2 ^ 28)", "ltb ((distance + 4 + 2 ^ 27) % 2 ^ 32) (2 ^ 28 + 4)", "Control"),
]
# What the assembler gives when an instruction has no encoding. A byte that nothing refuses would get into a program.
WRITER = "over/" + B + "x86/assembler/src/assembler.rt"
ODD_CODE = ("    Code::new(vec![0; 8], vec![address])", "    let _ = address;\n    Code::new(vec![0], Vec::new())")
FIELDS = "../object/specs/Stubs.antt"
WORD_WITH_STUB = ("suits_stub NearWord = false", "suits_stub NearWord = true")
REFERENCES = "over/" + B + "x86/assembler/specs/Assembler.antt"
FIELD_WITH_STUB = ("field_for _ = NearWord", "field_for _ = Near")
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
# The lemma of that module that says what the instruction does, which has to refuse it. The words and the lemmas are the right ones there, so nothing
# but the meaning differs.
MODEL_CLAIMS = {"CFINV does nothing": "by_words", "CSEL swaps its sources": "does_choose", "a post-index load moves first": "by_words",
                "SBFM forgets the sign": "does_sign_extend", "SWPAL doesn't store": "makes_access", "UMULH gives the low half": "does_multiply"}
# Of the right model this says the same as the lemma's own text, and AnTT accepts it. With the wrong one the lemma's own `rw` finds nothing to rewrite, which
# would say nothing of the model, and here the store that is missing has to be there.
MODEL_ALONG = {"SWPAL doesn't store": ("theory/lemmas/Atomic.antt", [
    ("""              rw (same_count w, address, reads_register r (is_no_hole r) old)
                (same_store (Small.byte_count w) (effective a s) (s.register r) bytes),
              λ _. refl))
makes_access image access (Locked LockedOp.Add""",
     """              (λ j. Execute.stored (same_count w j) (address j) (reads_register r (is_no_hole r) old j) bytes)
                ∙ same_store (Small.byte_count w) (effective a s) (s.register r) bytes,
              λ _. refl))
makes_access image access (Locked LockedOp.Add""")])}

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
# would be refused too, but only since it names what the right code does. This one is accepted with the right code.
PROOFS = {
    "a routine that isn't made of words": ("../runtime/proofs/Answers/MacObject.antt", [
        ("let wake = with_words known.vec!wake.ensures.value.1 known.vec!routine-7.ensures.value in",
         """let wake_is = known.vec!routine-7.ensures.is_code in
    let wake : IsOfWords Wake (code_in parts.wakes main) known.vec!routine-7.result =
      record { has_symbol = wake_is.0; is_code = wake_is.1 ∙ ap Kinds.Code known.vec!breakpoint.ensures.value; are_words = known.vec!routine-6.ensures.value.are_words } in"""),
        ("    SystemCall, contents-Contents as Kinds,", "    SystemCall, Wake, contents-Contents as Kinds,"),
        ("use Rattle.runtime.crate.needs {𝓁} as goal\n", "use Rattle.runtime.crate.needs {𝓁} as goal\nuse Rattle.runtime.specs.Darwin as parts\n"),
    ]),
    "a routine too many, which isn't made of words": ("../runtime/proofs/Answers/MacObject.antt", [
        ("known.vec!settings.ensures.value.1, tt)", """known.vec!settings.ensures.value.1,
                  (words known.vec!routine-11.result (λ code is. grind_qf only (known.vec!routine-11.ensures.is_code, known.vec!breakpoint.ensures.value, is)), tt))"""),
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


def text_in(tree):
    """Gives the text of a file as it was tried, so while the variant is still in the tree."""
    def text_of(at):
        # A relative path is the tree's, never the current folder's: that file is the one without the variant's edits.
        for path in ([at] if os.path.isabs(at) else [f"{tree}/{at}", f"{tree}/rattle/{at}"]):
            if os.path.isfile(path): return open(path).read()
        return ""
    return text_of


def counts(tree, name, said, claim=None):
    """Keeps the whole refusal, and stops if it shows nothing: see `refused.py`."""
    refused.keep(OUT + "/said", name, said)
    it = refused.judge(said, text_in(tree), claim)
    if not it.shown: raise Surprise(f"{name}: refused, but that shows nothing: {it.reason}\n{said[:3000]}")
    print(f"    {it.place}, {it.claim}: {it.reason}", flush=True)


def try_steps(tree, proof, edits, steps, then):
    """Runs the steps on a copy of what was accepted, with the changes, up to the first that is refused. `then` gets that step, or None, and what was said."""
    keep, by_file = OUT + "/wrong", {}
    shutil.rmtree(keep, ignore_errors=True)
    subprocess.run(["cp", "-cRp" if sys.platform == "darwin" else "-Rp", proof.out, keep], check=True)
    wrong, ats = Proof(tree, keep), []
    for file, old, new in edits: by_file.setdefault(file, []).append((old, new))
    try:
        for file, pairs in by_file.items(): ats.append((changed(tree, file, pairs), file))
        for step in steps:
            crate, kind = step.split()
            if kind == "contracts":
                wrong.interface(crate)
                code, said = wrong.contracts(crate)
            else:
                try: wrong.theorem(crate)
                except Surprise as e: code, said = 1, str(e)
                else: code, said = 0, ""
            if code: return then(step, said)
        return then(None, "")
    finally:
        for at, file in ats: os.remove(at); os.symlink(os.path.realpath(f"{HERE}/{file}"), at)
        shutil.rmtree(keep)


# (name, (the steps, what to change), the lemma or function that has to refuse it, or None if it has to be accepted). variants.py says why.
WRONG_THEOREMS = [(name, (steps, edits), claim) for name, claim, steps, edits in variants.REFUSED] + [
    (name, (steps, edits), None) for name, steps, edits in variants.CONTROLS] + [
    (f"{name}, as the theorem says nothing of order", (steps, edits), None) for name, steps, edits in variants.ORDER_ONLY]


def wrong_theorems(tree, proof):
    """The variants whose own proof follows the change, so that only the claim that it makes false is left to fail."""
    for name, (steps, edits), claim in WRONG_THEOREMS:
        def see(step, said):
            if claim is None:
                if step: raise Surprise(f"{name}: it has to be accepted, but {step} was refused:\n{said[:3000]}")
                return print(f"accepted: control, {name}", flush=True)
            if not step: raise Surprise(f"accepted, but wrong: {name}")
            counts(tree, name, said, claim)
            print(f"refused in {claim}, {step}: {name}", flush=True)
        try_steps(tree, proof, edits, steps, see)
    return len(variants.REFUSED)


def refused_in(said): return set(re.findall(r"--> \S*arm64/(?:decoding|processor|theory|theorems|darwin)/(?:lemmas|specs)/(\w+)\.antt", said))


# About several threads: what `arm64_theorems` says of accesses, pages and turns. Each names the module that has to refuse it.
WRONG_RACES = [
    # Several accesses in one instruction.
    ("an atomic access in several pieces", [("    → ¬ Orders i\n    → (action", "    → ¬ ⊥\n    → (action")], "Acting"),
    ("a piece that loads something else than what is there", [("× (n ≡ seen a)\n    pub", "× (n ≡ n)\n    pub")], "Acting"),
    ("a store of which a piece may be missing", [("≡ true → HasWritten log a\n\nsame", "≡ true → stores_to (access_of i s) a ≡ true\n\nsame")], "Acting"),
    ("a load of which a piece may be missing", [("≡ true → HasRead log a\n  pub", "≡ true → loads_from (access_of i s) a ≡ true\n  pub")], "Acting"),
    ("an update that loads nothing", [
        ("seen left = locks (part_of seen address size)",
         "seen left = locks no_patch"),
        ("one_holds (some (updates address size)) bytes _ a n it = holds_part (in_range (range address size) a) it\n  where\n    holds_part : (b : Bool) → cond b (some (bytes a)) none ≡ some n → bytes a ≡ n\n    holds_part true it = grind only it\n    holds_part false wrong = grind only wrong\n\npub one_leaves",
         "one_holds (some (updates _ _)) _ _ _ _ wrong = grind only wrong\n\npub one_leaves"),
        ("Permits (atomic it) (locks (part_of seen address size)",
         "Permits (atomic it) (locks no_patch")], "AtOnce"),
    ("an STLR that later stores may pass", [
        ("patch = part_of left address size; is_unordered = false })\none_of",
         "patch = part_of left address size; is_unordered = true })\none_of"),
        ("patch = part_of left address size; is_unordered = false })))\n        allowed.0",
         "patch = part_of left address size; is_unordered = true })))\n        allowed.0")], "AtOnce"),
    # Threads in turns are a run of the original's process, and a safe source has no race.
    ("a store that lands where another thread reads plainly, if it is atomic", [("lets_write one a ≡ true → is_update one ≡ true)", "lets_write one a ≡ true → ¬ IsPlain one)")], "InProcess"),
    ("two atomics that are only known to share the byte where they meet", [("      → (b : ℕ) → lets_read (atomic part) b ||", "      → (b : ℕ) → b ≡ a → lets_read (atomic part) b ||")], "InProcess"),
    ("a source that may mix sizes", [("of different sizes.\n    mod _ (never_mixes : ¬ MayMix source) where", "of different sizes.\n    mod _ (never_mixes : source ≡ source) where")], "InProcess"),
    # Pages that a thread gives back.
    ("a thread may still use a page that is gone", [("    pub isnt_stable : (id : ThreadId) → now.stable id address ≡ false", "    pub isnt_stable : (id : ThreadId) → now.stable id address ≡ now.stable id address")], "Landed"),
    ("a page may be given back twice", [("× ((a : ℕ) → in_range (whole_pages part) a ≡ true → ¬ (IsGone host now a))", "× ((a : ℕ) → a ≡ a → ¬ (IsGone host now a))")], "Freed"),
    ("what a closing stores may differ from what stands there", [("    → v ≡ (run (code (arm64 word_at) start parts) ram turns).memory a\n", "    → v ≡ v\n")], "InProcess"),
    ("pages are closing before the kernel has the call", [("    pub is_in : task ≡ in_kernel registers (closes part) working\n", "    pub is_in : task ≡ in_kernel registers (closes part) entered\n")], "Shutting"),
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
    ("a word of the model may ask the system", [("decode (word_at s.pc) ≡ some i\n        → host.kernel.service_at s ≡ none)\n    (calls : HasPageCalls more abi host word_at)\n    (start : (thread", "decode (word_at s.pc) ≡ none\n        → host.kernel.service_at s ≡ none)\n    (calls : HasPageCalls more abi host word_at)\n    (start : (thread")], "InProcess"),
    ("the system may give another answer than the run has", [("host.kernel.Resumes asker (result_of s) (returned (next_in_call (s.x 0) s))", "host.kernel.Resumes asker (negsuc 1) (returned (next_in_call (s.x 0) s))")], "InProcess"),
    ("the last call before an access may have any answer", [("    → n ≤ parts.number t ((run", "    → n < parts.number t ((run")], "InProcess"),
    ("a thread may be asleep", [("sleeps_at address (now.tasks id) ≡ false\n", "sleeps_at address (now.tasks id) ≡ sleeps_at address (now.tasks id)\n")], "Landed"),
    ("a call without memory may be any call", [("  pub only_returns : OnlyReturns service\n", "  pub only_returns : service ≡ service\n")], "InProcess"),
    ("a thread may ask the system on its way to a goal", [("→ host.kernel.service_at cpu.registers ≡ none)", "→ host.kernel.service_at cpu.registers ≡ host.kernel.service_at cpu.registers)")], "Moving"),
    ("the processor alone may find other bytes than the process has", [("      → now.tasks t ≡ ready cpu.registers → now.memory.ram ≡ cpu.bytes\n", "      → now.tasks t ≡ ready cpu.registers → now.memory.ram ≡ now.memory.ram\n")], "Moving"),
    ("a wake may wake a thread", [("wakes_some (λ _. false) result", "wakes_some (λ _. true) result"), ("from std.Bool use false, false≢true\n", "from std.Bool use false, false≢true, true\n")], "Others"),
    ("a wait's answer may be another than the run has", [("(pos 0) (returned_from_others s))", "(negsuc 1) (returned_from_others s))")], "InProcess"),
    ("a looser kernel may lack an answer that the first gives", [("host.kernel.Resumes before result after ⊎ Also", "Also before result after ⊎ Also")], "Looser"),
    ("a word of the model may stand outside the image", [("        → decode (word_at address) ≡ some i → ⊥)\n    (asks : (s : Registers) (i : Instr) → is_for_call (word_at s.pc) ≡ false → decode (word_at s.pc) ≡ some i\n        → host.kernel.service_at s ≡ none)\n    (calls : HasPageCalls more abi host word_at)\n    (start : (thread", "        → decode (word_at address) ≡ some i → i ≡ i)\n    (asks : (s : Registers) (i : Instr) → is_for_call (word_at s.pc) ≡ false → decode (word_at s.pc) ≡ some i\n        → host.kernel.service_at s ≡ none)\n    (calls : HasPageCalls more abi host word_at)\n    (start : (thread")], "InProcess"),
    ("the pieces needn't reach all of a program's memory", [("(is_wide : table_at macos + table_size macos ≤ parts.limit)", "(is_wide : 2 ^ 46 ≤ parts.limit)")], "InProcess"),
    ("the pieces needn't reach all of the kernel's table", [("(is_wide : table_at macos + table_size macos ≤ parts.limit)", "(is_wide : table_at macos + 1 ≤ parts.limit)")], "InProcess"),
    ("a store may stay in the buffer", [("one_step id landed.goes_on (flushes it [] waits)", "(_, stays)")], "Landed"),
    ("a thread may act while its own stores wait", [("    pub nothing_waits : (id : ThreadId) → now.memory.buffers id ≡ []", "    pub nothing_waits : (id : ThreadId) → now.memory.buffers id ≡ now.memory.buffers id")], "Landed"),
    ("a step's log leaves out its last piece", [
        ("→ AreAll i s found_here (log_of first count h)",
         "→ AreAll i s found_here (log_of first (count - 1) h)"),
        ("are_pieces = are_some count (omega only (parts.rises t n))",
         "are_pieces = are_some (count - 1) (omega only (parts.rises t n))"),
        ("has_read first count k a h from",
         "has_read first (count - 1) k a h from"),
        ("has_written first count k a h from",
         "has_written first (count - 1) k a h from")], "Pieces"),
    ("a piece may have other bytes than the step finds", [("    pub is_found : (k a : ℕ) → first ≤ k → k < parts.first t (suc n) → does_load does_it && has k a ≡ true", "    pub is_found : (k a : ℕ) → first ≤ k → k < parts.first t (suc n) → does_load does_it ≡ true")], "Pieces"),
    ("a safe source that may mix sizes", [("(never_mixes : ¬ MayMix source)\n", "(never_mixes : source ≡ source)\n")], "Safe"),
    ("a source that nothing says is safe", [("(safe : IsSafe source)", "(safe : source ≡ source)")], "Safe"),
    # Each atomic of MIR is an ordered word in the code that the generators write.
    ("the barrier is said to stand two words after a CASAL", [("HasWord image (wrap (address + 4)) 0xD50339BF", "HasWord image (wrap (address + 8)) 0xD50339BF")], "InCode"),
    ("MIR's atomic store is said to be an exchange always", [("IsOrderedAs (writes _) (richer (store_release _ _ _)) = Unit\n", "")], "InCode"),
    ("a plain access of MIR is said to be an atomic", [("BuiltinAnswer, atomic, fence, on_world", "BuiltinAnswer, atomic, fence, on_world, plain"),
        ("IsAtAtomic (at_builtin (on_world fence) _ _) = Unit\n", "IsAtAtomic (at_builtin (on_world fence) _ _) = Unit\nIsAtAtomic (at_builtin (on_world (plain _)) _ _) = Unit\n")], "InCode"),
    ("a system may add an atomic access of its own", [("    → arm64_chip.MayRun image (Processor.atomic access) cpu\n\nmod", "    → cpu ≡ cpu\n\nmod")], "InCode"),
]


def wrong_races(tree, proof):
    keep = OUT + "/wrong"
    for name, edits, module in WRONG_RACES:
        shutil.rmtree(keep, ignore_errors=True)
        subprocess.run(["cp", "-cRp" if sys.platform == "darwin" else "-Rp", proof.out, keep], check=True)
        file = f"theorems/lemmas/{module}.antt"
        at = changed(tree, file, edits)
        code, said = Proof(tree, keep).contracts("arm64_theorems")
        os.remove(at); os.symlink(f"{HERE}/{file}", at)
        if not code: raise Surprise(f"accepted, but wrong: {name}")
        if module not in refused_in(said): raise Surprise(f"{name}: refused, but not in {module}:\n{said[:3000]}")
        refused.keep(OUT + "/said", name, said)
        print(f"refused in {module}: {name}", flush=True)
    shutil.rmtree(keep)
    return len(WRONG_RACES)


def wrong_words(tree, proof):
    keep = OUT + "/wrong"
    shutil.rmtree(keep, ignore_errors=True)
    subprocess.run(["cp", "-cRp" if sys.platform == "darwin" else "-Rp", proof.out, keep], check=True)
    wrong = Proof(tree, keep)
    for name, old, new, module in [("only a comment", "-- ## Instructions\n", "-- ## The instructions\n", None), *WRONG_WORDS]:
        at = changed(tree, ENCODING, [(old, new)])
        for crate in ("assembler", "arm64_decoding", "arm64_processor", "arm64_theory"):
            code, said = wrong.contracts(crate)
            if code: break
        if code and module: counts(tree, name, said)
        os.remove(at); os.symlink(f"{HERE}/{ENCODING}", at)
        if module is None:
            if code: raise Surprise(f"the control was refused:\n{said[:3000]}")
            print(f"accepted: control, {name}", flush=True)
        elif not code: raise Surprise(f"accepted, but wrong: {name}")
        elif module not in refused_in(said): raise Surprise(f"{name}: refused, but not in {module}:\n{said[:3000]}")
        else: print(f"refused in {module}: {name}", flush=True)
    shutil.rmtree(keep)
    return len(WRONG_WORDS)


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
]
# Short jumps don't reach in a function of 128 MiB, which has to be refused so that it is compiled again with long ones.
WRONG_WRITER = [
    ("a function of 128 MiB keeps its short jumps", "self.bytes.len() >= NEAR_LIMIT as usize", "self.bytes.len() > NEAR_LIMIT as usize", "finish"),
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
            if code: counts(tree, name, said)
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
            if said and why: counts(tree, name, said)
        finally: os.remove(at); os.symlink(f"{HERE}/{file}", at)
        if why is None:
            if said: raise Surprise(f"the control was refused:\n{said[:3000]}")
            print(f"accepted: control, {name}", flush=True)
        elif not said: raise Surprise(f"accepted, but wrong: {name}")
        elif set(re.findall(r"\bencode-[a-z_]+" if file == ENCODER else r"\bassembler-impl-Assembler-([a-z_]+)", said)) != {why}: raise Surprise(f"{name}: refused, but not only in {why}:\n{said[:3000]}")
        else: print(f"refused in {why}: {name}", flush=True)
    shutil.rmtree(keep)
    return len(WRONG_LIMITS), sum(1 for *_, why in WRONG_ENCODER + WRONG_WRITER if why)


# The routines that call libSystem. Where a routine's words change, so does what is said of them, if the change is about more than the words.
# Each routine's proof names its words, so a row that changes a word changes the name too. What is refused is what the word does.
WRONG_SYSTEM = [
    ("only a comment about a routine", "Sleeping", [("-- ## The words.", "-- ## Words.")], None),
    ("a routine that loses the limit of the stack", "Library", [("move 26 14, move 27 15 ]", "move 26 14, move 27 14 ]"),
     ("moves 6 27 15 f omega (word 6 omega) refl refl refl (fits_all 15) rest", "moves 6 27 14 f omega (word 6 omega) refl refl refl (fits_all 14) rest")], "Library"),
    ("a `wake` that wakes one where all are asked for", "Sleeping", [("0xB4000068, 0xD2802020, 0xF2A02000,", "0xB4000068, 0xD2800020, 0xF2A02000,"),
     ("{value = 257}", "{value = 1}"), ("{i = movz 0 257 0}", "{i = movz 0 1 0}")], "Sleeping"),
    ("a `wait` that sleeps for ever if its timeout is over", "Sleeping", [("move 3 1, 0xB4000103,", "move 3 1, 0xB4000023,"),  # it goes on to the next word in both cases
     ("11 3 8 19 e omega", "11 3 1 12 e omega"),
     ("(for_none has_flag) (for_some has_flag)", "(for_some has_flag) (for_some has_flag)")], "Sleeping"),
    ("an `unmap_pages` that takes the rest of its last page", "../specs/Freed",
     [("inner_end address size = (address + size + 4095)", "inner_end address size = (address + size + 16383)")], "Unmapping"),
    ("an `unmap_pages` that takes the start of its first page", "../specs/Freed",
     [("inner_start address = (address + 16383) / 16384", "inner_start address = address / 16384")], "Unmapping"),
    ("a C that keeps 16 bytes of the stack", "../specs/Threads", [("      → after.sp ≡ before.sp\n  pub new_stack", "      → after.sp + 16 ≡ before.sp\n  pub new_stack")], "Promise"),
    ("a spawn that leaves the function by a plain STR", "Spawning", [("0xC89FFC6A,", "0xF900006A,")], "Handing"),
    ("a spawn that leaves the argument by a plain STR", "Spawning", [("0xC89FFD2B,", "0xF900012B,")], "Handing"),
    ("a spawn that leaves the mapping's start by a plain STR", "Spawning", [("0xC89FFD28,", "0xF9000128,")], "Handing"),
    ("a spawn that leaves the mapping's start where the argument is", "Spawning", [("0x91004069,", "0x91002069,")], "Handing"),
    ("a new thread that may begin without room", "../specs/Threads", [("→ HasRoom may_call child.sp", "→ HasRoom may_call parent.sp")], "Promise"),
    ("a start that may move SP at one word more", "../specs/Turning", [("    || eqb address (stack + 132) && eqb (to + 80) from\n", "    || eqb address (stack + 132) && eqb (to + 80) from\n    || eqb address 0\n")], "Moving"),
    ("a start whose sizes may move SP by 64 bytes and not 128", "../specs/Turning", [("eqb address sizes && eqb (to + 128) from", "eqb address sizes && eqb (to + 64) from")], "Moving"),
    ("an item of the program held 4 bytes after its symbol's address", "MacProgram",
     [("there.image.program.base\n        (get_or (definitions_of objects) k default)\n",
       "(there.image.program.base + 4)\n        (get_or (definitions_of objects) k default)\n")], "MacProgram"),
    ("a stub bound to the next name", "MacProgram",
     [("        (stub_for j (get_or called j name).now)\nstubs_in_process", "        (stub_for j (get_or called (j + 1) name).now)\nstubs_in_process")], "MacProgram"),
]


# What a system frees of a range that a program unmaps, and the words that a caller leaves for a new thread, in the thread
# model. It is checked by itself, as a library.
REFINEMENT = "rattle/compiler/backend/refinement"
WRONG_THREADS = [
    ("Machine", "only a comment in the thread model", "-- What the system's routine asks", "-- What a system's routine asks", None),
    ("Machine", "a system that may free the page after the range", "      → in_range (whole_pages part) address ≡ true\n  -- How many words",
     "      → in_range (range part.start ((part.size + 4095) / 4096 * 4096 + 4096)) address ≡ true\n  -- How many words", "Proofs/Steps/Sound"),
    ("Machine", "unmapping that changes the byte after the range", "            stable = λ other address.\n                not (in_range (whole_pages part) address) && now.stable other address;\n          })\n      keeps_pages",
     "            stable = λ other address.\n                not (in_range (whole_pages part) address) && now.stable other address;\n            memory = record now.memory {\n              ram = λ address. cond (eqb address (end_of (whole_pages part))) 0 (now.memory.ram address);\n            };\n          })\n      keeps_pages", "Proofs/Steps/Services"),
    ("Stubs", "a new thread that finds other words than the caller left", "        → bytes address ≡ words address)\n      → Then",
     "        → bytes address ≡ suc (words address))\n      → Then", "Proofs/Solo/Routines"),
    ("Stubs", "words that the caller leaves outside the new stack", "      (words : ℕ → ℕ) × 8 * suc n ≤ region.stack.size\n      × Stores build scratch_of words (suc n) (handed_from build (suc n) region)",
     "      (words : ℕ → ℕ) × 8 * suc n ≤ region.stack.size\n      × Stores build scratch_of words (suc n) (end_of region.stack)", "Proofs/Solo/Routines"),
    # The pages that a system closes below a new thread's region.
    ("Machine", "a system that won't close the pages, with no thread counted as refused", " (record now {\n            ledger.refused_threads = suc now.ledger.refused_threads;\n          })\n      grants_thread",
     " now\n      grants_thread", "Proofs/Steps/Services"),
    ("Machine", "closed pages that the system may hand out again", "      starts_closing : {part : Range}\n          → now.memory.buffers id ≡ []\n          → KernelStep registers (closes part) entered working (record now {\n            mapped = λ address. not (in_range (whole_pages part) address) && now.mapped address;\n            leaving = λ address. in_range (whole_pages part) address || now.leaving address;",
     "      starts_closing : {part : Range}\n          → now.memory.buffers id ≡ []\n          → KernelStep registers (closes part) entered working (record now {\n            mapped = λ address. not (in_range (whole_pages part) address) && now.mapped address;", "Proofs/Steps/Services"),
    ("Stubs", "a thread that starts though the pages below it couldn't be closed", "        ((error : ℕ) → OnResult build scratch_of (negsuc error) (GivesBack new) cpu)\n        × ((number : ℕ)\n",
     "        ((error : ℕ) → OnResult build scratch_of (negsuc error) (HandsOver build.host.handed invocation new) cpu)\n        × ((number : ℕ)\n", "Proofs/Solo/Routines"),
    ("Stubs", "a thread that starts with the pages below it open", "  Closes (suc n) invocation new =\n      Requests build scratch_of (closes (range (new.start - suc n) (suc n))) λ cpu.\n        ((error : ℕ) → OnResult build scratch_of (negsuc error) (GivesBack new) cpu)\n        × ((number : ℕ)\n            → OnResult build scratch_of (pos number) (HandsOver build.host.handed invocation new) cpu)\n",
     "  Closes (suc _) invocation new = HandsOver build.host.handed invocation new\n", "Proofs/Solo/Routines",
     # The proof starts the thread too, so what refuses it is that the pages were never closed.
     [("Proofs/Solo/Routines", ("      closing_below (suc n) pages has_guard", "      mapping : {has_moved : Bool} (first"),
       "      closing_below (suc _) pages _ is_region _ first j before hands =\n          handing build.host.handed (fresh pages) is_region (λ _ _. (refl, refl)) first j before hands\n\n")]),
    ("Stubs", "closed pages that reach into the new stack", "(closes (range (new.start - suc n) (suc n)))", "(closes (range (new.start - suc n) (suc n + 4096)))", "Proofs/Guards",
     # The rule and the routine's proof ask for the same pages, so what refuses it is that they aren't apart from the region.
     [("Proofs/Solo/Routines", "closes (range (pages.start - suc n) (suc n)) in", "closes (range (pages.start - suc n) (suc n + 4096)) in"),
      ("Proofs/Solo/Routines", "(closes (range (pages.start - guard) guard)))", "(closes (range (pages.start - guard) (guard + 4096))))"),
      ("Proofs/Protocol", "(closes (range (pages.start - build.host.guard) build.host.guard))", "(closes (range (pages.start - build.host.guard) (build.host.guard + 4096)))"),
      ("Proofs/Guards", "(whole_pages (range (pages.start - guard) guard)) address ≡ false", "(whole_pages (range (pages.start - guard) (guard + 4096))) address ≡ false")]),
    ("Stubs", "a region that goes back without the pages below it", "      Requests build scratch_of (unmaps (guarded build new))\n", "      Requests build scratch_of (unmaps new)\n", "Proofs/Solo/Routines"),
]


def check_library(folder):
    r = subprocess.run([ANTT, "check", "-j", "1", folder], capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def shows_in(module, said, text_of):
    """Whether an error in this module says that its claim is false now, by the rule in `refused.py`. AnTT's own form is read as the
    compiler writes it."""
    said = re.sub(r"(?m)^(\S+\.antt):(\d+):(\d+): (?!note|warning|DependsOnUnadmitted)\w+: (.*)$", r"error: \4\n --> \1:\2:\3", said)
    for error in re.split(r"^.*?error: ", said, flags=re.M)[1:]:
        at = re.search(rf"--> (\S*/{re.escape(module)}\.antt):(\d+)", error)
        if not at or not refused.shows(error): continue
        text = text_of(at[1]) or ""
        if not refused.in_signature(text, int(at[2]), refused.named_at(text, int(at[2]))): return True
    return False


def wrong_threads():
    """In a copy of the library, with links to those that it stands on."""
    tree = OUT + "/wrong-threads"
    shutil.rmtree(tree, ignore_errors=True)
    os.makedirs(f"{tree}/{REFINEMENT}")
    os.symlink(REPO + "/antt", tree + "/antt")
    for name in ("logic", "antt"): os.symlink(f"{REPO}/rattle/{name}", f"{tree}/rattle/{name}")
    for name in sorted(os.listdir(f"{REPO}/{REFINEMENT}")):
        if name != "threads": os.symlink(f"{REPO}/{REFINEMENT}/{name}", f"{tree}/{REFINEMENT}/{name}")
    shutil.copytree(f"{REPO}/{REFINEMENT}/threads", f"{tree}/{REFINEMENT}/threads")
    for file, name, old, new, module, *follows in WRONG_THREADS:
        was = {}
        for file, old, new in [(file, old, new)] + sum(follows, []):
            at = f"{tree}/{REFINEMENT}/threads/src/{file}.antt"
            whole = open(at).read()
            was.setdefault(at, whole)
            if isinstance(old, tuple):  # from the first text up to the second
                if any(whole.count(end) != 1 for end in old): raise Surprise(f"no such text for: {name}")
                old = whole[whole.index(old[0]):whole.index(old[1])]
            if not old or whole.count(old) != 1: raise Surprise(f"no such text for: {name}")
            with open(at, "w") as out: out.write(whole.replace(old, new))
        code, said = check_library(f"{tree}/{REFINEMENT}/threads")
        gone = re.findall(r"threads/src/([\w/]+)\.antt: \d+ declaration\(s\) admitted, [1-9]\d* rejected", said)
        if module is None:
            if code: raise Surprise(f"the control was refused: {name}:\n{said[-3000:]}")
            print(f"accepted: control, {name}", flush=True)
        else:
            refused.keep(OUT + "/said", name, said)
            if module not in gone or "Proofs/Theorem" not in gone: raise Surprise(f"{name}: refused in {gone}, not in {module} and the theorem")
            if not shows_in(module, said, text_in(tree)): raise Surprise(f"{name}: what {module} says shows nothing: read {OUT}/said")
            print(f"refused in {module} and the theorem: {name}", flush=True)
        for at, whole in was.items():
            with open(at, "w") as out: out.write(whole)
    shutil.rmtree(tree)
    return sum(1 for it in WRONG_THREADS if it[4])


def wrong_system(tree, proof):
    return wrong_in(tree, proof, "arm64_darwin", [(name, os.path.normpath(f"darwin/lemmas/{file}.antt"), edits, module) for name, file, edits, module in WRONG_SYSTEM])


def wrong_in(tree, proof, crate, variants):
    keep = OUT + "/wrong"
    for name, file, edits, module in variants:
        shutil.rmtree(keep, ignore_errors=True)
        subprocess.run(["cp", "-cRp" if sys.platform == "darwin" else "-Rp", proof.out, keep], check=True)
        at = changed(tree, file, edits)
        code, said = Proof(tree, keep).contracts(crate)
        shown = module and code and shows_in(module, said, text_in(tree))
        os.remove(at); os.symlink(f"{HERE}/{file}", at)
        if module: refused.keep(OUT + "/said", name, said)
        if module is None:
            if code: raise Surprise(f"the control was refused: {name}:\n{said[:3000]}")
            print(f"accepted: control, {name}", flush=True)
        elif not code: raise Surprise(f"accepted, but wrong: {name}")
        elif module not in refused_in(said): raise Surprise(f"{name}: refused, but not in {module}:\n{said[:3000]}")
        elif not shown: raise Surprise(f"{name}: what {module} says shows nothing: read {OUT}/said")
        else: print(f"refused in {module}: {name}", flush=True)
    shutil.rmtree(keep, ignore_errors=True)  # with no variants there is none
    return sum(1 for *_, module in variants if module)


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
    counts(tree, "code of one byte that can be loaded", said)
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
    if code: counts(tree, "a stub for a NearWord", said)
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
    if code: counts(tree, "a reference that may get a stub", said)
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
    ("a routine that isn't made of words", "runtime", MACOS, 'routine(Runtime::Wake, "_wake", &wake(), at),',
     'crate::routine(Runtime::Wake, "_wake", crate::breakpoint()),', "runtime/proofs/Answers/MacObject.antt"),
    # Every routine that there should be is there, so only `IsMade` can refuse it.
    ("a routine too many, which isn't made of words", "runtime", MACOS, "        crate::settings(tables),\n    ];",
     '        crate::settings(tables),\n        crate::routine(Runtime::Copy, "_copy", crate::breakpoint()),\n    ];', "runtime/proofs/Answers/MacObject.antt"),
    ("a start that ends in something else", "runtime", MACOS, "asm.append(&code_of(&begin::ends(), main));",
     "asm.append(&code_of(&begin::ends(), main));\n        asm.append(&crate::breakpoint());", "runtime/proofs/Answers/OwnStart.antt"),
    # The claim is about how many words the frame has. That they keep C's registers isn't said yet: M7.6.
    ("a frame for C without q14 and q15", "runtime", START, "for pair in 0..4u32 {\n        w.put(runtime_words::stp_q(", "for pair in 0..3u32 {\n        w.put(runtime_words::stp_q(",
     "macos_arm64-start-open_c_frame-returns-goal"),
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
            if said and why: counts(tree, name, said)
        finally: os.remove(at); os.symlink(os.path.realpath(f"{HERE}/{file}"), at); back()
        if why is None:
            if said: raise Surprise(f"the control was refused:\n{said[:3000]}")
            print(f"accepted: control, {name}", flush=True)
        elif not said: raise Surprise(f"accepted, but wrong: {name}")
        elif why not in said: raise Surprise(f"{name}: refused, but not for {why}:\n{said[:3000]}")
        else: print(f"refused in the claim `{why}`: {name}", flush=True)
    shutil.rmtree(keep)
    return sum(1 for *_, why in WRONG_ROUTINES if why)


STEPS_ROUTINES = "../runtime/src/macos_arm64/routines.rt"
STEPS_PUSHED, STEPS_WORDS, RUNTIME = "../runtime/src/macos_arm64/pushed.rt", "../runtime/src/macos_arm64/words.rt", "../runtime/src/lib.rt"
STEPS_PROOFS = "../runtime/proofs/Answers/Darwin.antt"
STEPS_BEGIN = "../runtime/src/macos_arm64/begin.rt"
# One wrong step in each of these functions of `runtime`: another register, number, order or call. Every function promises the exact words that it adds. So all
# of them are changed at once, and each one's own contract has to be refused.
WRONG_STEPS = [
    (STEPS_BEGIN, "macos_arm64-begin-gives_up", "w.put(runtime_words::movz(0, 2, 0));",
     "w.put(runtime_words::movz(0, 1, 0));"),
    (STEPS_BEGIN, "macos_arm64-begin-takes", "w.put(runtime_words::sub_imm(19, 1, 8));",
     "w.put(runtime_words::sub_imm(19, 1, 16));"),
    (STEPS_BEGIN, "macos_arm64-begin-keeps_measures", "w.put(runtime_words::mov_reg(21, 12));",
     "w.put(runtime_words::mov_reg(21, 13));"),
    (STEPS_BEGIN, "macos_arm64-begin-asks_pages", "w.put(runtime_words::movz(3, 0x1002, 0));",
     "w.put(runtime_words::movz(3, 0x1001, 0));"),
    (STEPS_BEGIN, "macos_arm64-begin-asks_limits", "w.put(runtime_words::movz(24, 0x8000, 48));",
     "w.put(runtime_words::movz(24, 0x4000, 48));"),
    (STEPS_BEGIN, "macos_arm64-begin-picks_sizes", "w.put(runtime_words::mov_reg(25, 24));",
     "w.put(runtime_words::mov_reg(25, 26));"),
    (STEPS_BEGIN, "macos_arm64-begin-reads_setting", "w.put(runtime_words::sub_imm(9, 9, 48));",
     "w.put(runtime_words::sub_imm(9, 9, 47));"),
    (STEPS_BEGIN, "macos_arm64-begin-keeps_a_page", "w.put(runtime_words::add_imm(SP, SP, 128));",
     "w.put(runtime_words::add_imm(SP, SP, 112));"),
    (STEPS_BEGIN, "macos_arm64-begin-maps_stack", "w.put(runtime_words::add_reg(4, 28, 27));",
     "w.put(runtime_words::add_reg(4, 28, 28));"),
    (STEPS_BEGIN, "macos_arm64-begin-ends", "w.put(runtime_words::and_low_byte(0, 0));",
     "w.put(runtime_words::and_low_byte(0, 1));"),
    (STEPS_PUSHED, "macos_arm64-pushed-tail", "w.put(runtime_words::and_low_byte(0, 0));",
     "w.put(runtime_words::and_low_byte(0, 1));"),
    (STEPS_PUSHED, "macos_arm64-pushed-open_frame", "w.put(runtime_words::stp(19, 5, STACK, SAVED + 16));",
     "w.put(runtime_words::stp(19, 6, STACK, SAVED + 16));"),
    (STEPS_PUSHED, "macos_arm64-pushed-close_frame", "w.put(runtime_words::ldp(2, 3, STACK, SAVED));",
     "w.put(runtime_words::ldp(3, 2, STACK, SAVED));"),
    (STEPS_PUSHED, "macos_arm64-pushed-head", "w.put(runtime_words::mov_reg(LIMIT, 1));\n    w.put(runtime_words::movz(LOCALS, 0, 0));",
     "w.put(runtime_words::mov_reg(LIMIT, 0));\n    w.put(runtime_words::movz(LOCALS, 0, 0));"),
    (STEPS_PUSHED, "macos_arm64-pushed-take_asked", "w.jump(Jump::BCond(HS), enough);",
     "w.jump(Jump::Cbnz(7), enough);"),
    (STEPS_PUSHED, "macos_arm64-pushed-enter_code", "w.put(runtime_words::mov_reg(10, 2));\n    w.put(runtime_words::mov_reg(7, 3));\n    run_on_region(",
     "w.put(runtime_words::mov_reg(10, 3));\n    w.put(runtime_words::mov_reg(7, 2));\n    run_on_region("),
    (STEPS_PUSHED, "macos_arm64-pushed-run_on_region", "w.put(runtime_words::and_align16(STACK, 0));",
     "w.put(runtime_words::and_align16(STACK, 1));"),
    (STEPS_PUSHED, "macos_arm64-pushed-go_to_entry", "None => w.put(runtime_words::blr(17)),",
     "None => w.put(runtime_words::blr(16)),"),
    (STEPS_PUSHED, "macos_arm64-pushed-write_call", "w.put(runtime_words::mov_sp(SP, 21));\n    close_call(w);",
     "w.put(runtime_words::mov_sp(SP, 22));\n    close_call(w);"),
    (STEPS_PUSHED, "macos_arm64-pushed-write_short_call", "w.put(runtime_words::mov_reg(19, 10));\n    w.constant(9, reserve);",
     "w.put(runtime_words::mov_reg(19, 10));\n    w.constant(9, reserve / 2);"),
    (STEPS_PUSHED, "macos_arm64-pushed-open_call", "w.put(runtime_words::stp(14, 15, STACK, 48));",
     "w.put(runtime_words::stp(14, 14, STACK, 48));"),
    (STEPS_PUSHED, "macos_arm64-pushed-take_result", "w.put(runtime_words::str_x(ZERO, 20, 0));",
     "w.put(runtime_words::str_x(9, 20, 0));"),
    (STEPS_PUSHED, "macos_arm64-pushed-close_call", "w.put(runtime_words::ldp(3, 5, STACK, 16));",
     "w.put(runtime_words::ldp(5, 3, STACK, 16));"),
    (STEPS_PUSHED, "macos_arm64-pushed-copy_stack_arguments", "w.put(runtime_words::sub_imm(9, 9, 16));",
     "w.put(runtime_words::sub_imm(9, 9, 8));"),
    (STEPS_PUSHED, "macos_arm64-pushed-load_and_call", "w.put(runtime_words::ldr_x(16, 19, block::CALLEE));",
     "w.put(runtime_words::ldr_x(16, 19, block::RESULT_ADDRESS));"),
    (STEPS_PUSHED, "macos_arm64-pushed-enter", "write_enter(&mut w, Target::Hosted(\"_lend\"), Target::Hosted(\"_take_back\"));",
     "write_enter(&mut w, Target::Hosted(\"_take_back\"), Target::Hosted(\"_lend\"));"),
    (STEPS_PUSHED, "macos_arm64-pushed-write_enter", "w.put(runtime_words::movz(5, 0, 0));\n    w.put(runtime_words::ldr_x(9, 21, LENT + 24));",
     "w.put(runtime_words::movz(5, 1, 0));\n    w.put(runtime_words::ldr_x(9, 21, LENT + 24));"),
    (STEPS_WORDS, "macos_arm64-words-impl-Words-call", "self.put(runtime_words::bl(0));",
     "self.put(runtime_words::b(0));"),
    (STEPS_WORDS, "macos_arm64-words-impl-Words-bind", "self.labels[label.index] = self.count;",
     "self.labels[label.index] = 0;"),
    (STEPS_WORDS, "macos_arm64-words-impl-Words-refer", "Reference { offset, field, target };\n            self.reference_count += 1;",
     "Reference { offset, field: Field::Branch26, target };\n            self.reference_count += 1;"),
    (STEPS_WORDS, "macos_arm64-words-impl-Words-finish", "let offset = 4 * (target as i64 - fixup.at as i64);",
     "let offset = 4 * (fixup.at as i64 - target as i64);"),
    (STEPS_WORDS, "macos_arm64-words-impl-Words-constant", "self.put(runtime_words::movk(rd, (value / 0x1_0000_0000_0000) as u32, 48));",
     "self.put(runtime_words::movk(rd, (value / 0x1_0000_0000_0000) as u32, 32));"),
    (MACOS, "macos_arm64-symbol_of", "Target::PointersStart => Symbol::Marker(Marker::PointersStart)",
     "Target::PointersStart => Symbol::Marker(Marker::PointersEnd)"),
    (RUNTIME, "table_bytes", "asked.max(4096).min(pages::ADDRESS_SPACE_BYTES)",
     "asked.max(8192).min(pages::ADDRESS_SPACE_BYTES)"),
    (MACOS, "macos_arm64-code_reserve", "    most + 16\n",
     "    most\n"),
    (MACOS, "macos_arm64-start_code", "begin::picks_sizes(default_stack)",
     "begin::picks_sizes(tables)"),
    (MACOS, "macos_arm64-spawn_code", "pushed::spawn_itself(code_reserve(reserve))",
     "pushed::spawn_itself(code_reserve(reserve) / 2)"),
    (MACOS, "macos_arm64-named_object", "&spawn_code(reserve), at)",
     "&spawn_code(reserve / 2), at)"),
    # A routine for another function of libSystem than its row's, a wanted row without a routine, and two rows' routines
    # under each other's symbols.
    (MACOS, "macos_arm64-named_calls", "&syscalls::by_name(call.1, call.2), main)",
     "&syscalls::by_name(call.0, call.2), main)"),
    (MACOS, "macos_arm64-named_calls", "if wanted.has(ItemId::root(call.0)) {\n",
     "if wanted.has(ItemId::root(call.0)) && call.0 != \"getpid\" {\n"),
    (MACOS, "macos_arm64-named_calls", "Runtime::SystemCall(ItemId::root(call.0));",
     "Runtime::SystemCall(ItemId::root(match call.0 { \"getpid\" => \"getuid\", \"getuid\" => \"getpid\", other => other }));"),
    (MACOS, "macos_arm64-code_of", "words::Field::Branch26 => Field::Branch26,", "words::Field::Branch26 => Field::AdrpAdd,"),
    # `exit` by libSystem's `exit`, which runs `atexit` handlers, and not its `_exit`.
    (MACOS, "macos_arm64-exit_if_wanted", 'syscalls::by_name("_exit", answer)', 'syscalls::by_name("exit", answer)'),
    (MACOS, "macos_arm64-report_if_wanted", "&reporting(), main)",
     "&wake(), main)"),
    ("../runtime/src/macos_arm64/syscalls.rt", "macos_arm64-syscalls-report", "w.put(runtime_words::movz(0, 2, 0));",
     "w.put(runtime_words::movz(0, 1, 0));"),
    (STEPS_ROUTINES, "macos_arm64-routines-overflow", "w.put(runtime_words::brk());",
     "w.put(runtime_words::udf());"),
    (STEPS_ROUTINES, "macos_arm64-routines-panic", "let mut w = Words::new();\n    w.put(runtime_words::udf());\n    w\n",
     "let mut w = Words::new();\n    w.put(runtime_words::brk());\n    w\n"),
    (STEPS_PUSHED, "macos_arm64-pushed-system_call", "w.put(runtime_words::movz(6, number as u32, 0));",
     "w.put(runtime_words::movz(5, number as u32, 0));"),
    (MACOS, "macos_arm64-foreign_routines", "pushed::call_c(code), main)",
     "pushed::call_c(code / 2), main)"),
    (MACOS, "macos_arm64-calling_c", "code_of(&pushed::calling(name), main)",
     "code_of(&pushed::calling(\"abort\"), main)"),
    (MACOS, "macos_arm64-code_of", "symbol_of(reference.target, main))",
     "symbol_of(reference.target, Symbol::Runtime(Runtime::Start)))"),
    (STEPS_PUSHED, "macos_arm64-pushed-remap_pages", "    w.put(runtime_words::movz(0, 0, 0));\n    put_return(&mut w);\n    w\n}",
     "    w.put(runtime_words::movz(0, 1, 0));\n    put_return(&mut w);\n    w\n}"),
    (STEPS_PUSHED, "macos_arm64-pushed-keep", "w.put(runtime_words::mov_reg(27, LIMIT));",
     "w.put(runtime_words::mov_reg(27, LOCALS));"),
    (STEPS_PUSHED, "macos_arm64-pushed-put_back", "w.put(runtime_words::mov_reg(LIMIT, 27));",
     "w.put(runtime_words::mov_reg(LIMIT, 26));"),
    (STEPS_PUSHED, "macos_arm64-pushed-map_pages", "w.put(runtime_words::ldur_x(2, 19, -16));",
     "w.put(runtime_words::ldur_x(2, 19, -8));"),
    (STEPS_PUSHED, "macos_arm64-pushed-unmap_pages", "w.put(runtime_words::movz(8, 0x4000, 48));",
     "w.put(runtime_words::movz(8, 0x2000, 48));"),
    (STEPS_PUSHED, "macos_arm64-pushed-wait", "w.put(runtime_words::mov_w(2, 6));",
     "w.put(runtime_words::mov_reg(2, 6));"),
    (STEPS_PUSHED, "macos_arm64-pushed-wake", "put_operation(&mut w, WAIT_OR_WAKE | WAKE_ALL);",
     "put_operation(&mut w, WAIT_OR_WAKE);"),
    (STEPS_PUSHED, "macos_arm64-pushed-put_operation", "w.put(runtime_words::movz(0, operation, 0));",
     "w.put(runtime_words::movz(0, operation, 16));"),
    (STEPS_PUSHED, "macos_arm64-pushed-size_of_locals", "w.put(runtime_words::sub_reg(9, 9, 10));",
     "w.put(runtime_words::sub_reg(9, 10, 9));"),
    (STEPS_PUSHED, "macos_arm64-pushed-size_region", "w.put(runtime_words::add_reg(1, 1, 8));\n    w.put(runtime_words::stp(7, 6, STACK, CALLED));",
     "w.put(runtime_words::add_reg(1, 1, 8));\n    w.put(runtime_words::stp(6, 7, STACK, CALLED));"),
    (STEPS_PUSHED, "macos_arm64-pushed-map_region", "w.put(runtime_words::movz(2, 0, 0));\n    w.call(closes);",
     "w.put(runtime_words::movz(2, 3, 0));\n    w.call(closes);"),
    (STEPS_PUSHED, "macos_arm64-pushed-hand_over", "w.put(runtime_words::stlr_x(8, 9));",
     "w.put(runtime_words::str_x(8, 9, 0));"),
    (STEPS_PUSHED, "macos_arm64-pushed-start_pthread", "w.put(runtime_words::dmb_ish());\n    w.call(creates);",
     "w.call(creates);\n    w.put(runtime_words::dmb_ish());"),
    (STEPS_PUSHED, "macos_arm64-pushed-detach_itself", "    w.call(knows_self);\n    w.call(detaches);",
     "    w.call(detaches);\n    w.call(knows_self);"),
    (STEPS_PUSHED, "macos_arm64-pushed-begin_thread", "w.put(runtime_words::ldr_x(10, 19, 0));\n    w.put(runtime_words::ldr_x(7, 19, 8));",
     "w.put(runtime_words::ldr_x(7, 19, 0));\n    w.put(runtime_words::ldr_x(10, 19, 8));"),
    (STEPS_PUSHED, "macos_arm64-pushed-end_thread", "w.put(runtime_words::mov_reg(0, 3));\n    w.put(runtime_words::dmb_ish());",
     "w.put(runtime_words::mov_reg(0, 4));\n    w.put(runtime_words::dmb_ish());"),
    (STEPS_PUSHED, "macos_arm64-pushed-from_c", "w.put(runtime_words::add_imm(22, SP, SCRATCH_BYTES));",
     "w.put(runtime_words::add_imm(22, SP, SCRATCH_BYTES - 16));"),
    (STEPS_PUSHED, "macos_arm64-pushed-spawn_itself", "put_back(&mut w);\n\n    w.bind(begin);",
     "w.bind(begin);\n    put_back(&mut w);\n"),
]

# Where the solver would only give up: a proof of what the wrong code does, or more steps. So the claim is what is left to fail.
STEPS_ANSWERS = {
    "macos_arm64-words-impl-Words-refer": [
        ("    Adr, B, BCond, Cbnz, Cbz,", "    Adr, B, BCond, Branch26, Cbnz, Cbz,"),
        ("refer-returns known = grind (usual, take_set)", """refer-returns known =
    let same : view known.args.self.new ≡ refer Branch26 known.args.target (view known.args.self.old) =
      grind (usual, take_set) in
    same""")],
    "macos_arm64-pushed-unmap_pages": [
        ("(parts.unmap_pages _) refl grind_qf", "(parts.unmap_pages _) refl (grind_qf steps 12800000)")],
}


def wrong_steps(tree, proof):
    """Rattle prints at most 20 errors, so what a round has judged is right again in the next."""
    keep, left, rounds = OUT + "/wrong", list(WRONG_STEPS), 0
    while left:
        by_file, ats, rounds = {}, [], rounds + 1
        shutil.rmtree(keep, ignore_errors=True)
        subprocess.run(["cp", "-cRp" if sys.platform == "darwin" else "-Rp", proof.out, keep], check=True)
        wrong = Proof(tree, keep)
        for file, goal, old, new in left:
            by_file.setdefault(file, []).append((old, new))
            if goal in STEPS_ANSWERS: by_file.setdefault(STEPS_PROOFS, []).extend(STEPS_ANSWERS[goal])
        try:
            for file, pairs in by_file.items(): ats.append((changed(tree, file, pairs), file))
            wrong.interface("runtime")
            code, said = wrong.contracts("runtime")
            if code: raise Surprise(f"wrong steps: refused before the functions were read:\n{said[:3000]}")
            try: wrong.theorem("runtime")
            except Surprise as e: said = str(e)
            else: raise Surprise(f"accepted, but wrong: {', '.join(goal for _, goal, *_ in left)}")
            refused.keep(OUT + "/said", f"a wrong step in each function, round {rounds}", said)
            found = [refused.judge("error: " + part, text_in(tree)) for part in re.split(r"^.*?error: ", said, flags=re.M)[1:]]
        finally:
            for at, file in ats: os.remove(at); os.symlink(os.path.realpath(f"{HERE}/{file}"), at)
        # An error in a source file names the function, and one in proofs/ its answer.
        own = {goal: [it for it in found if it.claim.startswith(goal + "-") or it.reason.startswith(f"`{goal}` ")] for _, goal, *_ in left}
        for goal, errors in own.items():
            if not errors: continue
            shown = next((it for it in errors if it.shown), None)
            if not shown: raise Surprise(f"{goal}: a wrong step, but its contract isn't refused for that: {errors[0]}")
            print(f"refused in {re.sub(r'[.][a-z]+:[0-9]+$', '', os.path.basename(shown.place))}: a wrong step in {goal}", flush=True)
        after = [it for it in left if not own[it[1]]]
        if len(after) == len(left): raise Surprise(f"no error about any of: {', '.join(own)}\n{said[:3000]}")
        left = after
    shutil.rmtree(keep)
    return len(WRONG_STEPS)


RUNS, PROGRAM = "theorems/specs/Runs.antt", "over/" + B + "codegen/specs/Program.antt"
# What `codegen`'s lemmas must not take. The first is a control.
WRONG_PROGRAMS = [
    ("a comment about whole programs", RUNS, [("-- It is less than x86's", "-- It says less than x86's")], None),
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
    ("a Mac program without the byte routines", "../codegen/src/program.rt", "        tables::object(limits),\n        byte_routines(),\n    ])",
     "        tables::object(limits),\n    ])", "macos_runtime_objects", "`program-macos_runtime_objects` has goals"),
    ("a Mac program whose last object is another", "../codegen/src/program.rt", "&calls, &fills, limits, config)?;\n    objects.append(&mut runtime);\n",
     "&calls, &fills, limits, config)?;\n    if objects.pop().is_some() {\n        objects.push(byte_routines());\n    }\n    objects.append(&mut runtime);\n",
     "with_macos_runtime", "`program-with_macos_runtime` has goals"),
    ("a start that calls the crate's `start`", "../codegen/src/program.rt", 'ItemId::root(main_crate).child("main"));',
     'ItemId::root(main_crate).child("start"));', "declare_main", "`program-declare_main` has goals"),
]


# What is said of macOS's answers, in `arm64_darwin`. Two of the changes are in files of `arm64_theorems`, which has to accept the first.
WRONG_MACOS = [
    ("no barrier before `pthread_create`", "darwin/lemmas/Spawning.antt", [("0x10000282, 0xD5033BBF, 0,", "0x10000282, 0xD503201F, 0,")], "ThreadBarriers"),
    ("no barrier at the new thread's start", "darwin/lemmas/Child.antt", [("child_words = [ 0xD5033BBF,", "child_words = [ 0xD503201F,")], "ThreadBarriers"),
    ("only a comment in `Chosen`", "darwin/lemmas/Chosen.antt", [("-- SPDX-License-Identifier: Apache-2.0\n", "-- SPDX-License-Identifier: Apache-2.0\n-- .\n")], None),
    ("an import may change X19", "theorems/lemmas/InProcess.antt", [("pub kept : (number : ℕ) → 19 ≤ number", "pub kept : (number : ℕ) → 20 ≤ number")], "Answers"),
    ("the looser kernel may give an answer of another form", "darwin/lemmas/Loosest.antt", [
        ("AtCall service before × Returns service before result after", "AtCall service before × Returns service before (negsuc 5) after"), ("from RattleIntegers.Integer use ℤ", "from RattleIntegers.Integer use negsuc, ℤ")], "Loosest"),
    ("the looser kernel may answer another call so", "darwin/lemmas/Loosest.antt", [
        ("× (s.pc ≡ address_of (symbol_of call)) ×", "× (s.pc ≡ address_of (symbol_of maps_pages)) ×")], "Loosest"),
    ("a place of another function is a start of a thread", "darwin/lemmas/Chosen.antt", [
        ("(cond (is_other a) call_of_others (", "(cond (is_other a) to_create ("), ("others_here : chosen a ≡ call_of_others", "others_here : chosen a ≡ to_create"),
        ("isn't call_of_others is refl second", "isn't to_create is refl second")], "Chosen"),
    ("the second step of a mapping stands at an unmapping", "darwin/lemmas/Chosen.antt", [("to_give (cond (eqb first to_take) to_clear (", "to_give (cond (eqb first to_take) to_give (")], "Chosen"),
    ("outside the image stands a NOP", "darwin/lemmas/Chosen.antt", [("(word_there a % 2 ^ 32) (quiet_word (gave_at a))", "(word_there a % 2 ^ 32) 0xD503201F")], "Chosen"),
    ("the import's stand-in is an ordinary word", "darwin/lemmas/Chosen.antt", [
        ("      cond (is_unmap a) to_spoil", "      cond (is_unmap a) 0xD503201F"), ("unmaps_here : chosen a ≡ to_spoil", "unmaps_here : chosen a ≡ 0xD503201F")], "Chosen"),
    ("a function that shows nothing may make an atomic access", "darwin/specs/Chip.antt", [("IsPlain (atomic _) = ⊥", "IsPlain (atomic _) = Unit")], "Silent"),
    ("only a low barrier of the image is kept from standing for a call", "darwin/lemmas/Chosen.antt", [
        ("  is_barrier a = has_code a && eqb (word_there a) 0xD50339BF\n",
         "  is_barrier a = has_code a && (eqb (word_there a) 0xD50339BF && ltb a 0x1000)\n")], "Chosen"),
    # `Turns` meets every premise of `Safe` at once. With a premise that can't be met, or a table that isn't as `Safe` asks, it has to fail.
    ("the table of the turns' memory has all pages as free", "darwin/lemmas/Turns.antt", [
        ("(first.memory.ram a) 1\n", "(first.memory.ram a) 0\n")], "Turns"),
    ("`Safe` asks that the source never mixes sizes and that it does", "theorems/lemmas/Safe.antt", [
        ("    (never_mixes : ¬ MayMix source)\n", "    (never_mixes : (¬ MayMix source) × MayMix source)\n"),
        ("ram as_origin answers_fit never_mixes\n", "ram as_origin answers_fit never_mixes.0\n"),
        ("ram as_origin answers_fit refl never_mixes\n", "ram as_origin answers_fit refl never_mixes.0\n")], "Turns"),
    ("`Safe` asks that the first thread has its stack and has none", "theorems/lemmas/Safe.antt", [
        ("(has_stack : is_some given ≡ true)\n", "(has_stack : (is_some given ≡ true) × (is_some given ≡ false))\n"),
        ("(starts.has_pages a has_stack).0", "(starts.has_pages a has_stack.0).0")], "Turns"),
    ("the new thread's argument is taken from X2", "darwin/lemmas/Starting.antt", [
        ("has_argument = of_asker.has_argument ∙ ap (λ x. x % 2 ^ 64) (passes.passes 3 omega);",
         "has_argument = of_asker.has_argument ∙ ap (λ x. x % 2 ^ 64) (passes.passes 2 omega);")], "Starting"),
    ("a started thread's turn at its gate isn't counted", "darwin/lemmas/Sourced.antt", [("skip_of (suc _) = 1", "skip_of (suc _) = 0")], "Sourced"),
    ("a load is looked for at its slot among the given pieces", "darwin/lemmas/Sourced.antt", [
        ("wide_slot t s = s + more_of word_at start parts cl_graph cl_run cl_is_run cl_ram cl_has cl_known cl_dependency cl_formed cl_allowed\n        size is_size cl_asked all_started t (suc (parts.number t s))",
         "wide_slot t s = s")], "Sourced"),
    ("a byte that no store wrote ends as 0", "darwin/lemmas/Sourced.antt", [
        ("→ (run its_words ram turns).memory a ≡ ram a", "→ (run its_words ram turns).memory a ≡ 0")], "Sourced"),
    ("the example's new thread begins at its argument", "darwin/lemmas/HandedStarts.antt", [
        ("at_routine = sym (ap (λ x. x % 2 ^ 64) asks_routine);", "at_routine = sym (ap (λ x. x % 2 ^ 64) asks_argument);")], "HandedStarts"),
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
        else:
            refused.keep(OUT + "/said", name, said)
            print(f"refused in {module}: {name}", flush=True)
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
    # Each by itself. With several at once, Rattle has left out the error about one of them.
    for name, file, old, new, function, claim in WRONG_CODE:
        wrong = fresh()
        at, own = changed(tree, file, [(old, new)]), with_proof(tree, name)
        code, said = wrong.contracts("codegen")
        if code: raise Surprise(f"{name}: refused before the functions were read:\n{said[:3000]}")
        try: wrong.theorem("codegen")
        except Surprise as e: said = str(e)
        else: raise Surprise(f"accepted, but wrong: {name}")
        counts(tree, name, said)
        back(at, file); own()
        if said.count("\nerror: ") != 1 or claim not in said: raise Surprise(f"{name}: not refused in {claim} alone:\n{said[:6000]}")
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
            else:
                # The control has the same text but for the value, so nothing else can be what is refused.
                refused.keep(OUT + "/said", "a thread local's first value", said)
                print("refused in typing: a thread local's first value", flush=True)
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
        lay_wrong_model(tree)
        proof = Proof(tree, OUT + "/wrong")
        proof.logic()
        for crate in below("arm64_theory") + ["arm64_theory"]:
            proof.interface(crate)
            code, said = proof.contracts(crate)
            if code and crate != "arm64_theory": raise Surprise(f"{crate} was refused:\n{said[:3000]}")
        refused.keep(OUT + "/said", "the wrong model", said)
        missing = not_in_claim(tree, said)
        if missing: raise Surprise(f"the wrong model wasn't refused in {', '.join(missing)}")
        print(f"refused by the proofs: all {len(WRONG_MODEL)}, in {', '.join(sorted(refused_in(said)))}", flush=True)
        shutil.rmtree(tree); shutil.rmtree(OUT + "/wrong")
    return len(WRONG_MODEL) + len(WRONG_RICHER)


def lay_wrong_model(tree):
    """All the errors of WRONG_MODEL, and what goes along with them."""
    changed(tree, EXECUTE, [(old, new) for _, old, new, _ in WRONG_MODEL])
    for file, edits in MODEL_ALONG.values(): changed(tree, file, edits)


def not_in_claim(tree, said):
    """The errors in the model that no error is about in the lemma that MODEL_CLAIMS names, each with that lemma."""
    text_of, found = text_in(tree), set()
    for at, line in re.findall(r"--> (\S*arm64/theory/lemmas/\w+\.antt):(\d+)", said):
        found.add((os.path.basename(at)[:-5], refused.named_at(text_of(at), int(line))))
    return [f"{name}: {module}'s {MODEL_CLAIMS[name]}" for name, *_, module in WRONG_MODEL if (module, MODEL_CLAIMS[name]) not in found]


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
    claims = wrong_theorems(tree, proof)
    races = wrong_races(tree, proof)
    system = wrong_system(tree, proof)
    threads = wrong_threads()
    odd_code(tree, proof)
    word_with_stub(tree, proof)
    field_with_stub(tree, proof)
    programs = wrong_programs(tree, proof)
    routines = wrong_routines(tree, proof) + wrong_steps(tree, proof)
    macos = wrong_macos(tree, proof)
    first_value(tree, proof)
    ordering = order()
    cases = hardware() if sys.platform == "darwin" else 0
    model = wrong_model(slow) if sys.platform == "darwin" else 0
    in_part = [f"{c} ({count - len(gone)} of {count} modules)" for c, (count, gone) in found.items() if gone]
    print(f"{len(THEOREMS)} of {len(found)} crates have their theorems accepted here, and then their types and first values, with no axiom and nothing marked unproved in them. "
          f"Accepted in part: {', '.join(in_part) or 'none'}. "
          f"{words} wrong encodings, {limits} wrong limits of a form and {in_code} in the encoder, {claims} that bring a proof of their own, {races} about several threads on this processor, {threads} wrong thread models, {system} wrong routines that call libSystem, {ordering} wrong variants of order/, {macos} of what is said of macOS's answers, code of one byte, a stub for a NearWord, a reference that may get a stub, {routines} routines that aren't made of words, a thread local's wrong first value, {programs} wrong programs and {model} wrong models are refused, {len(variants.ORDER_ONLY)} that only change the order between threads are accepted, as the theorem says nothing of it. The wrong models are refused "
          f"{'by the proofs too' if slow else 'by this Mac only: --slow asks the proofs'}. {cases} cases agree with this processor.\n"
          f"The {len(rest)} other crates below have only their contracts checked here: {', '.join(rest)}. Nothing of ours reaches them. "
          "Their theorems aren't checked by this script: targets.py checks the library's, and the x86 build's own `theorem` steps the others'. "
          "Those of core, alloc and std leave out the modules that their BUILD.bazel lists as unproved.\n"
          "All of it is about the sources as for x86_64-linux.")


if __name__ == "__main__":
    try: main()
    except Surprise as e: sys.exit(f"FAILED: {e}")
