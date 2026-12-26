#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""prove.py OUT [--wrong] [--from CRATE]: checks what of Quick is for any processor, on ARM64.

It takes $RATTLE and $ANTT, and writes only in OUT, which needs 6 GB. The tree and the steps are ../performs/prove.py's.
--from keeps what an earlier run proved before that crate. --wrong also sees each wrong variant refused, and a changed
comment accepted. `flat`'s take minutes each.

`contracts` reads specs/ and lemmas/ and nothing of the code, so a crate with functions or proofs/ is said to be accepted
only after `theorem`. `flat` is the encoder of Quick, and takes most of the time."""
import os, re, shutil, sys
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import importlib.util
import parts
found = importlib.util.spec_from_file_location("performs", os.path.dirname(HERE) + "/performs/prove.py")
performs = importlib.util.module_from_spec(found)
found.loader.exec_module(performs)
from prove import A, B, CRATES, OUT, Proof, Surprise, below, lay_out

O, C, Q, P = B + "codegen/optimizing/", B + "codegen/common/", B + "codegen/quick/", B + "passes/"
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
lanes_theory {O}theory/lanes core mid wide_run machine std
o3_lanes {C}lanes core x64_refinement o3_rules o3_tracking mid wide_run lanes_theory assembler_theory machine std
o3_words {C}words core x64_refinement o3_rules o3_tracking mid machine goal_lemmas mir std
simplify_theory {O}theory/middle/simplify core ids mid wide_run machine std
walk_theory {O}theory/middle/walk core ids mid wide_run simplify_theory machine std
walk_rules {O}theory/middle/walk_rules core mid wide_run simplify_theory walk_theory machine std_lemmas std
lower_theory {O}theory/lowering/rules core mid wide_run std
lower_kit {O}theory/lowering/kit core mid wide_run lower_theory machine std
lower_ops {O}theory/lowering/ops core mid lower_kit machine std
selected {O}theory/back/selected core ids wide_low mid wide_run cells_theory lanes_theory lower_ops machine std
bits_theory {O}theory/bits core machine std
x64_select_theory {O}x86/theory/select core ids wide_low mid wide_run selected bits_theory cells_theory lanes_theory lower_ops wide_x64_low x64 machine x64_theory std
fallback {B}fallback core base goal_lemmas std
specializer_rules {P}quick-specialize/rules core std
specializer_passes {P}quick-specialize/passes core specializer_rules std
mir_library {B}bodies core foreign layout codegen object base memo encoding goal_lemmas std_lemmas limits mir pool std
resume {P}common/resume core specializer_rules base stack goal_lemmas limits mir std
folded {P}statics/executable core codegen link object inlined mir std
static_loads {P}statics/pass core codegen folded base goal_lemmas std_lemmas mir pool std
base_slices compiler/base/slices core std
specializer {P}quick-specialize core layout recipes mir_library codegen fallback resume specializer_passes specializer_rules folded static_loads base base_slices stack walk goal_lemmas std_lemmas limits mir std
x64_encode {B}x86/encode core parts x64 machine x64_support goal_lemmas std_lemmas std
flat {Q[:-1]} core arm64_leaving layout tables recipes x64_refinement x64_backend o3_graph o3_interface o3_lanes o3_rules o3_tracking o3_words o3_bytes mid wide_run lanes_theory walk_rules x64_layout_theory x64_select_theory flat_emission flat_ir flat_machine flat_rules flat_stages flat_sweeping fallback object specializer_passes specializer_rules specializer assembler assembler_theory parts x64_encode x64 machine x64_theory base base_slices stack walk goal_lemmas std_lemmas limits mir std arm64_processor arm64_theory arm64_performs
evidence {P}common/evidence core goal_lemmas std
lanes {B}build/lanes core layout recipes mir_library codegen x64_backend object evidence base goal_lemmas limits mir pool parallel std
recursion_outcome {P}recursion/outcome core mir std
recursion {P}recursion/pass core recursion_outcome base stack goal_lemmas mir std
inlined {P}common/executable core codegen link linux std
recurred {P}recursion/executable core codegen link inlined recursion_outcome linux mir std
rewrite {P}optimize/rewrite core codegen inlined folded base goal_lemmas limits mir std
pruned {P}prune/executable core codegen x64_refinement link object inlined linux mir std
pruning {P}prune/pass core layout codegen pruned base stack walk goal_lemmas std_lemmas limits mir pool std
one_thread {P}atomics/executable core codegen link inlined pruned linux mir std
plain_atomics {P}atomics/pass core codegen one_thread stack goal_lemmas mir std
apply {P}optimize/apply core layout codegen rewrite folded base goal_lemmas std_lemmas limits mir std
mir_optimizer {P}optimize core layout mir_library codegen x64_backend hooks inlined resume rewrite folded static_loads profile base stack goal_lemmas std_lemmas limits mir pool std
rewrite_theory {B}build/theory core codegen link one_thread inlined rewrite pruned pruning recurred folded linux mir std
optimizing_mir {B}build/optimizing core layout mir_library rewrite_theory codegen one_thread plain_atomics apply rewrite mir_optimizer pruned pruning recurred recursion_outcome recursion folded static_loads profile base goal_lemmas limits mir pool std
mac_objects {B}build/mac core layout recipes mir_library codegen x64_linking lanes inlined rewrite rewrite_theory mir_optimizer profile optimizing_mir object runtime base goal_lemmas limits mir pool std
chosen {B}codegen/chosen core layout codegen x64_backend o3_worker flat fallback base goal_lemmas mir std
""".split("\n"):
    if line: CRATES[line.split()[0]] = line.split()[1:]

# `lanes` compiles a program's functions in parallel, for each of the three generators. `mac_objects` makes a Mac program's
# objects of them. `chosen` is what gives `mac_objects` an optimizing build: O3, then Quick, then the baseline for each function.
GOALS = ("flat_sweeping", "flat_emission", "flat", "lanes", "mac_objects", "chosen")
# Theorems that ../recheck.py also looks up by name. The theorem of a crate without functions says next to nothing about its
# lemmas, so the ones that such a crate is there for are named: what Quick's code does, that its words are what was selected, and
# that the sweeper leaves a program that does the same. `flat_rules` has none like that. Its lemmas are parts of the proofs about
# the functions of `flat`. `flat_machine` has no lemmas, only what the others say. What `folded` says of a whole build isn't read
# for ARM64: see "What Quick leaves out" in ../README.md.
# The crates that O3 shares are in the list of ../performs/prove.py.
NAMED = {"o3_refinement": ["specs.Lemmas.Theorem.o3_is_correct", "specs.Lemmas.Theorem.halves_are_right"],
         "flat_emission": ["specs.Lemmas.Theorem.selected_is_written", "specs.Lemmas.Encoding.Covered.form_is_spelled"],
         "flat_stages": ["specs.Lemmas.Theorem.flat_is_correct", "specs.Lemmas.Theorem.flat_code_is_correct"],
         "flat_sweeping": ["specs.Lemmas.Theorem.shortens"]}

# The libraries about the passes over MIR are a layer of their own over ../layers.py's, so that what is below keeps its results.
PASSES = [(name, P + at) for name, at in (
    ("RattleMirOptimizer", "common/theory"), ("RattleTameRoutines", "common/routines"), ("RattlePruning", "prune/theory"),
    ("RattlePlans", "optimize/plans"), ("RattleStaticReads", "statics/theory"), ("RattleOneThread", "atomics/theory"),
    ("RattleRecursion", "recursion/theory"), ("RattleSpecializer", "quick-specialize/theory"))]
prove, layers = performs.prove, performs.prove.layers
check = performs.check  # contracts, with the interfaces first, or theorem, with typing after it
# Some lemmas about the passes over MIR compose a pass with the theorem about an x86-64 executable, through `beside`, which
# isn't checked on ARM64. These crates are checked in part, without the modules that name it and those that need them:
# left_out.tsv lists them.
for name in ("inlined", "recurred", "pruned", "one_thread", "rewrite_theory"): prove.PARTLY[name] = set()

named, sizes = prove.libraries()
prove.libraries = lambda: (named + [(name, at + "/src") for name, at in PASSES], {**sizes, "passes": len(named) + len(PASSES)})
layers.LAYERS = (*layers.LAYERS, "passes")
in_lower_layer = layers.layer_of


def layer_of(crate, library, build, reads_model):
    """The top layer for a crate that asks for all of the original's logic, and for each that uses such a one here."""
    if crate not in library:
        if os.path.exists(build) and re.search(r'\n    logic = "//compiler:logic"', open(build).read()): return "passes"
        if {"flat", "specializer", "specializer_rules", "specializer_passes"} & {crate, *below(crate)}: return "passes"
    return in_lower_layer(crate, library, build, reads_model)


layers.layer_of = layer_of


def lay_out_all(tree):
    """The tree with the passes' libraries, which only the top layer has."""
    kept = prove.LOGIC
    prove.LOGIC = kept + PASSES
    try: lay_out(tree)
    finally: prove.LOGIC = kept


OVER = "over/" + Q
SCENE, SHOWN = C + "interface/specs/Scene.antt", A + "performs/specs/Shown.antt"
LINES, SELECTED, ALLOCATED = (Q + f"machine/specs/{f}.antt" for f in ("Lines", "Internal/Selected", "Allocated"))
SPELLING, SYMBOLS = Q + "machine/specs/Internal/Spelling.antt", A + "performs/specs/Symbols.antt"
COVERED = Q + "emission/lemmas/Encoding/Covered.antt"
SPREAD, SPREADING = Q + "emission/lemmas/Encoding/Spread.antt", Q + "emission/specs/Spreading.antt"
STRAIGHT = Q + "emission/lemmas/Straight.antt"
REACHING = Q + "emission/lemmas/Encoding/Reaching.antt"
NAMING = "compiler/backend/codegen/optimizing/emission/bytes/lemmas/Naming.antt"
TARGET, OWN, WITNESS, ENTRIES = (Q + f for f in (
    "machine/specs/Target.antt", "emission/lemmas/Own.antt", "emission/lemmas/Witness.antt", "emission/lemmas/Entries.antt"))
# What, the file, its text, the replacement, and the module that refuses it, after its crate if more than one has that name. The first is a control.
# With a list, each place is changed, so that the lemma's text follows and the claim itself is what fails.
WRONG = [
    ("only a comment", LINES, "-- What `Encoder::finish` ensures.", "-- What the encoder's `finish` ensures.", None),
    ("a jump lands 4 bytes off", LINES, "effect (jump to) _ core = some (at (label to) core)", "effect (jump to) _ core = some (at (label to + 4) core)", "Jumps"),
    ("a pop gives one more", LINES, "(set_gpr it.1 r it.0)", "(set_gpr it.1 r (it.0 + 1))", "flat_emission/Own"),
    ("an index of five bytes for each entry", SELECTED, "entry_size * pick", "5 * pick", "flat_emission/Tables"),
    ("RSI among the saved registers", ALLOCATED, "is_among [ 3, 5, 12, 13 ]", "is_among [ 3, 5, 6, 12, 13 ]", "flat_emission/Leaving"),
    ("entries of five bytes, which can't follow each other", TARGET, [(TARGET, "entry_size = 4", "entry_size = 5"),
        (OWN, "→ next ≡ here + 4\n      → Keeps host here (label to)", "→ next ≡ here + 5\n      → Keeps host here (label to)")], None, "Witness"),
    ("two entries of four bytes are said to be impossible", ENTRIES, "here + 5", "here + 4", "flat_emission/Entries"),
    ("a push of X17", OWN, [(OWN, "push_words r = [ move 16 r,", "push_words r = [ move 17 r,"), (OWN, "cpu 16 r here", "cpu 17 r here"),
        (OWN, "(aside 16 (core.gpr r) omega (stands shown))", "(aside 17 (core.gpr r) omega (stands shown))")], None, "Own"),
    ("a pop from X17", OWN, [(OWN, "[ pop_word, move r 16 ]", "[ pop_word, move r 17 ]"),
        (OWN, "(load_bytes core.mem 8 (core.gpr rsp)) _ r 16", "(load_bytes core.mem 8 (core.gpr rsp)) _ r 17")], None, "Own"),
    ("an exchange that loses a register", OWN, [(OWN, "move a b, move b 16 ]", "move a b, move b a ]"),
        (OWN, "(core.gpr a) two b 16 (here + 8)", "(core.gpr a) two b a (here + 8)"),
        (OWN, "two.registers.x 16 % 2 ^ 64 ≡ core.gpr a", "two.registers.x a % 2 ^ 64 ≡ core.gpr a"),
        (OWN, "let apart : eqb 16 a ≡ false = grind_qf only small in\n                  rw (x_two, apart, x) (omega only (well.0 a))", "rw x_two (omega only (well.0 a))")], None, "Own"),
    ("a call that returns to its last word", OWN, [(OWN, "[ below_word r, next_word 3,", "[ below_word r, next_word 2,"),
        (OWN, "use is_call_to, is_next_word, is_pop", "use is_call_to, is_pop"),
        (OWN, "  is_table = refl\n", "  is_table = refl\n\n  is_early : decode (next_word 2) ≡ some (adr 16 8)\n  is_early = refl\n"),
        (OWN, "goes (adr 16 12) second is_next_word.0", "goes (adr 16 8) second is_early")], None, "Own"),
    ("a call that loads the word above", OWN, ("below_word r = 0xF85F8011", "unscaled 17 r 504)", "signed 9 504"),
     ("below_word r = 0xF8400011", "unscaled 17 r 0)", "signed 9 0"), "Own"),
    ("plain code may load any address, and not only the image's", SCENE, "scene.host.setting.image.bytes address ≡ some n → readable", "some n ≡ some n → readable", "o3_refinement/Running"),
    ("a distance is loaded with no right to read the image", SHOWN, "image.bytes address ≡ some n → readable address ≡ true", "image.bytes address ≡ some n → true ≡ true", "o3_bytes/Naming"),
    ("a distance is loaded though memory may not hold it", SHOWN, "image.bytes address ≡ some n → bytes address ≡ n", "image.bytes address ≡ some n → n ≡ n", "o3_bytes/Naming"),
    ("a table that starts one word late", OWN, [(OWN, "table_word = 0x1000008B", "table_word = 0x1000006B"),
        (OWN, "is_table : decode table_word ≡ some (adr 11 16)", "is_table : decode table_word ≡ some (adr 11 12)"),
        (OWN, "goes (adr 11 16) only_one is_table", "goes (adr 11 12) only_one is_table"),
        (OWN, "wrap (cpu.registers.pc + signed 21 16)", "wrap (cpu.registers.pc + signed 21 12)")], None, "Own"),
    ("an address counted from the word after the line", SYMBOLS, [(SYMBOLS, "address_words r = next_word 5", "address_words r = next_word 6"),
        (NAMING, "here 20 3 r distance target (next_word 5) 0x98000071 given is_next_word.1", "here 24 3 r distance target (next_word 6) 0x98000071 given is_next_word.2"),
        (NAMING, "(pc + size < 2 ^ 47)", "(pc + size < 2 ^ 48)")], None, "o3_bytes/Naming"),
    ("a stack check that skips one word less", SYMBOLS, [(SYMBOLS, "(0x54000000 + 6 * 2 ^ 5", "(0x54000000 + 5 * 2 ^ 5"),
        (NAMING, "goes (branch_if (opposite_code c) 6) first (is_branch 6 _", "goes (branch_if (opposite_code c) 5) first (is_branch 5 _"),
        (NAMING, "signed 21 (4 * 6)", "signed 21 (4 * 5)")], None, "o3_bytes/Naming"),
    # The linker may give a `Near` a stub of x86 code, and nothing is known of what that does here: see `Reaches` in assembler/specs/Loaded.antt.
    ("references by x86-64's field, which can get a stub", SPELLING, ("types use Branch26, NearWord,", "field_of _ = NearWord"), ("types use Branch26, Near,", "field_of _ = Near"), "Referring"),
    ("a far jump by one word", SPELLING, "(eqb size 8)", "(eqb size 9)", "flat_emission/Leaping"),
    ("later code may read PF", SPELLING, "claims _ Flag.pf = false", "claims _ Flag.pf = true", "flat_emission/Rights"),
    # x86's atomic addition sets the flags, and LDADDAL sets none.
    ("later code may count on the flags after an atomic access", TARGET, [
        (TARGET, "resting _ = record { is_read = λ _ _. false }", "resting host = host"),
        (Q + "emission/lemmas/Target.antt", "flags = λ _ never. absurd (cc only never)", "flags = shown.flags")], None, "flat_emission/Shared"),
    ("ordinary instructions may lose a flag too", COVERED, "counts (Inst.Sync _ _ _ _) _ = false", "counts (Inst.Sync _ _ _ _) _ = false\ncounts (Inst.Op _ _) _ = false", "flat_emission/Covered"),
    # Without the premise, the marker would have to do what the line does. The proof has nothing against it then.
    ("the marker counts as words", SPELLING, [(SPELLING, "→ ¬ (bytes ≡ refusal)", "→ ¬ (refusal ≡ [])"),
        (REACHING, "_ spelled has_line aligned", "_ spelled _ aligned"), (REACHING, "is_low) has_line has)", "is_low) (λ never. absurd (cc only never)) has)"),
        (COVERED, "λ _ _ _ _ never _. absurd (never same)", "λ _ _ _ _ _ _. absurd (cc only same)")], None, "Covered"),
    ("an entry that lands one word late", WITNESS, [(WITNESS, "branch_word 2", "branch_word 3"), (WITNESS, "omega 0 2 (then word_11", "omega 0 3 (then word_11")], None, "Witness"),
    ("a constant that goes to the lanes from X1", SPREAD, "0x9E670000 + register", "0x9E670020 + register", "flat_emission/Spread"),
    ("a constant of 64 bits in lanes of 32", SPREADING, "0x4E080400 + register * 33", "0x4E040400 + register * 33", "flat_emission/Spread"),
    ("a repeat that goes to V0", SPREADING, "to_all _ register = 0x4E040400 + register * 33", "to_all _ register = 0x4E040400 + register * 32", "flat_emission/Spread"),
    ("a spread's line that says X0 is kept", LINES, [(LINES, "set_vec (set_gpr core 0 (bits % 2 ^ 64)) register", "set_vec core register"),
        (STRAIGHT, "IsWellFormed-set_vec (set_gpr core 0 (bits % 2 ^ 64)) register _\n        (IsWellFormed-set_gpr core 0 _ fits (omega only)) (whole-lt", "IsWellFormed-set_vec core register _\n        fits (whole-lt")], None, "flat_emission/Spread"),
    # The encoder's own code. Its functions are refused by `theorem`, or where their contracts are used.
    ("a store of another register", Q + "src/encode/words.rt", "src: reg(from),\n    });\n}\n\n#[inline(always)]\npub fn store_constant", "src: reg(from ^ 1),\n    });\n}\n\n#[inline(always)]\npub fn store_constant", "Words"),
    ("a set byte that may test a parity", Q + "src/encode/words.rt", "condition == 10 || condition == 11", "condition == 11", "Words"),
    ("lanes with their operands swapped", Q + "src/encode/vectors.rt", "let (by, dst, src) = (whole(code, width), xmm(to), Xm::Xmm { xmm: xmm(from) });", "let (by, dst, src) = (whole(code, width), xmm(from), Xm::Xmm { xmm: xmm(to) });", "Vectors"),
    ("a constant put in another register than X0", Q + "src/encode/vectors.rt", "dst: Reg { n: 0 },\n            value: bits,", "dst: Reg { n: 1 },\n            value: bits,", "Vectors"),
    ("lanes of 32 bits where the line says 64", Q + "src/encode/vectors.rt", "0x4E080400 + to * 33\n    } else {\n        0x4E040400", "0x4E040400 + to * 33\n    } else {\n        0x4E080400", "Vectors"),
    ("a push through X17", Q + "src/encode/control.rt", "out.word(MOVE + SPARE + (own % 16) as u32 * SECOND);", "out.word(MOVE + 17 + (own % 16) as u32 * SECOND);", "Control"),
    ("a jump that is short a little too far", Q + "src/encode/finish.rt", "distance + 4 < SHORT_REACH", "distance < SHORT_REACH + 8", "Finish"),
    ("a condition turned the wrong way", Q + "src/encode/finish.rt", "        4 => 0,\n        5 => 1,", "        4 => 1,\n        5 => 0,", "Finish"),
    ("targets between two words get through", Q + "src/encode/finish.rt", "labels.item(jump.label).bytes % 4 != 0", "labels.item(jump.label).bytes % 2 != 0", "Finish"),
    ("the marker is looked for in half of the code", Q + "src/encode/finish.rt", "for word in 0..bytes.len() / 4 {", "for word in 0..bytes.len() / 8 {", "Finish"),
    ("refused code is handed out all the same", Q + "src/encode.rt", "finish::has_no_refusal(&laid.bytes)", "finish::has_no_refusal(&self.whole)", "Finishing"),
    ("only half of the finished code is looked at for X18 to X29", Q + "src/encode.rt", "arm64_leaving::are_low(&bytes)", "arm64_leaving::are_low(&bytes[..bytes.len() / 2])", "Encode"),
    ("code that may write X18 to X29 is handed out all the same", Q + "src/encode.rt", "        if !is_low {", "        if !is_low && bytes.is_empty() {", "Encode"),
    ("an instruction without words leaves nothing", Q + "src/encode.rt", "        self.four(1);", "        self.four(0);", "Encode"),
    ("a call that pushes nothing", Q + "src/encode/control.rt", "    out.word(NEXT);\n    out.word(PUSH);\n}", "    out.word(NEXT);\n    out.word(0xD503_201F);\n}", "Control"),
    ("the encoder's calls return to their last word", Q + "src/encode/control.rt", "NEXT: u32 = 0x1000_0070", "NEXT: u32 = 0x1000_0050", "Control"),
    ("a call by another field than the lines say", Q + "src/encode/control.rt", "    for_call(out);\n    out.refer(Field::Branch26, symbol);", "    for_call(out);\n    out.refer(Field::NearWord, symbol);", "Control"),
]


def edits_of(variant):
    """Each file that it changes, with the text and the replacement."""
    _, file, old, new, _ = variant
    if new is None: return old
    return [(file, old, new)] if isinstance(old, str) else [(file, *it) for it in zip(old, new, strict=True)]


def changed_by(variant):
    """The crates that build on a file that it changes, in order."""
    again = {c for file, _, _ in edits_of(variant) for c in building_on(file)}
    return [c for c in crates_needed() if c in again]


def building_on(file):
    """The crate that has the file, and each of ours that builds on it, in order. All are checked again, as a crate in
    between that isn't would have the unchanged text, and the refusal would be about that."""
    name = file.removeprefix("over/")
    owner = max((c for c in CRATES if name.startswith(CRATES[c][0] + "/")), key=lambda c: len(CRATES[c][0]))
    return [c for c in dict.fromkeys(c for g in GOALS for c in below(g) + [g]) if owner in below(c) + [c]]


def crates_needed():
    """The crates below the goals and the goals themselves, in the order that they are proved."""
    return list(dict.fromkeys(c for g in GOALS for c in below(g) + [g]))


def refused_by(variant):
    """The crate, the step and the module that have to refuse it, or none for the control, which has to be accepted. It is read from
    the sources. Code is refused by `theorem`, the only step that reads it, and the rest by `contracts`."""
    _, file, _, _, where = variant
    if where is None: return None
    again = changed_by(variant)
    crate, module = where.split("/") if "/" in where else (None, where)
    has = [c for c in again if any(os.path.basename(f) == module + ".antt" for f in sources(c, "specs", "lemmas", "proofs"))]
    if len(has) != 1 and crate not in has: raise Surprise(f"of the crates that build on {file}, these have a module {module}: {has}")
    return crate or has[0], "theorem" if file.endswith(".rt") else "contracts", module


def one_wrong(tree, proof, variant):
    """Tries one of WRONG, and raises Surprise if it is accepted, refused by another step or in another module, or shows nothing.
    It starts from what `contracts` left of the crates below, and reads no theorem of theirs. The control has to be accepted.
    Only what is known of the crates that build on the file is written again, so the rest is only linked."""
    (name, file, *_), want = variant, refused_by(variant)
    keep, again, texts = OUT + "/wrong", changed_by(variant), {}
    for at, was, now in edits_of(variant):
        text = texts.get(at) or open(f"{tree}/rattle/{at}").read()
        if was not in text: raise Surprise(f"{at} has no: {was}")
        texts[at] = text.replace(was, now)
    shutil.rmtree(keep, ignore_errors=True)
    os.makedirs(keep)
    for it in os.listdir(proof.out):
        if it.split(".")[0] not in again: os.symlink(f"{proof.out}/{it}", f"{keep}/{it}"); continue
        prove.subprocess.run(["cp", "-cRp" if sys.platform == "darwin" else "-Rp", f"{proof.out}/{it}", keep], check=True)
    sources = {at: os.readlink(f"{tree}/rattle/{at}") for at in texts}
    said = None
    try:
        for at, text in texts.items():
            os.remove(f"{tree}/rattle/{at}")
            open(f"{tree}/rattle/{at}", "w").write(text)
        other = Proof(tree, keep)
        for crate in again:
            for step in ("contracts", "theorem")[:1 + (crate == "flat")]:
                said = check(other, crate, step)
                if said: break
            if said: break
    finally:
        for at, source in sources.items():
            if os.path.lexists(f"{tree}/rattle/{at}"): os.remove(f"{tree}/rattle/{at}")
            os.symlink(source, f"{tree}/rattle/{at}")
        shutil.rmtree(keep, ignore_errors=True)
    performs.refused.keep(OUT + "/said", name, said)
    found = [m[0].upper() + m[1:] for m in re.findall(r"--> \S*?(\w+)\.(?:antt|rt):\d+", said or "")]
    if bool(said) != bool(want) or (want and want != (crate, step, want[2])) or (want and want[2] not in found):
        raise Surprise(f"{name}: {f'refused by {crate} {step} in {found}' if said else 'accepted'}, not {want or 'accepted'}\n{said or ''}")
    if not want: print(f"accepted: {name}", flush=True); return
    def text_of(at): return texts.get(at) or (open(f"{tree}/rattle/{at}").read() if os.path.exists(f"{tree}/rattle/{at}") else "")
    # Several modules may be refused in one step. The row names the one whose claim the change breaks, so that one is judged.
    errors = re.split(r"^(?=.*?error: )", said, flags=re.M)
    there = "".join(it for it in errors if (at := re.search(r"--> \S*?(\w+)\.(?:antt|rt):\d", it)) and at[1][0].upper() + at[1][1:] == want[2])
    place, reason, shown = performs.refusal(there, file, text_of)
    whole = said.strip().replace("\n", "\n    | ")  # so that whoever has only the log can read it and judge as well
    # A fact that the changed code no longer gives is only a name that is gone. That says nothing of the claim.
    if not shown or "has no field" in reason: raise Surprise(f"NOT SHOWN at {place}: {name}\n    {reason}\n    | {whole}")
    print(f"refused in {want[2]}, at {place}: {name}\n    {reason}\n    | {whole}", flush=True)


def wrong(tree, proof):
    """Tries each, and fails at the end if one of them did."""
    failed = []
    for variant in WRONG:
        try: one_wrong(tree, proof, variant)
        except Surprise as e: failed.append(variant[0]); print(f"FAILED: {e}", flush=True)
    if failed: raise Surprise(f"{len(failed)} of the wrong variants show nothing: {'; '.join(failed)}")


def left_out(proof):
    """How many modules each crate has and which the compiler isn't given, if that is what left_out.tsv here says."""
    parts.RECORD = HERE + "/left_out.tsv"
    found = parts.left_out(proof, CRATES, crates_needed(), GOALS)
    if said := parts.differs(found, OUT, True): raise Surprise(said)
    return found


sources, is_ours = prove.sources, prove.is_ours


def theorems_needed(): return prove.theorems_needed(crates_needed())


def tell(proved, only_stated, originals, found):
    """What was read, so that no crate is said to be accepted by its statements alone."""
    count = lambda crates, *folders: sum(f.endswith(".antt") for c in crates for f in sources(c, *folders))
    both = proved + only_stated
    whole = lambda crates: ", ".join(c for c in crates if not found[c][1]) or "none"
    print(f"accepted by theorem: {whole(proved)}")
    print(f"accepted, with no code: {whole(only_stated)}")
    for c in both + originals:
        if found[c][1]: print(parts.verdict(c, found))
    print(f"only contracts, as nothing of ours reaches them: {', '.join(originals) or 'none'}")
    print(f"read: {count(both, 'specs', 'lemmas')} files of specs/ and lemmas/, {count(proved, 'proofs')} of proofs/", flush=True)


def main():
    start, tries_wrong = performs.asked()
    tree = OUT + "/tree"
    os.makedirs(OUT, exist_ok=True)
    if not start: shutil.rmtree(OUT + "/proved", ignore_errors=True)
    lay_out_all(tree)
    proof = Proof(tree, OUT + "/proved")
    found = left_out(proof)
    proof.logic()
    crates, with_theorem = crates_needed(), theorems_needed()
    proved, only_stated, originals = [], [], []
    for crate in crates[crates.index(start) if start else 0:]:
        for step in ["contracts"] + ["theorem"] * (crate in with_theorem):
            said = check(proof, crate, step)
            if said: raise Surprise(f"{crate} {step} was refused:\n{said[:6000]}")
        (originals if not is_ours(crate) else proved if crate in with_theorem else only_stated).append(crate)
    tell(proved, only_stated, originals, found)
    if tries_wrong: wrong(tree, proof)


if __name__ == "__main__":
    try: main()
    except Surprise as e: sys.exit(f"FAILED: {e}")
