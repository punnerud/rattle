#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""prove.py OUT [--from CRATE] [--wrong [--about FILE...]]: proves the optimizer on ARM64.

It takes $RATTLE and $ANTT, and writes only in OUT, which needs 5 GB. It lays out ../prove.py's tree. Nothing comes from a
cache, but for --from, which keeps what an earlier run proved before that crate. --wrong also sees each wrong variant
refused, in the crate that it names, and a changed comment accepted. With --about it sees only those in
files whose names have one of these words."""
import os, re, shutil, sys
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
WORDS, sys.argv = sys.argv, sys.argv[:2]  # it knows no other arguments
import parts, prove, refused
from prove import A, B, CRATES, OUT, Proof, Surprise, below, lay_out

O = B + "codegen/optimizing/"
for line in f"""
machine {B}x86/machine core std_lemmas std
wide_limits compiler/limits/optimizing core goal_lemmas std
ids {O}ir/ids core machine goal_lemmas std_lemmas std
wide_low {O}ir/low core ids wide_run machine goal_lemmas std_lemmas wide_limits std
cells_theory {O}theory/cells core wide_run std
image_theory {O}theory/back/image core wide_run std
x64 {B}x86/inst core machine goal_lemmas std_lemmas std
x64_support {B}x86/support core x64 machine goal_lemmas std
x64_theory {B}x86/theory/laws core x64 machine std
x64_asm {O}x86/asm core ids wide_run x64 machine goal_lemmas wide_limits std
wide_x64_low {O}x86/low core wide_low wide_run x64 goal_lemmas std
parts {B}x86/encode/parts core x64 machine x64_support goal_lemmas std_lemmas std
x64_layout_theory {O}x86/theory/layout core ids wide_low wide_run cells_theory x64_asm wide_x64_low parts x64 machine x64_support x64_theory std
assembler_theory {B}x86/assembler/theory core object assembler parts x64 machine x64_theory std
arm64_performs {A}performs core goal_lemmas object assembler arm64_decoding arm64_processor arm64_theory arm64_order x64 machine x64_theory std
o3_bytes {O}emission/bytes core image_theory arm64_performs o3_interface wide_run x64_asm object assembler arm64_decoding arm64_processor arm64_theory x64 machine x64_theory std
o3_emission {O}emission/theory core image_theory arm64_performs x64_refinement o3_interface o3_bytes ids wide_low wide_run x64_asm wide_x64_low x64_layout_theory object assembler assembler_theory arm64_decoding arm64_processor arm64_theory x64 machine x64_theory std
refusal {O}ir/refusal core goal_lemmas std
image {O}ir/image core ids refusal wide_run image_theory goal_lemmas std
bits_theory {O}theory/bits core machine std
support {O}support core ids bits_theory machine goal_lemmas std
low_func {O}ir/low_func core ids wide_low support machine goal_lemmas std
abi_theory {O}theory/tables/abi core ids wide_run machine std
x64_assemble_theory {O}x86/theory/assemble core image_theory x64_asm parts x64 machine std
x64_encode {B}x86/encode core parts x64 machine x64_support goal_lemmas std_lemmas std
x64_assemble {O}x86/assemble core ids image refusal wide_run support image_theory x64_asm x64_assemble_theory parts x64_encode x64 machine goal_lemmas std
ids_func {O}ir/ids_func core ids goal_lemmas std_lemmas std
block_order {O}passes/order core ids wide_low low_func goal_lemmas std_lemmas std
equation {O}ir/equation core wide_low goal_lemmas std_lemmas std
alloc_theory {O}theory/back/alloc core equation ids wide_low wide_run machine std
low_pairs {O}ir/low_pairs core equation wide_low low_func alloc_theory machine goal_lemmas std
x64_convention {O}x86/convention core x64 goal_lemmas std
x64_machine {O}x86/target core equation ids wide_low low_func low_pairs support alloc_theory x64_convention wide_x64_low x64 machine x64_support goal_lemmas std_lemmas std
x64_layout {O}x86/layout core ids ids_func wide_low low_func refusal block_order wide_run support abi_theory x64_asm wide_x64_low x64_machine x64_layout_theory parts x64_encode x64 machine x64_support goal_lemmas std_lemmas std
hooks {B}hooks core goal_lemmas std
o3_emit {O}emit core arm64_performs x64_refinement o3_graph o3_interface o3_bytes o3_emission ids image wide_low low_func refusal wide_run support image_theory abi_theory x64_asm x64_assemble x64_layout wide_x64_low x64_machine x64_assemble_theory x64_layout_theory hooks object x64 machine base stack goal_lemmas std
o3_refinement {B}codegen/common/refinement core layout recipes x64_refinement x64_backend o3_graph o3_interface mid wide_run object assembler machine mir std
o3_tracking {B}codegen/common/tracking core layout x64_refinement o3_interface mid wide_run object assembler machine mir std
o3_rules {B}codegen/common/rules core layout x64_refinement x64_backend o3_graph o3_interface o3_refinement o3_tracking mid wide_run object assembler assembler_theory machine mir std
lanes_theory {O}theory/lanes core mid wide_run machine std
o3_lanes {B}codegen/common/lanes core x64_refinement o3_rules o3_tracking mid wide_run lanes_theory assembler_theory machine std
o3_words {B}codegen/common/words core x64_refinement o3_rules o3_tracking mid machine goal_lemmas mir std
o3_homes {O}homes core layout goal_lemmas mir std
to_mid {O}lowering core layout tables recipes x64_refinement x64_backend o3_graph o3_interface o3_lanes o3_rules o3_tracking o3_words o3_homes ids mid wide_run lanes_theory hooks object assembler assembler_theory machine base stack goal_lemmas std_lemmas limits mir access std
equation_func {O}ir/equation_func core equation ids wide_low support machine goal_lemmas wide_limits std
mid_func {O}ir/mid_func core ids mid support lanes_theory machine goal_lemmas std_lemmas std
mid_flow {O}ir/mid_flow core ids mid mid_func support bits_theory goal_lemmas wide_limits std
simplify_theory {O}theory/middle/simplify core ids mid wide_run machine std
mid_pairs {O}ir/mid_pairs core mid mid_func simplify_theory machine goal_lemmas std
check_rename {O}passes/check_rename core equation equation_func ids wide_low mid mid_pairs support simplify_theory machine goal_lemmas std_lemmas std
check_reshape {O}passes/check_reshape core ids mid mid_func mid_pairs support bits_theory simplify_theory machine goal_lemmas std_lemmas std
lower_build {O}theory/lowering/building core ids mid std
lower_theory {O}theory/lowering/rules core mid wide_run std
lower_kit {O}theory/lowering/kit core mid wide_run lower_theory machine std
lower_ops {O}theory/lowering/ops core mid lower_kit machine std
walk_theory {O}theory/middle/walk core ids mid wide_run simplify_theory machine std
walk_rules {O}theory/middle/walk_rules core mid wide_run simplify_theory walk_theory machine std_lemmas std
expand_theory {O}theory/middle/expand core ids mid wide_run bits_theory lower_build simplify_theory walk_theory walk_rules machine std
shallow compiler/base/shallow core stack goal_lemmas std
expand {O}passes/expand core ids mid mid_func refusal wide_run support lanes_theory lower_build lower_kit lower_ops expand_theory simplify_theory walk_theory machine shallow stack goal_lemmas std_lemmas std
idle_theory {O}theory/middle/idle core mid wide_run simplify_theory std
counted_theory {O}theory/middle/counted core mid wide_run idle_theory simplify_theory machine std
loops {O}passes/loops core ids mid mid_flow mid_func support counted_theory idle_theory simplify_theory machine shallow stack goal_lemmas std_lemmas std
selected {O}theory/back/selected core ids wide_low mid wide_run cells_theory lanes_theory lower_ops machine std
select_base {O}passes/select_base core ids ids_func wide_low low_func mid mid_flow mid_func mid_pairs refusal wide_run support selected bits_theory lanes_theory simplify_theory abi_theory machine goal_lemmas std_lemmas std
lower_wordwise {O}theory/lowering/wordwise core lanes_theory lower_ops std
vector_theory {O}theory/middle/vector core ids mid wide_run bits_theory cells_theory lanes_theory lower_build lower_theory expand_theory simplify_theory walk_theory machine std
vector {O}passes/vector core ids mid mid_flow mid_func expand wide_run support bits_theory lanes_theory lower_build lower_kit lower_ops lower_theory lower_wordwise expand_theory simplify_theory vector_theory walk_theory walk_rules machine shallow stack goal_lemmas std_lemmas std
packs_theory {O}theory/middle/packs core mid wide_run lanes_theory lower_theory expand_theory simplify_theory walk_theory machine std
versions_theory {O}theory/middle/versions core mid wide_run simplify_theory walk_theory machine std
pipeline_theory {O}theory/pipeline core mid wide_run expand_theory idle_theory packs_theory simplify_theory versions_theory walk_theory std
simplify {O}passes/simplify core equation_func ids mid mid_flow mid_func refusal check_rename check_reshape expand loops select_base vector wide_run support bits_theory cells_theory lanes_theory lower_build lower_ops expand_theory packs_theory simplify_theory versions_theory walk_theory walk_rules pipeline_theory hooks machine shallow stack goal_lemmas std_lemmas limits wide_limits std
assumed {O}assumed core wide_run simplify_theory std
o3_given {O}emission/given core o3_interface assumed o3_bytes o3_emission wide_low wide_run simplify_theory wide_x64_low object std
register_alloc {O}passes/alloc core ids wide_low low_func refusal support machine goal_lemmas wide_limits std
columns_theory {O}theory/middle/columns core mid wide_run simplify_theory machine std
columns {O}passes/columns core ids mid mid_func check_reshape expand simplify wide_run support columns_theory simplify_theory machine goal_lemmas std
check_alloc {O}passes/check_alloc core equation equation_func ids wide_low low_func low_pairs wide_run support alloc_theory bits_theory abi_theory machine goal_lemmas std
tails {O}passes/tails core equation_func ids wide_low low_func low_pairs support alloc_theory selected machine goal_lemmas std
share {O}passes/share core equation_func ids wide_low low_func low_pairs refusal check_alloc tails wide_run alloc_theory abi_theory machine goal_lemmas std
x64_halves {O}x86/halves core x64 machine goal_lemmas std
x64_double_theory {O}x86/theory/double core equation ids wide_low wide_run alloc_theory x64_halves wide_x64_low x64 machine x64_support x64_theory std
x64_double {O}x86/double core equation equation_func ids wide_low low_func low_pairs refusal check_alloc wide_run support alloc_theory bits_theory abi_theory x64_halves wide_x64_low x64_machine x64_double_theory x64 machine x64_support goal_lemmas wide_limits std
x64_select_theory {O}x86/theory/select core ids wide_low mid wide_run selected bits_theory cells_theory lanes_theory lower_ops wide_x64_low x64 machine x64_theory std
x64_select {O}x86/select core ids wide_low low_func mid mid_flow mid_func refusal select_base wide_run support selected lanes_theory abi_theory x64_convention wide_x64_low x64_machine x64_select_theory x64 machine x64_support x64_theory goal_lemmas std_lemmas std
o3_passes {O}passes core o3_graph assumed equation_func ids wide_low mid mid_func mid_pairs refusal register_alloc columns expand share simplify tails wide_run selected expand_theory simplify_theory abi_theory x64_double x64_layout wide_x64_low x64_select x64_machine x64_double_theory x64_select_theory hooks object x64 machine base goal_lemmas pool std
o3_pipeline {O}pipeline core o3_graph o3_given o3_emit o3_passes x64_layout x64_select_theory object goal_lemmas std
fallback {B}fallback core base goal_lemmas std
o3 {B}codegen/optimizing core layout x64_backend o3_graph o3_interface o3_refinement o3_emit refusal to_mid simplify o3_pipeline fallback object assembler base goal_lemmas limits mir std
""".split("\n"):
    if line: CRATES[line.split()[0]] = line.split()[1:]

GOALS = ("arm64_performs", "o3_bytes", "o3_emission", "o3_emit")
# What stands on them, up to the whole of O3. A wrong word is refused in the goals, so a variant is tried against TOP only if it
# changes TOP's own code.
TOP = "o3"
# Theorems that ../recheck.py also looks up by name. The theorem of a crate without functions says next to nothing about its
# lemmas, so the ones that such a crate is there for are named: what the linked words do, what an assembled function does, that it
# does what the function of Low does, and that steps which match make a right function. `assembler_theory`, `o3_tracking`,
# `o3_rules` and `o3_lanes` have none like that. Theirs are parts of proofs about the functions of other crates.
NAMED = {"arm64_performs": ["specs.Lemmas.Encodes.words_are_sound", "specs.Lemmas.Encodes.syncs_are_sound"],
         "o3_bytes": ["specs.Lemmas.Theorem.relocated_behaves", "specs.Lemmas.Theorem.first_line"],
         "o3_emission": ["specs.Lemmas.Theorem.assembled_is_emitted"],
         "o3_given": ["specs.Lemmas.Joined.assembled_is_optimized"],
         "o3_refinement": ["specs.Lemmas.Theorem.o3_is_correct", "specs.Lemmas.Theorem.halves_are_right"]}
EXAMPLES = tuple(f"emission/bytes/lemmas/{name}.antt" for name in ("Witness", "Looping", "Calling", "Tables"))
OPERATIONS, CONSTANTS = A + "performs/specs/Forms/Operations.antt", A + "performs/specs/Forms/Constants.antt"
RESULTS, WORDS_FOR = A + "performs/lemmas/Operations.antt", A + "performs/specs/Words.antt"
CONDITIONAL = A + "performs/specs/Forms/Conditional.antt"
SIGNS = A + "performs/specs/Forms/Signs.antt"
ZEROS = A + "performs/specs/Forms/Zeros.antt"
CHANGED = A + "performs/specs/Forms/Changed.antt"
CHANGED_LEMMA = A + "performs/lemmas/Changed.antt"
CHANGED_CODE = A + "performs/src/changed.rt"
WRITTEN = A + "performs/specs/Forms/Written.antt"
NARROW = A + "performs/specs/Forms/Narrow.antt"
OPERANDS = A + "performs/specs/Forms/Operands.antt"
UNARY = A + "performs/specs/Forms/Unary.antt"
FORMS, RETURNS = A + "performs/specs/Forms/Integers.antt", A + "performs/lemmas/Returns.antt"
COMMON, SHOWN = A + "performs/specs/Forms/Common.antt", A + "performs/specs/Shown.antt"
CODE, INTEGER_CODE = A + "performs/src/lib.rt", A + "performs/src/integers.rt"
INTEGERS, BEHAVES = A + "performs/lemmas/Integers.antt", O + "emission/bytes/specs/Behaves.antt"
STEPPING = A + "performs/lemmas/Stepping.antt"
BEHAVES, CLOBBERING = O + "emission/bytes/specs/Behaves.antt", O + "emission/theory/lemmas/Calls/Clobbering.antt"
RELOCATED, PROCESSOR = O + "emission/bytes/specs/Relocated.antt", O + "emission/bytes/specs/Processor.antt"
LINKING = O + "emission/bytes/lemmas/Linking.antt"
STUBS_ARE_REFUSED = [(LINKING, "absurd (cc only stub)", "absurd (true≢false (sym stub))"),
                     (LINKING, "from std.List use List,", "from std.Bool use true≢false\nfrom std.List use List,")]
FLAGS = A + "performs/src/flags.rt"
PASS, LISTING = O + "emit/src/encode.rt", O + "emit/src/relocate.rt"
WITNESS, LOOPING = O + "emission/bytes/lemmas/Witness.antt", O + "emission/bytes/lemmas/Looping.antt"
PUSHES = A + "performs/specs/Forms/Pushes.antt"
ADDRESSES = A + "performs/specs/Forms/Addresses.antt"
STORED = A + "performs/specs/Forms/Stored.antt"
SHIFTS = A + "performs/specs/Forms/Shifts.antt"
LANE_SHIFTS, LANE_SHIFT_CODE = A + "performs/specs/Forms/LaneShifts.antt", A + "performs/src/lane_shifts.rt"
PACKING, PACKING_CODE = A + "performs/specs/Forms/Packing.antt", A + "performs/src/packing.rt"
LANES, LANE_LEMMAS = A + "performs/specs/Forms/Lanes.antt", A + "performs/lemmas/Lanes.antt"
VECTORS, VECTOR_CODE = A + "performs/specs/Forms/Vectors.antt", A + "performs/src/vectors.rt"
SCALARS, SCALAR_CODE = A + "performs/specs/Forms/Scalars.antt", A + "performs/src/scalars.rt"
KINDS, KIND_CODE = A + "performs/specs/Forms/Kinds.antt", A + "performs/src/kinds.rt"
PRODUCTS, PRODUCT_CODE = A + "performs/specs/Forms/Products.antt", A + "performs/src/products.rt"
DIVISION, DIVISION_CODE = A + "performs/specs/Forms/Division.antt", A + "performs/src/division.rt"
CALLS = A + "performs/specs/Forms/Calls.antt"
CARRYING, CARRY_CODE = A + "performs/specs/Forms/Carrying.antt", A + "performs/src/carrying.rt"
CARRIED = A + "performs/lemmas/Carrying.antt"
SYMBOLS, SYMBOL_CODE = A + "performs/specs/Symbols.antt", A + "performs/src/symbols.rt"
BRANCHES, BRANCH_CODE = A + "performs/specs/Branches.antt", A + "performs/src/branches.rt"
THEOREM = O + "emission/theory/lemmas/Theorem.antt"
# What, the file, its text, the replacement, and the crate and step that refuse it. The first is a control.
BITS = A + "performs/specs/Forms/Bits.antt"
QUIETLY = A + "performs/specs/Forms/Quietly.antt"
QUIET_CODE = A + "performs/src/quietly.rt"
BITS_CODE = A + "performs/src/bits.rt"
SHIFTS_BY = A + "performs/specs/Forms/ShiftsBy.antt"
BITS_LEMMA, SHIFTS_BY_LEMMA = A + "performs/lemmas/Bits.antt", A + "performs/lemmas/ShiftsBy.antt"
WHOLE_LANES, SCALAR_LEMMAS, FLOAT_ACCESS = (A + f"performs/lemmas/{name}.antt" for name in ("WholeLanes", "Scalars", "FloatAccess"))
PACKED_LEMMAS, PACKED_WORDS, SHIFTING = (A + f"performs/lemmas/{name}.antt" for name in ("PackedLanes", "PackedWords", "ShiftingEach"))
PACKED = A + "performs/specs/Forms/Packed.antt"
MASKS, MASK_CODE = A + "performs/specs/Forms/Masks.antt", A + "performs/src/masks.rt"
LANE_CODE, SHIFT_CODE = A + "performs/src/lanes.rt", A + "performs/src/shifts.rt"
SHIFTS_BY_CODE = A + "performs/src/shifts_by.rt"
COMPARING = A + "performs/lemmas/Comparing.antt"
ADC_ASKS = "_ false = record { runs = λ _ _ _ is. rw is refl; needs = λ _ _ is. rw is refl; origins = λ _ _. refl; asks = λ _ _ read. read"
MEMORY, MEMORY_CODE = A + "performs/specs/Forms/Memory.antt", A + "performs/src/memory.rt"
MEMORY_LEMMA, INDEX_WORDS = A + "performs/lemmas/Memory.antt", A + "performs/lemmas/IndexWords.antt"
COMPILE = O + "src/lib.rt"
WRAPPER = O + "lowering/src/shared/wrapper.rt"
SYNCING, EXCHANGING = A + "performs/specs/Forms/Syncing.antt", A + "performs/lemmas/Exchanging.antt"
WRONG = [
    ("a wrapper and a body are joined without being whole words", COMPILE, "% CODE_UNIT != 0 || body.bytes().len() % CODE_UNIT != 0 {", "% CODE_UNIT == CODE_UNIT {", "o3 theorem"),
    ("a wrapper reads the slot that another thread may be filling with a plain load", WRAPPER, [
        (WRAPPER, "Instruction::load_shared(Rax, at(R10, FIRST_SLOT))", "Mov(Rax, Mem(at(R10, FIRST_SLOT)))"),
        # or the answer would be refused for a name, not for the instruction
        (O + "lowering/proofs/Answers/Shared/Wrapper.antt", "(known.load_shared.ensures.value, known.at.ensures.value) at known.emit.", "known.at.ensures.value at known.emit."),
    ], None, "to_mid theorem"),
    ("only a comment", COMMON, "-- `CFINV`", "-- Only a comment. `CFINV`", None),
    ("the carry isn't inverted after ADDS", OPERATIONS, "0xAB000000) d d m, flip", "0xAB000000) d d m, 0xD503201F", "arm64_performs contracts"),
    ("CMP is CMN", OPERATIONS, "0xEB000000) 31 d m ]", "0xAB000000) 31 d m ]", "arm64_performs contracts"),
    ("CFINV is taken to change nothing", RESULTS, "c = not s.c", "c = s.c", "arm64_performs contracts"),
    ("ADCS is ADDS", CARRYING, "0xFA000000 0xBA000000", "0xFA000000 0xAB000000", "arm64_performs contracts"),
    ("SBCS is SUBS", CARRYING, "0xFA000000 0xBA000000", "0xEB000000 0xBA000000", "arm64_performs contracts"),
    ("SBCS takes CF itself, not its opposite", CARRIED, "(cond subtracts c (not c)) a b % 2 ^ 64", "(not c) a b % 2 ^ 64", "arm64_performs contracts"),
    ("ADCS leaves CF's opposite", CARRIED, "IsRight (flipped (with_flags a b (cond c 1 0) s))", "IsRight (with_flags a b (cond c 1 0) s)", "arm64_performs contracts"),
    ("ADC of a constant needs no flag before it", STEPPING, [
        (STEPPING, "(Op.AluImm AluOp.Adc _ _) = [ Flag.cf ]", "(Op.AluImm AluOp.Adc _ _) = []"),
        # or it would be refused for a field that is gone; so what is known about the flag, now nothing, meets the claim
        *((CARRIED, f"{by} {ADC_ASKS}.0", f"{by} {ADC_ASKS}") for by in ("by_64", "by_32")),
    ], None, "arm64_performs contracts"),
    ("the encoder leaves out the last CFINV of ADC", CARRY_CODE, "(false, true) => three(FLIP, word, FLIP)", "(false, true) => two(FLIP, word)", "arm64_performs theorem"),
    ("the encoder writes SBCS of 64 bits for one of 32", CARRY_CODE, "(false, true) => 0x7A000000", "(false, true) => 0xFA000000", "arm64_performs theorem"),
    ("a return through X17", RETURNS, "[ pop_word, 0xD61F0200 ]", "[ pop_word, 0xD61F0220 ]", "arm64_performs contracts"),
    ("what is only writable may be read", SHOWN, "permission_for true _ true = Permission.writable", "permission_for true _ _ = Permission.writable", "arm64_performs contracts"),
    ("the last register isn't shown", SHOWN, "pub gpr : (n : ℕ) → n < 16", "pub gpr : (n : ℕ) → n < 15", "arm64_performs contracts"),
    ("the encoder writes SUB for ADD", INTEGER_CODE, "one(onto(wide, 0x8B000000, d, m))", "one(onto(wide, 0xCB000000, d, m))", "arm64_performs theorem"),
    ("an operation on 32 bits has the word for 64", OPERATIONS, "at_width wide opcode = cond wide opcode (opcode - 2 ^ 31)", "at_width wide opcode = opcode", "arm64_performs contracts"),
    ("OR's flags aren't tested", OPERATIONS, "0xAA000000) d d m, zero_test wide d", "0xAA000000) d d m, 0xD503201F", "arm64_performs contracts"),
    ("a comparison writes its register", OPERATIONS, "0xEB000000) 31 d m ]", "0xEB000000) d d m ]", "arm64_performs contracts"),
    ("TEST of two registers tests the first", OPERATIONS, "17 a m, zero_test wide 17", "17 a m, zero_test wide a", "arm64_performs contracts"),
    ("the second part of a constant goes where the first did", CONSTANTS, "part_word 0xF2800000 t value 1 ]) (\n        cond", "part_word 0xF2800000 t value 0 ]) (\n        cond", "arm64_performs contracts"),
    ("a negative constant isn't inverted", CONSTANTS, "part_word 0x92800000 t (2 ^ 64 - 1 - value) 0 ]", "part_word 0x92800000 t value 0 ]", "arm64_performs contracts"),
    ("a constant goes in a register of the program's", CONSTANTS, "part_word 0xD2800000 t value 0 ])", "part_word 0xD2800000 15 value 0 ])", "arm64_performs contracts"),
    ("TEST is said to leave the flags", WORDS_FOR, "operation_origin _ (Op.Test _ _ _) f = after_integers f", "operation_origin _ (Op.Test _ _ _) f = Origin.kept", "arm64_performs contracts"),
    ("the encoder takes MOVN for one more constant", INTEGER_CODE, "value >= 0xFFFFFFFFFFFF0000", "value >= 0xFFFFFFFFFFFEFFFF", "arm64_performs theorem"),
    ("CF is said to be kept over INC", UNARY, "after_one Flag.cf = Origin.lost", "after_one Flag.cf = Origin.kept", "arm64_performs contracts"),
    ("a constant of thirteen bits goes in twelve", OPERATIONS, "is_short AluOp.Add value = ltb value 4096", "is_short AluOp.Add value = ltb value 8192", "arm64_performs contracts"),
    ("NEG takes zero from the register", UNARY, "0xCB000000)) d 31 d ]", "0xCB000000)) d d 31 ]", "arm64_performs contracts"),
    ("NOT is MOV", UNARY, "0xAA200000", "0xAA000000", "arm64_performs contracts"),
    ("a comparison takes memory for the right side", OPERANDS, "(operation_words wide true AluOp.Cmp 17 n.n)", "(operation_words wide true AluOp.Cmp n.n 17)", "arm64_performs contracts"),
    ("an operand of 32 bits is loaded with 64", OPERANDS, "operand_log wide = cond wide 3 2", "operand_log wide = cond wide 3 3", "arm64_performs contracts"),
    ("the operand is loaded without its address", OPERANDS, "some (way.before ++ access_word", "some (access_word", "arm64_performs contracts"),
    ("an addition to memory has the words of a comparison", OPERANDS, "[ AluOp.Cmp ↦ own | _ ↦ none ]", "[ AluOp.Cmp ↦ own | _ ↦ own ]", "arm64_performs contracts"),
    ("the encoder loads 64 bits for 32", A + "performs/src/operands.rt", "if wide { 3 } else { 2 }", "if wide { 3 } else { 3 }", "arm64_performs theorem"),
    ("CMOV takes the other register", CONDITIONAL, "0x1A800000) d n d", "0x1A800000) d d n", "arm64_performs contracts"),
    ("CMOV on 32 bits has the word for 64", CONDITIONAL, "0x9A800000 0x1A800000", "0x9A800000 0x9A800000", "arm64_performs contracts"),
    ("SET answers the opposite", CONDITIONAL, "answer_word (opposite_code c)", "answer_word (code_of c)", "arm64_performs contracts"),
    ("SET clears what is above the byte", CONDITIONAL, "0xB3401E20 + d", "0xD3401E20 + d", "arm64_performs contracts"),
    ("the encoder's SET answers the opposite", A + "performs/src/conditional.rt", "opposite(cond) * 0x1000", "code_of(cond) * 0x1000", "arm64_performs theorem"),
    ("CMOV from memory selects X16", CONDITIONAL, "(code_of c) d.n 17", "(code_of c) d.n 16", "arm64_performs contracts"),
    ("CMOV of 32 bits loads 64", CONDITIONAL, "fetched (operand_log (is_long s))", "fetched (operand_log true)", "arm64_performs contracts"),
    ("MOVSXD spreads bit 15", SIGNS, "top_bit Part.word = 31", "top_bit Part.word = 15", "arm64_performs contracts"),
    ("MOVSX clears what is above", SIGNS, "0x93400000 + top_bit", "0xD3400000 + top_bit", "arm64_performs contracts"),
    ("MOVSX of 16 bits loads 8", SIGNS, "part_width Part.half = Width.W16", "part_width Part.half = Width.W8", "arm64_performs contracts"),
    ("the encoder's MOVSXD loads 16 bits", A + "performs/src/signs.rt", "spread(2, 31,", "spread(1, 31,", "arm64_performs theorem"),
    ("MOVZX keeps what is above", ZEROS, "0xD3400000 + top_bit", "0xB3400000 + top_bit", "arm64_performs contracts"),
    ("MOV of 32 bits moves 16", ZEROS, "Size.S32 d (Rm.Reg n) = zero_words Part.word", "Size.S32 d (Rm.Reg n) = zero_words Part.half", "arm64_performs contracts"),
    ("the encoder's MOVZX of 8 bits takes 16", A + "performs/src/zeros.rt", "Narrow::N8 => clear(7,", "Narrow::N8 => clear(15,", "arm64_performs theorem"),
    ("INC of memory stores nothing", WRITTEN, "(own ++ [ access_word 0x38000000 log 17 way.from way.offset ])", "own", "arm64_performs contracts"),
    ("DEC of memory adds", WRITTEN, "UnaryOp.Dec w (Rm.Mem place) = by_one_written sets true", "UnaryOp.Dec w (Rm.Mem place) = by_one_written sets false", "arm64_performs contracts"),
    ("INC of memory stores X16", WRITTEN, "0x38000000 log 17", "0x38000000 log 16", "arm64_performs contracts"),
    ("the encoder's INC of memory loads again", A + "performs/src/written.rt", "let store = 0x38000000", "let store = 0x38400000", "arm64_performs theorem"),
    ("8 bits move up as far as 16", NARROW, "above byte = cond byte 24 16", "above byte = cond byte 16 16", "arm64_performs contracts"),
    ("the right side doesn't move up", NARROW, "0x6B000000 31 n m + above byte * 2 ^ 10", "0x6B000000 31 n m", "arm64_performs contracts"),
    ("the left side goes over the right", NARROW, "(narrow_compare byte 16 d.n 17)", "(narrow_compare byte 17 d.n 17)", "arm64_performs contracts"),
    ("zero is taken from X16", NARROW, "(some (narrow_compare byte 17 a 31))", "(some (narrow_compare byte 17 a 16))", "arm64_performs contracts"),
    ("a test doesn't move its result up", NARROW, "raise_word byte 17 17, zero_test false 17", "zero_test false 17", "arm64_performs contracts"),
    ("the encoder moves 8 bits up as far as 16", A + "performs/src/narrow.rt", "if byte { 0x6000 }", "if byte { 0x4000 }", "arm64_performs theorem"),
    ("the encoder forgets a constant's width", INTEGER_CODE, "Imm::I32 { bits } => (false,", "Imm::I32 { bits } => (true,", "arm64_performs theorem"),
    ("the encoder answers where it has no words", CODE, "        return None;\n    };\n    store::put_both", "        return Some(at);\n    };\n    store::put_both", "arm64_performs theorem"),
    ("a jump lands 4 bytes off", BEHAVES, "some (at (label to.id) core)", "some (at (label to.id + 4) core)", "o3_bytes contracts"),
    ("labels stand where lines do", THEOREM, "label = label_address it.relocated entry", "label = line_address it.relocated entry", "o3_emission contracts"),
    ("RET takes no account of the flags", STEPPING, [
        (STEPPING, "LeavesFlags host Inst.Ret here = LeavesAll host here", "LeavesFlags host Inst.Ret here = Unit"),
        (A + "performs/lemmas/Returns.antt", "(site.flags.leaves _ f is_read)", "site.flags.leaves"),
    ], None, "arm64_performs contracts"),
    ("a sum's parity is read later", WITNESS, "flags at Flag.cf = leb 8 at", "flags at Flag.pf = leb 8 at", "o3_bytes contracts"),
    ("a jump goes where a flag is read that isn't right", RELOCATED, "Carries (record { is_read = flags }) at (label to.id)", "Carries (record { is_read = flags }) at at", "o3_bytes contracts"),
    ("JA goes where JBE does", COMMON, "code_of Cond.A = 8", "code_of Cond.A = 9", "arm64_performs contracts"),
    ("JP tests the sign", COMMON, "code_of Cond.P = 6", "code_of Cond.P = 4", "arm64_performs contracts"),
    ("a long branch skips no jump", BRANCHES, "(opposite_code c) at (at + 8)", "(opposite_code c) at (at + 4)", "arm64_performs contracts"),
    ("a branch reaches twice as far", BRANCHES, "short_reach = 2 ^ 20", "short_reach = 2 ^ 21", "arm64_performs contracts"),
    ("a jump may go to half a word", BRANCHES, "pub is_aligned : to % 4 ≡ 0", "pub is_aligned : to % 2 ≡ 0", "arm64_performs contracts"),
    ("a branch reads a flag that nobody promised", BRANCHES, "pub reads : AreRead host here (tested c)", "pub reads : Unit {0}", "arm64_performs contracts"),
    ("BR takes no account of the flags", STEPPING, [
        (STEPPING, "LeavesFlags host (Inst.JmpTo _) here = LeavesAll host here", "LeavesFlags host (Inst.JmpTo _) here = Unit"),
        (A + "performs/lemmas/Jumps.antt", "(site.flags.leaves _ f is_read)", "site.flags.leaves"),
    ], None, "arm64_performs contracts"),
    ("PUSH stores another register", PUSHES, "[ copy_word 16 r.n, push_word ]", "[ copy_word 17 r.n, push_word ]", "arm64_performs contracts"),
    ("PUSH moves X4 before it reads it", PUSHES, "[ copy_word 16 r.n, push_word ]", "[ push_word, copy_word 16 r.n ]", "arm64_performs contracts"),
    ("POP gives X17", PUSHES, "[ pop_word, copy_word r.n 16 ]", "[ pop_word, copy_word r.n 17 ]", "arm64_performs contracts"),
    ("the encoder's POP pushes", CODE, "two(0xF8408490, 0xAA1003E0", "two(0xF81F8C90, 0xAA1003E0", "arm64_performs theorem"),
    ("UD2 is NOP", A + "performs/specs/Forms/Traps.antt", "trap_word = 0", "trap_word = 0xD503201F", "arm64_performs contracts"),
    ("the encoder's UD2 is NOP", CODE, "Inst::Ud2 => one(0)", "Inst::Ud2 => one(0xD503201F)", "arm64_performs theorem"),
    ("PAUSE changes a register", A + "performs/specs/Forms/Syncing.antt", "0xD503203F", "0xAA0103E0", "arm64_performs contracts"),
    ("the encoder's PAUSE is NOP", CODE, "Inst::Pause => one(0xD503203F)", "Inst::Pause => one(0xD503201F)", "arm64_performs theorem"),
    ("an atomic load reads 8 bits", A + "performs/specs/Forms/Syncing.antt", "0x08DFFC00 + log * 2 ^ 30", "0x08DFFC00 + 0 * log * 2 ^ 30", "arm64_performs contracts"),
    ("an atomic load reads another register's place", A + "performs/specs/Forms/Syncing.antt", "2 ^ 30 + 16 * 2 ^ 5 + t", "2 ^ 30 + 17 * 2 ^ 5 + t", "arm64_performs contracts"),
    ("an atomic load is STLR", A + "performs/specs/Forms/Syncing.antt", "0x08DFFC00", "0x089FFC00", "arm64_performs contracts"),
    ("an atomic load forgets its offset", A + "performs/specs/Forms/Syncing.antt", "near_word true 16 way.from way.offset", "near_word true 16 way.from 0", "arm64_performs contracts"),
    ("the encoder's atomic load is STLR", A + "performs/src/syncing.rt", "0x08DFFE00", "0x089FFE00", "arm64_performs theorem"),
    ("an atomic store is LDAR", A + "performs/specs/Forms/Syncing.antt", "release_word log t = 0x089FFC00", "release_word log t = 0x08DFFC00", "arm64_performs contracts"),
    ("an atomic store has 8 bits", A + "performs/specs/Forms/Syncing.antt", "0x089FFC00 + log * 2 ^ 30", "0x089FFC00 + 0 * log * 2 ^ 30", "arm64_performs contracts"),
    ("an atomic swap is LDADDAL", A + "performs/specs/Forms/Syncing.antt", "update_words 0x38E08000 w place r", "update_words 0x38E00000 w place r", "arm64_performs contracts"),
    ("an atomic addition is SWPAL", A + "performs/specs/Forms/Syncing.antt", "update_words 0x38E00000 w place r", "update_words 0x38E08000 w place r", "arm64_performs contracts"),
    ("an update stores another register", A + "performs/specs/Forms/Syncing.antt", "t * 2 ^ 16 + 16 * 2 ^ 5 + t", "17 * 2 ^ 16 + 16 * 2 ^ 5 + t", "arm64_performs contracts"),
    ("an update of 32 bits has 64", A + "performs/specs/Forms/Syncing.antt", "[ update_word opcode 2 r.n ]", "[ update_word opcode 3 r.n ]", "arm64_performs contracts"),
    ("an atomic addition keeps its flags", A + "performs/specs/Words.antt", "origin _ (Inst.Sync SyncOp.Add _ _ _) _ = Origin.lost", "origin _ (Inst.Sync SyncOp.Add _ _ _) _ = Origin.kept", "arm64_performs contracts"),
    ("the encoder swaps 16 bits", A + "performs/src/syncing.rt", "SyncOp::Swap if log >= 2", "SyncOp::Swap if log >= 1", "arm64_performs theorem"),
    ("the encoder's atomic addition is SWPAL", A + "performs/src/syncing.rt", "0x38E00200", "0x38E08200", "arm64_performs theorem"),
    ("a compare-exchange compares with X16", A + "performs/specs/Forms/Syncing.antt", "cond wide 3 2 * 2 ^ 30 + 17 * 2 ^ 16", "cond wide 3 2 * 2 ^ 30 + 16 * 2 ^ 16", "arm64_performs contracts"),
    ("a compare-exchange of 32 bits has 64", A + "performs/specs/Forms/Syncing.antt", "cond wide 3 2 * 2 ^ 30", "3 * 2 ^ 30", "arm64_performs contracts"),
    # To one thread both do the same as the right words. The proof follows them, but the chip asks for the barrier.
    ("the barrier only where the CASAL fails", EXCHANGING, [
        (SYNCING, """  0xD50339BF,
  three_registers (at_width wide 0xEB000000) 31 0 17,
  0x54000040,
""",
         """  three_registers (at_width wide 0xEB000000) 31 0 17,
  0x54000060,
  0xD50339BF,
"""),
        (EXCHANGING, "judging wide = [ 0xD50339BF, three_registers (at_width wide 0xEB000000) 31 0 17, 0x54000040, 0xAA1103E0 ]",
         "judging wide = [ three_registers (at_width wide 0xEB000000) 31 0 17, 0x54000060, 0xD50339BF, 0xAA1103E0 ]"),
        (EXCHANGING, "branches : decode 0x54000040 ≡ some (branch_if 0 2)",
         "branches : decode 0x54000060 ≡ some (branch_if 0 3)"),
        (EXCHANGING, """  -- After the access: the barrier, and then two steps where the numbers were equal and three where they weren't.
  settles_either_way :
      (same ≡ true → Then (with_pc (now.pc + 16) (judged wide now)))
      → (same ≡ false → Then (with_pc (now.pc + 16) (moved 0 17 (judged wide now))))
      → Quietly arm64_chip image Then now
  settles_either_way made failed = elim words [
    | then bar (then compare (then branch (then move _))) ↦
      let plain = loud_is_plain 31 0 17 wide true in
      waits_once image Then now held (richer Richer.barrier) bar sizes.0 bars refl refl
        (λ bytes. ap (λ pc. record { registers = with_pc pc now; bytes = bytes }) (omega only sizes))
        (waits_once image Then held s (loud wide true 31 0 17) (here compare (omega only [])) (omega only sizes)
          (is_loud 31 0 17 wide true omega) plain.0
          (plain.1 held) (λ bytes. loud_runs 31 0 17 wide true (record { registers = held; bytes = bytes }))
          (by_test same
            (λ equal.
              waits_once image Then s (with_pc (now.pc + 16) s) (branch_if 0 2) (here branch (omega only s_at)) (omega only (s_at, sizes))
                branches refl refl
                (λ bytes. ap (λ pc. record { registers = with_pc pc s; bytes = bytes }) (grind_qf only (is_here, equal, s_at, sizes)))
                (settles (subst⁻¹ Then as_before (made equal))))
            λ differs.
              waits_once image Then s (with_pc (now.pc + 12) s) (branch_if 0 2) (here branch (omega only s_at)) (omega only (s_at, sizes))
                branches refl refl
                (λ bytes. ap (λ pc. record { registers = with_pc pc s; bytes = bytes }) (grind_qf only (is_here, differs, s_at, sizes)))
                (waits_once image Then (with_pc (now.pc + 12) s) (with_pc (now.pc + 16) (moved 0 17 s)) (logic orr 0 31 17)
                  (here move (omega only [])) (omega only sizes) moves_out refl refl
                  (λ bytes. ap (λ pc. record { registers = with_pc pc (moved 0 17 s); bytes = bytes }) (omega only sizes))
                  (settles (subst⁻¹ (λ s. Then (with_pc (now.pc + 16) (moved 0 17 s))) as_before (failed differs))))))
  ]
    where
      held : Registers
      held = with_pc (now.pc + 4) now

      s : Registers
      s = judged wide held

      as_before : with_pc (now.pc + 16) s ≡ with_pc (now.pc + 16) (judged wide now)
      as_before = judged_anywhere wide now (now.pc + 4) (now.pc + 16)

      is_here : s.z ≡ same
      is_here = ap (λ (s : Registers). s.z) as_before ∙ is_same

      s_at : s.pc ≡ now.pc + 8
      s_at = omega only sizes

      here : {word a b : ℕ} → HasWord image a word → b ≡ a → HasWord image b word
      here {word} has is = subst⁻¹ (λ at. HasWord image at word) is has
""",
         """  -- After the access: two steps where the numbers were equal, and four where they weren't.
  settles_either_way :
      (same ≡ true → Then (with_pc (now.pc + 16) (judged wide now)))
      → (same ≡ false → Then (with_pc (now.pc + 16) (moved 0 17 (judged wide now))))
      → Quietly arm64_chip image Then now
  settles_either_way made failed = elim words [
    | then compare (then branch (then bar (then move _))) ↦
      let plain = loud_is_plain 31 0 17 wide true in
      waits_once image Then now s (loud wide true 31 0 17) compare sizes.0 (is_loud 31 0 17 wide true omega) plain.0
        (plain.1 now) (λ bytes. loud_runs 31 0 17 wide true (record { registers = now; bytes = bytes }))
        (by_test same
          (λ equal.
            waits_once image Then s (with_pc (now.pc + 16) s) (branch_if 0 3) (here branch (omega only s_at)) (omega only (s_at, sizes))
              branches refl refl
              (λ bytes. ap (λ pc. record { registers = with_pc pc s; bytes = bytes }) (grind_qf only (is_same, equal, s_at, sizes)))
              (settles (made equal)))
          λ differs.
            waits_once image Then s (with_pc (now.pc + 8) s) (branch_if 0 3) (here branch (omega only s_at)) (omega only (s_at, sizes))
              branches refl refl
              (λ bytes. ap (λ pc. record { registers = with_pc pc s; bytes = bytes }) (grind_qf only (is_same, differs, s_at, sizes)))
              (waits_once image Then (with_pc (now.pc + 8) s) (with_pc (now.pc + 12) s) (richer Richer.barrier)
                (here bar (omega only [])) (omega only sizes) bars refl refl
                (λ bytes. ap (λ pc. record { registers = with_pc pc s; bytes = bytes }) (omega only sizes))
                (waits_once image Then (with_pc (now.pc + 12) s) (with_pc (now.pc + 16) (moved 0 17 s)) (logic orr 0 31 17)
                  (here move (omega only [])) (omega only sizes) moves_out refl refl
                  (λ bytes. ap (λ pc. record { registers = with_pc pc (moved 0 17 s); bytes = bytes }) (omega only sizes))
                  (settles (failed differs)))))
  ]
    where
      s : Registers
      s = judged wide now

      s_at : s.pc ≡ now.pc + 4
      s_at = omega only sizes

      here : {word a b : ℕ} → HasWord image a word → b ≡ a → HasWord image b word
      here {word} has is = subst⁻¹ (λ at. HasWord image at word) is has
"""),
    ], None, "arm64_performs contracts", "follows_it"),
    ("a NOP for the barrier after a CASAL", EXCHANGING, [
        (SYNCING, """  0xD50339BF,
""",
         """  0xD503201F,
"""),
        (EXCHANGING, "judging wide = [ 0xD50339BF, three_registers (at_width wide 0xEB000000) 31 0 17, 0x54000040, 0xAA1103E0 ]",
         "judging wide = [ 0xD503201F, three_registers (at_width wide 0xEB000000) 31 0 17, 0x54000040, 0xAA1103E0 ]"),
        (EXCHANGING, "bars : decode 0xD50339BF ≡ some (richer Richer.barrier)",
         "bars : decode 0xD503201F ≡ some hint"),
        (EXCHANGING, "held (richer Richer.barrier) bar",
         "held hint bar"),
        (EXCHANGING, "use Instr, branch_if, casal, decode, decode_more, logic",
         "use Instr, branch_if, casal, decode, decode_more, hint, logic"),
    ], None, "arm64_performs contracts", "follows_it"),
    ("a compare-exchange always writes X0", A + "performs/specs/Forms/Syncing.antt", "  0x54000040,", "  0x54000020,", "arm64_performs contracts"),
    ("a compare-exchange never writes X0", A + "performs/specs/Forms/Syncing.antt", "  0xAA1103E0,", "  0xAA1103F1,", "arm64_performs contracts"),
    ("a compare-exchange compares 64 bits of 32", A + "performs/specs/Forms/Syncing.antt", "three_registers (at_width wide 0xEB000000) 31 0 17", "three_registers 0xEB000000 31 0 17", "arm64_performs contracts"),
    ("the encoder's compare-exchange orders nothing where it fails", A + "performs/src/syncing.rt", "0xD50339BF", "0xD503201F", "arm64_performs theorem"),
    ("LEA adds an offset that it should subtract", ADDRESSES, "(not (is_up offset)) false d n", "false false d n", "arm64_performs contracts"),
    ("LEA of 32 bits gives 64, and of 64 bits 32", ADDRESSES, "short_word wide (not", "short_word (not wide) (not", "arm64_performs contracts"),
    ("the encoder's LEA forgets the sign", A + "performs/src/addresses.rt", "short(wide, !is_up,", "short(wide, false,", "arm64_performs theorem"),
    ("a stored constant is in the address's register", STORED, "31 17", "31 16", "arm64_performs contracts"),
    ("a constant goes in X16, and X17 is stored", STORED, "load_words_to 17 value", "load_words_to 16 value", "arm64_performs contracts"),
    ("a store of a 16-bit constant writes 32", STORED, "imm_log (Imm.I16 _) = 1", "imm_log (Imm.I16 _) = 2", "arm64_performs contracts"),
    ("the encoder stores zero from X17", A + "performs/src/stored.rt", "store(log, 31, place)", "store(log, 17, place)", "arm64_performs theorem"),
    ("SHL takes the wrong end", SHIFTS, "= places wide - count", "= count", "arm64_performs contracts"),
    ("SHR takes in digits of X30", SHIFTS, "zeros = 31", "zeros = 30", "arm64_performs contracts"),
    ("a count goes up to 64 on 32 bits", SHIFTS, "places wide = cond wide 64 32", "places wide = 64", "arm64_performs contracts"),
    ("a shift by zero places sets the flags", SHIFTS, "not (eqb (count % places wide) 0)", "not (eqb (count % places wide) 64)", "arm64_performs contracts"),
    ("CF after a shift is the digit beside the last one out", SHIFTS, "but_one count = count - 1", "but_one count = count", "arm64_performs contracts"),
    ("OF after a shift down is the highest of 64 digits, also with 32", SHIFTS, "high_place = 31", "high_place = 63", "arm64_performs contracts"),
    ("the encoder's shift isn't tested", A + "performs/src/shifts.rt", "if sets { loud(wide, op, d, by) } else { spell::alone(quiet(wide, op, d, by)) }", "spell::alone(quiet(wide, op, d, by))", "arm64_performs theorem"),
    ("a call returns to its last word", CALLS, "[ next_word 3, push_word", "[ next_word 2, push_word", "arm64_performs contracts"),
    ("a call jumps before it pushes", CALLS, "push_word, branch_to r.n ]", "branch_to r.n, push_word ]", "arm64_performs contracts"),
    ("a call takes its target from the moved stack pointer", CALLS, [
        (CALLS, "is_ours r.n && not (eqb r.n 4)", "is_ours r.n && not (eqb r.n 5)"),
        (A + "performs/lemmas/Calls.antt", "(is_ours r.n) (not (eqb r.n 4)) fits", "(is_ours r.n) (not (eqb r.n 5)) fits"),
    ], None, "arm64_performs contracts"),
    ("128 bits move from the wrong register", VECTORS, "d.n n.n n.n ]) none\n\n-- `LDUR", "d.n n.n d.n ]) none\n\n-- `LDUR", "arm64_performs contracts"),
    ("a load of 128 bits is a store", VECTORS, "load_quad = 0x3CC00000", "load_quad = 0x3C800000", "arm64_performs contracts"),
    ("the exclusive or of two registers is an OR", LANES, [
        (LANES, "= some 0x6E201C00", "= some 0x4EA01C00"),
        (LANE_LEMMAS, "(three_registers 0x6E201C00 d a b)", "(three_registers 0x4EA01C00 d a b)"),
        (LANE_LEMMAS, "Richer.Whole.eor d a b", "Richer.Whole.orr d a b"),
        (LANE_LEMMAS, "is_eor d a b", "is_orr d a b"),
    ], None, "arm64_performs contracts"),
    ("ANDNPS clears in the other operand", LANES, [
        (LANES, "(some 0x4E601C00) d second first", "(some 0x4E601C00) d first second"),
        (LANE_LEMMAS, "(three_registers 0x4E601C00 d b a)", "(three_registers 0x4E601C00 d a b)"),
        (LANE_LEMMAS, "Richer.Whole.bic d b a", "Richer.Whole.bic d a b"),
        (LANE_LEMMAS, "is_bic d b a", "is_bic d a b"),
    ], None, "arm64_performs contracts"),
    ("lanes of 16 bits are added as lanes of 8", LANES, [
        (LANES, "some (0x4E208400 + lane_size w)", "some (0x4E208400 + lane_size Width.W8)"),
        (LANE_LEMMAS, "0x4E608400 omega Lanewise.add Width.W16 is_add_16", "0x4E208400 omega Lanewise.add Width.W16 is_add_8"),
    ], None, "arm64_performs contracts"),
    ("a difference of lanes is a sum", LANES, [
        (LANES, "some (0x6E208400", "some (0x4E208400"),
        (LANE_LEMMAS, "0x6E208400 omega Lanewise.sub Width.W8 is_sub_8", "0x4E208400 omega Lanewise.add Width.W8 is_add_8"),
    ], None, "arm64_performs contracts"),
    ("the lesser lane is the greater", LANES, [
        (LANES, "up_to_32 w 0x6E206C00", "up_to_32 w 0x6E206400"),
        (LANE_LEMMAS, "0x6E206C00 omega Lanewise.umin Width.W8 is_umin_8", "0x6E206400 omega Lanewise.umax Width.W8 is_umax_8"),
    ], None, "arm64_performs contracts"),
    ("lanes are compared by order, not for equality", LANES, [
        (LANES, "LaneOp.Eq w) = some (0x6E208C00", "LaneOp.Eq w) = some (0x4E203400"),
        (LANE_LEMMAS, "0x6E208C00 omega Lanewise.cmeq Width.W8 is_cmeq_8", "0x4E203400 omega Lanewise.cmgt Width.W8 is_cmgt_8"),
    ], None, "arm64_performs contracts"),
    ("the encoder's ANDNPS clears in the other operand", A + "performs/src/lanes.rt", "of_three(0x4E601C00, d, second, first)", "of_three(0x4E601C00, d, first, second)", "arm64_performs theorem"),
    ("the encoder adds lanes of another width", A + "performs/src/lanes.rt", "Width::W16 => 0x400000,", "Width::W16 => 0x800000,", "arm64_performs theorem"),
    ("a shift of lanes up goes one place too far", LANE_SHIFTS, "ShiftOp.Shl lane count = lane + count", "ShiftOp.Shl lane count = lane + count + 1", "arm64_performs contracts"),
    ("a shift of lanes down counts up", LANE_SHIFTS, "lane_shift_part _ lane count = 2 * lane - count", "lane_shift_part _ lane count = lane + count", "arm64_performs contracts"),
    ("lanes shifted down without a sign keep one", LANE_SHIFTS, [
        (LANE_SHIFTS, "ShiftOp.Shr = 0x6F000400", "ShiftOp.Shr = 0x4F000400"),
        (A + "performs/lemmas/LaneShifts.antt", "is_ushr_", "is_sshr_"),
        (A + "performs/lemmas/LaneShifts.antt", "ShiftOp.Shr _ count a = a / 2 ^ count", "ShiftOp.Shr w count a = shifted Richer.asr (size w) a count"),
        (A + "performs/lemmas/LaneShifts.antt", "Richer.shift_right ", "Richer.shift_right_signed "),
        (A + "performs/lemmas/LaneShifts.antt", "ShiftOp.Shr = Richer.shift_right\n", "ShiftOp.Shr = Richer.shift_right_signed\n"),
    ], None, "arm64_performs contracts"),
    ("lanes shifted down lose their sign", LANE_SHIFTS, [
        (LANE_SHIFTS, "ShiftOp.Sar = 0x4F000400", "ShiftOp.Sar = 0x6F000400"),
        (A + "performs/lemmas/LaneShifts.antt", "is_sshr_", "is_ushr_"),
        (A + "performs/lemmas/LaneShifts.antt", "shifted Richer.asr (size w) a count\n", "a / 2 ^ count\n"),
        (A + "performs/lemmas/LaneShifts.antt", "Richer.shift_right_signed ", "Richer.shift_right "),
        (A + "performs/lemmas/LaneShifts.antt", "ShiftOp.Sar = Richer.shift_right_signed\n", "ShiftOp.Sar = Richer.shift_right\n"),
    ], None, "arm64_performs contracts"),
    ("lanes of 16 bits are shifted as lanes of 32", LANE_SHIFTS, "shifted_lane Width.W16 = 16", "shifted_lane Width.W16 = 32", "arm64_performs contracts"),
    ("the encoder shifts lanes the other way", LANE_SHIFT_CODE, "ShiftOp::Shr => (0x6F000400, 2 * lane - count)", "ShiftOp::Shr => (0x4F005400, lane + count)", "arm64_performs theorem"),
    ("the encoder shifts the lanes of its target", LANE_SHIFT_CODE, "src.n * 32 + dst.n", "dst.n * 32 + dst.n", "arm64_performs theorem"),
    ("the encoder shifts lanes by their whole width", LANE_SHIFT_CODE, "count >= lane", "count > lane", "arm64_performs theorem"),
    ("a pack begins with the second source", PACKING, "opcode + first * 32 + 16, opcode + 0x40000000 + second * 32 + 16", "opcode + second * 32 + 16, opcode + 0x40000000 + first * 32 + 16", "arm64_performs contracts"),
    ("a pack's second half clears the first", PACKING, "opcode + 0x40000000 + second", "opcode + second", "arm64_performs contracts"),
    ("a pack without a sign keeps one", PACKING, [
        (PACKING, "PackedOp.Packuswb = 0x2E212800", "PackedOp.Packuswb = 0x0E214800"),
        (A + "performs/lemmas/Packing.antt", "Cuts PackedOp.Packuswb Cut.sqxtun 0", "Cuts PackedOp.Packuswb Cut.sqxtn 0"),
        (A + "performs/lemmas/Packing.antt", "low_half = is_sqxtun_8", "low_half = is_sqxtn_8"),
        (A + "performs/lemmas/Packing.antt", "upper_half = is_sqxtun2_8", "upper_half = is_sqxtn2_8"),
        (A + "performs/lemmas/Packing.antt", "packs_8 Cut.sqxtun", "packs_8 Cut.sqxtn"),
    ], None, "arm64_performs contracts"),
    ("a pack to 16 bits makes bytes", PACKING, "PackedOp.Packssdw = 0x0E614800", "PackedOp.Packssdw = 0x0E214800", "arm64_performs contracts"),
    ("the encoder packs its first source twice", PACKING_CODE, "second.n * 32", "first.n * 32", "arm64_performs theorem"),
    ("the encoder's pack with a sign has none", PACKING_CODE, "PackedOp::Packssdw => 0x0E614800", "PackedOp::Packssdw => 0x2E612800", "arm64_performs theorem"),
    ("the lower lanes in turn are the upper", LANES, [
        (LANES, "some (0x4E003800", "some (0x4E007800"),
        (LANE_LEMMAS, "0x4E003800 omega Shuffle.zip1 Width.W8 is_zip1_8", "0x4E007800 omega Shuffle.zip2 Width.W8 is_zip2_8"),
    ], None, "arm64_performs contracts"),
    ("the encoder's lanes in turn begin with the second operand", A + "performs/src/lanes.rt", "of_any(0x4E003800, w, d, first, second)", "of_any(0x4E003800, w, d, second, first)", "arm64_performs theorem"),
    ("a shuffle takes its lanes from V0", VECTORS, "0x6E040600 + to", "0x6E040400 + to", "arm64_performs contracts"),
    ("a shuffle reads its order from the other end", VECTORS, [
        (VECTORS, "place_word 0 (order % 4) d", "place_word 0 (order / 4 / 4 / 4 % 4) d"),
        (A + "performs/lemmas/Shuffling.antt", "small.0 0 (order % 4) 0 (here", "small.0 0 (order / 4 / 4 / 4 % 4) 0 (here"),
    ], None, "arm64_performs contracts"),
    ("the encoder puts two lanes in one place", VECTOR_CODE, "placed(2, order / 4 / 4 % 4, d)", "placed(1, order / 4 / 4 % 4, d)", "arm64_performs theorem"),
    ("the encoder stores 128 bits of another register", VECTOR_CODE, "0x3C800000, 0, src.n", "0x3C800000, 0, 0", "arm64_performs theorem"),
    ("a fused sum of doubles by lanes is of singles", LANES, [
        (LANES, "some 0x4E60CC00", "some 0x4E20CC00"),
        (LANE_LEMMAS, "Float.F64 0x4E60CC00 omega is_fmla_64", "Float.F32 0x4E20CC00 omega is_fmla_32")], None, "arm64_performs contracts"),
    ("128 bits from memory are loaded where the operation doesn't look", VECTORS, [
        (VECTORS, "is_ours first.n) (words 16) none", "is_ours first.n) (words 15) none"),
        (WHOLE_LANES, "run 16 ", "run 15 ")], None, "arm64_performs contracts"),
    ("the encoder's operation by lanes doesn't look where 128 bits from memory are", VECTOR_CODE, "operation_word(by, dst, first, 16)", "operation_word(by, dst, first, 15)", "arm64_performs theorem"),
    ("the encoder's fused sum by lanes is of the wrong width", A + "performs/src/lanes.rt", "Mix::Doubles => of_three(0x4E60CC00", "Mix::Doubles => of_three(0x4E20CC00", "arm64_performs theorem"),
    ("a turn goes down", SHIFTS, "ShiftOp.Rol d count = some (extract_word wide d d d (up_from wide count))", "ShiftOp.Rol d count = some (extract_word wide d d d count)", "arm64_performs contracts"),
    ("a turn's CF is the digit above", SHIFTS, "end_word d = 0xBA1F8402", "end_word d = 0xBA000402", "arm64_performs contracts"),
    ("a turn sets OF", SHIFTS, "end_word d = 0xBA1F8402", "end_word d = 0xBA1F8403", "arm64_performs contracts"),
    ("a turn by one place has words", SHIFTS, [
        (SHIFTS, "cond (eqb count 1) none (some [ extract", "cond (eqb count 0) none (some [ extract"),
        (A + "performs/lemmas/Turns.antt", "by_test (eqb by 1)\n        (λ one. absurd", "by_test (eqb by 0)\n        (λ one. absurd"),
    ], None, "arm64_performs contracts"),
    ("the encoder turns the other way", A + "performs/src/shifts.rt", "ShiftOp::Rol => spell::alone(spell::three(extract(wide, d, d, d, places - by)", "ShiftOp::Rol => spell::alone(spell::three(extract(wide, d, d, d, by)", "arm64_performs theorem"),
    ("a shift by a register goes the other way", SHIFTS_BY, "cond goes_up 0x9AC02000 0x9AC02400", "cond goes_up 0x9AC02400 0x9AC02000", "arm64_performs contracts"),
    ("a shift by a register keeps the sign", SHIFTS_BY, "0x9AC02400", "0x9AC02800", "arm64_performs contracts"),
    ("a shift by a register swaps its operands", SHIFTS_BY, "0x9AC02400)) d n by", "0x9AC02400)) d by n", "arm64_performs contracts"),
    ("a shift by a register of 32 bits has 64", SHIFTS_BY, "(is_long s) goes_up", "true goes_up", "arm64_performs contracts"),
    ("the encoder shifts by the wrong register", A + "performs/src/shifts_by.rt", "dst.n, reg.n, by.n))", "dst.n, by.n, reg.n))", "arm64_performs theorem"),
    ("CLZ and RBIT change places", BITS, "cond counts 0xDAC01000 0xDAC00000", "cond counts 0xDAC00000 0xDAC01000", "arm64_performs contracts"),
    ("the bits aren't turned around", BITS, "turn_word wide false 16 n", "turn_word wide true 16 n", "arm64_performs contracts"),
    ("BLSR takes two away", BITS, "short_word true true false 16 n 1,", "short_word true true false 16 n 2,", "arm64_performs contracts"),
    ("BLSI doesn't negate", BITS, "three_registers 0xCB000000 16 31 n", "three_registers 0x8B000000 16 31 n", "arm64_performs contracts"),
    ("ANDN leaves out the wrong register", BITS, "0x8A200000) d n m", "0x8A200000) d m n", "arm64_performs contracts"),
    ("ANDN is AND", BITS, "0x8A200000) d n m", "0x8A000000) d n m", "arm64_performs contracts"),
    ("ANDN keeps the flags", BITS, "after_three ThreeOp.Andn _ = Origin.lost", "after_three ThreeOp.Andn _ = Origin.kept", "arm64_performs contracts"),
    ("INC is taken to set CF", FLAGS, "set_if(sets, Flags { cf: false, ..INTEGERS })", "set_if(sets, INTEGERS)", "arm64_performs theorem"),
    ("a sum is taken to set PF", FLAGS, "Flags { pf: false, ..ALL }", "ALL", "arm64_performs theorem"),
    ("an atomic sum is taken to leave the flags", FLAGS, "SyncOp::Add, .. } => LOST", "SyncOp::Add, .. } => KEPT", "arm64_performs theorem"),
    ("ADC is taken to read no flag", FLAGS, "AluOp::Adc | AluOp::Sbb => CARRY", "AluOp::Sbb => CARRY", "arm64_performs theorem"),
    ("BE is taken to read CF alone", FLAGS, "Cond::Be | Cond::A => Flags { zf: true, ..CARRY }", "Cond::Be | Cond::A => CARRY", "arm64_performs theorem"),
    ("a flag that was wrong before may be read after", FLAGS, "old.is_in(after.kept) && old.is_in(here)", "old.is_in(after.kept)", "arm64_performs theorem"),
    ("a flag that the words lose may be read after", FLAGS, "old.is_in(after.kept) && old.is_in(here)", "old.is_in(here)", "arm64_performs theorem"),
    # The specification and the lemma both allow it here, and what is left to refuse is that a stub is x86-64 code.
    # With the short proof, `cc` doesn't say what fails. The explicit one is accepted for our field, and shows it for x86's.
    ("only another proof that no stub is on the way", LINKING, STUBS_ARE_REFUSED, None, None),
    ("the linker may lead a distance to a symbol through a stub", RELOCATED, [
        (RELOCATED, "NearWord", "Near"), (LINKING, "NearWord", "Near"), *STUBS_ARE_REFUSED], None, "o3_bytes contracts"),
    # The lemma says these words too, so each changes both. What memory or a flag then holds is what is left to refuse.
    ("a change of memory stores X16", CHANGED, [
        (CHANGED, "0x38000000 log 17", "0x38000000 log 16"), (CHANGED_LEMMA, "0x38000000 log 17", "0x38000000 log 16"),
        (CHANGED_LEMMA, "0x38000000 (width_log w) 17", "0x38000000 (width_log w) 16"), (CHANGED_LEMMA, "is_store 17", "is_store 16"),
        (CHANGED_LEMMA, "0x38000000 17", "0x38000000 16")], None, "arm64_performs contracts"),
    ("a change of 8 or 16 bits has the flags of 32", CHANGED, [
        (CHANGED, "if_unread sets own = cond sets none own", "if_unread sets own = own"),
        *[(CHANGED_LEMMA, f"changed_to_is_sound true _ _ Width.{w} _ _ = refused",
           f"changed_to_is_sound true op writes Width.{w} place n = to_memory true op writes Width.{w} refl place n") for w in ("W16", "W8")],
        *[(CHANGED_LEMMA, f"changed_with_is_sound true _ _ _ (Imm.{i} _) = refused",
           f"changed_with_is_sound true op writes place (Imm.{i} number) = with_memory true op writes (Imm.{i} number) refl place") for i in ("I16", "I8")]],
     None, "arm64_performs contracts"),
    ("a shift of memory shifts X16", CHANGED, [
        (CHANGED, "(shift_word wide op 17 (count", "(shift_word wide op 16 (count"),
        *[(CHANGED_LEMMA, old, new) for old, new in (
            ("wide 17 n m from", "wide 16 n m from"), ("is_extract 17", "is_extract 16"), ("aside 17 made", "aside 16 made"),
            ("extract_fits 17 n", "extract_fits 16 n"), ("wide 17 17 31", "wide 16 16 31"), ("wide 17 31 17", "wide 16 31 16"),
            ("count 17 31 _ fields", "count 16 31 _ fields"), ("count 31 17 _ fields", "count 31 16 _ fields"),
            ("one_fits wide 17 31", "one_fits wide 16 31"), ("one_fits wide 31 17", "one_fits wide 31 16"))]], None, "arm64_performs contracts"),
    ("the encoder stores to the constant's address", CHANGED_CODE, "(false, _) | (_, 0) =>", "(false, _) | (_, 0) | (_, 1) =>", "arm64_performs theorem"),
    ("the encoder shifts memory where a flag is read later", CHANGED_CODE, "if sets || by == 0 ||", "if by == 0 ||", "arm64_performs theorem"),
    ("with VEX a comparison keeps the flags", WORDS_FOR, "origin sets (Inst.Op _ op) f = operation_origin sets op f", "origin sets (Inst.Op _ op) f = Origin.kept", "arm64_performs contracts"),
    ("with VEX the general registers may hold anything", A + "performs/lemmas/Coded.antt", "Shows host (set_high core high) pc cpu", "Shows host (record core { gpr = high }) pc cpu", "arm64_performs contracts"),
    ("a count keeps the flags", BITS, "after_bits sets BitsOp.Lzcnt f = cond sets (after_integers f) Origin.lost", "after_bits sets BitsOp.Lzcnt f = Origin.kept", "arm64_performs contracts"),
    ("BT moves the bit up", BITS, "shift_by_word (is_long s) false 16", "shift_by_word (is_long s) true 16", "arm64_performs contracts"),
    ("BT keeps ZF", BITS, "after_bit Flag.cf = Origin.set\n", "after_bit Flag.cf = Origin.set\nafter_bit Flag.zf = Origin.kept\n", "arm64_performs contracts"),
    ("BT leaves CF itself in C", BITS, "end_word 16, flip ]", "end_word 16, 0xD503201F ]", "arm64_performs contracts"),
    # The lemmas say these words too, so each changes both where a name or a register is what is wrong.
    ("X16 is compared with zero and not the register", OPERATIONS, "(at_width wide 0xF1000000) 31 n 0", "(at_width wide 0xF1000000) 31 16 0", "arm64_performs contracts"),
    ("X16 is judged and not the count", BITS, "judge_word d = 0xFA5F1000 + d * 32", "judge_word d = 0xFA5F1000 + 16 * 32", "arm64_performs contracts"),
    ("a count is compared where the source is zero", BITS, "judge_word d = 0xFA5F1000", "judge_word d = 0xFA5F0000", "arm64_performs contracts"),
    ("a source of zero leaves ZF set", BITS, "judge_word d = 0xFA5F1000", "judge_word d = 0xFA5F1004", "arm64_performs contracts"),
    ("a count is compared with one", BITS, "judge_word d = 0xFA5F1000", "judge_word d = 0xFA411800", "arm64_performs contracts"),
    ("a count from memory loads 64 bits for 32", BITS, "fetched (operand_log (is_long s))", "fetched (operand_log true)", "arm64_performs contracts"),
    ("a shift from memory shifts X16", SHIFTS_BY, "shift_by_word (is_long s) goes_up d.n 17 by.n", "shift_by_word (is_long s) goes_up d.n 16 by.n", "arm64_performs contracts"),
    ("a shift from memory loads 64 bits for 32", SHIFTS_BY, "fetched (operand_log (is_long s))", "fetched (operand_log true)", "arm64_performs contracts"),
    ("BSWAP turns each half of 64 bits by itself", UNARY, "0xDAC00C00", "0xDAC00800", "arm64_performs contracts"),
    ("BSWAP of 32 bits turns pairs of bytes", UNARY, "0x5AC00800", "0x5AC00400", "arm64_performs contracts"),
    ("the encoder counts without flags where 32 bits' are read later", BITS_CODE, "    if sets {\n        let judge", "    if sets && wide {\n        let judge", "arm64_performs theorem"),
    ("the encoder compares the source and not the count", BITS_CODE, "0xFA5F1000 + d * 32", "0xFA5F1000 + n * 32", "arm64_performs theorem"),
    ("the encoder counts X16 for what was in memory", BITS_CODE, "counts(sets, wide, op, d.n, 17)", "counts(sets, wide, op, d.n, 16)", "arm64_performs theorem"),
    ("the encoder shifts X16 for what was in memory", A + "performs/src/shifts_by.rt", "goes_up, dst.n, 17, by.n", "goes_up, dst.n, 16, by.n", "arm64_performs theorem"),
    ("the encoder's BSWAP of 64 bits is that of 32", INTEGER_CODE, "0xDAC00C00 } else { 0x5AC00800", "0x5AC00800 } else { 0x5AC00800", "arm64_performs theorem"),
    ("BLSI is taken to set the flags", FLAGS, "BitsOp::Tzcnt | BitsOp::Popcnt, .. }", "BitsOp::Tzcnt | BitsOp::Popcnt | BitsOp::Blsi, .. }", "arm64_performs theorem"),
    ("the encoder counts from the wrong end", BITS_CODE, "(0x5AC00000, 0x5AC01000, 0x0A000000)", "(0x5AC01000, 0x5AC00000, 0x0A000000)", "arm64_performs theorem"),
    ("the encoder tests a bit of the wrong register", BITS_CODE, "registers(lsrv, 16, dst.n, at.n)", "registers(lsrv, 16, at.n, dst.n)", "arm64_performs theorem"),
    ("MULX has a sign", QUIETLY, "0x9BC07C00 16 2 m", "0x9B407C00 16 2 m", "arm64_performs contracts"),
    ("MULX leaves the lower half where both go in one register", QUIETLY, "[ three_registers 0x9BC07C00 16 2 m, three_registers 0x9B007C00 l 2 m, three_registers 0xAA000000 h 31 16 ]", "[ three_registers 0x9BC07C00 16 2 m, three_registers 0xAA000000 h 31 16, three_registers 0x9B007C00 l 2 m ]", "arm64_performs contracts"),
    ("MULX takes RAX", QUIETLY, "0x9B007C00 l 2 m", "0x9B007C00 l 0 m", "arm64_performs contracts"),
    ("RORX turns the other way", QUIETLY, [
        (QUIETLY, "n.n (count % places wide) ]", "n.n (places wide - count % places wide) ]"),
        (QUIETLY, "Nat use ℕ, ◌%◌", "Nat use ℕ, ◌%◌, ◌-◌"),
    ], None, "arm64_performs contracts"),
    ("the encoder has words for RORX by zero places", QUIET_CODE, " || by == 0 {", " {", "arm64_performs theorem"),
    ("the encoder puts MULX's halves in each other's place", QUIET_CODE, "registers(0x9B007C00, low, 2, by), registers(0xAA000000, high, 31, 16)", "registers(0x9B007C00, high, 2, by), registers(0xAA000000, low, 31, 16)", "arm64_performs theorem"),
    ("the encoder counts RORX's places by 64 on 32 bits", QUIET_CODE, "(0x13800000, count as u32 % 32)", "(0x13800000, count as u32 % 64)", "arm64_performs theorem"),
    ("the lower half comes twice", VECTORS, "0x4EC07800", "0x4EC03800", "arm64_performs contracts"),
    ("another order takes the upper half twice", VECTORS, "eqb order 0xEE", "eqb order 0x44", "arm64_performs contracts"),
    ("the encoder takes the target for the first operand by lanes", VECTOR_CODE, "operation_word(by, dst, first, xmm.n)", "operation_word(by, dst, dst, xmm.n)", "arm64_performs theorem"),
    ("a table's offset loses its low half", A + "performs/specs/Forms/Memory.antt", "offset = by % 2 ^ 16;", "offset = 0;", "arm64_performs contracts"),
    ("a table's offset has a low half without room", A + "performs/specs/Forms/Memory.antt", "ltb (by % 2 ^ 16) 256", "ltb (by % 2 ^ 16) 4096", "arm64_performs contracts"),
    ("the encoder's table is somewhere else", A + "performs/src/memory.rt", "by as u64, 1)", "by as u64, 0)", "arm64_performs theorem"),
    ("MOVD takes 64 bits", KINDS, "to_vector_opcode Size.S32 = 0x1E270000", "to_vector_opcode Size.S32 = 0x9E670000", "arm64_performs contracts"),
    ("MOVD to a general register takes 64 bits", KINDS, "from_vector_opcode Size.S32 = 0x1E260000", "from_vector_opcode Size.S32 = 0x9E660000", "arm64_performs contracts"),
    ("the encoder moves the wrong way", KIND_CODE, "Size::S64 => crossing(0x9E660000", "Size::S64 => crossing(0x9E670000", "arm64_performs theorem"),
    ("a product has room when it has none", PRODUCTS, "room_word = 0xFA5F03E1", "room_word = 0xFA5F13E1", "arm64_performs contracts"),
    ("the upper half has no sign", PRODUCTS, "0x9B407C00 d n m", "0x9BC07C00 d n m", "arm64_performs contracts"),
    ("the lower half's sign isn't looked at", PRODUCTS, "0xEB80FC00 31 h d", "0xEB000000 31 h 31", "arm64_performs contracts"),
    ("a product of 32 bits keeps 64", PRODUCTS, "three_registers 0xD3407C00 d h 0", "three_registers 0xAA0003E0 d 31 h", "arm64_performs contracts"),
    ("MUL writes RDX before RAX is read", PRODUCTS, "other_factor = 0", "other_factor = 16", "arm64_performs contracts"),
    ("a divisor of 32 bits keeps 64", DIVISION, "three_registers 0xD3407C00 17 m 0", "three_registers 0xAA000000 17 31 m", "arm64_performs contracts"),
    ("the dividend's lower half is RDX", DIVISION, "0x93DF8010", "0x93DF8050", "arm64_performs contracts"),
    ("a division has signs", DIVISION, "0x9AD10A00", "0x9AD10E00", "arm64_performs contracts"),
    ("the product is added to what is left", DIVISION, "0x9B11C002", "0x9B114002", "arm64_performs contracts"),
    ("a long division looks at RAX for a short way", DIVISION, "0xB50000A2", "0xB50000A0", "arm64_performs contracts"),
    ("a long division takes 63 steps", DIVISION, "0xD2800810", "0xD28007F0", "arm64_performs contracts"),
    ("a step takes the divisor where it doesn't fit", DIVISION, "0x54000043", "0x54000042", "arm64_performs contracts"),
    ("the bit that came out is forgotten", DIVISION, "0xFA513042", "0xEB11005F", "arm64_performs contracts"),
    ("the encoder's loop starts a word late", DIVISION_CODE, "0xB5FFFF50", "0xB5FFFF70", "arm64_performs theorem"),
    ("the encoder divides by the dividend", DIVISION_CODE, "0x9AD10A00", "0x9AD00A20", "arm64_performs theorem"),
    ("the operand and the constant share X16", PRODUCTS, "held_words Size.S64 d =\n    [ three_registers 0x9B007C00 d 17 16", "held_words Size.S64 d =\n    [ three_registers 0x9B007C00 d 16 16", "arm64_performs contracts"),
    ("the encoder multiplies the wrong register", PRODUCT_CODE, "registers(0x9B007C00, d, n, m)", "registers(0x9B007C00, d, n, n)", "arm64_performs theorem"),
    ("the encoder writes JB for JAE", BRANCH_CODE, "Cond::Ae => 2,", "Cond::Ae => 3,", "arm64_performs theorem"),
    ("the encoder jumps a word too far", BRANCH_CODE, "(to + 0x10000000 - at) / 4", "(to + 0x10000004 - at) / 4", "arm64_performs theorem"),
    ("an address counts from the word after its line", SYMBOLS, "address_words r = next_word 5", "address_words r = next_word 6", "o3_bytes contracts"),
    ("a branch to a symbol skips one word less", SYMBOLS, "(0x54000000 + 6 * 2 ^ 5", "(0x54000000 + 5 * 2 ^ 5", "o3_bytes contracts"),
    ("the linker fills in the word before the last", RELOCATED, "offset = end - 4; target", "offset = end - 8; target", "o3_bytes contracts"),
    ("a line without a symbol may have a relocation", RELOCATED, "× (it ≡ reference it.target end)", "× (it ≡ it)", "o3_bytes contracts"),
    ("a relocation to an address, and not a distance", RELOCATED, "field = NearWord;", "field = Rattle.object.types.Abs64;", "o3_bytes contracts"),
    ("a flag stays alive across a call", CLOBBERING, "AreResumed (clobber registers (junk_of (layout it) after))", "AreResumed (record (clobber registers (junk_of (layout it) after)) { flags = registers.flags })", "o3_emission contracts"),
    ("a called symbol gets the caller's flags", BEHAVES, "record (outside core) {", "record core {", "o3_bytes contracts"),
    ("a function called by its address gets the caller's flags", BEHAVES, "leaves (Inst.CallTo _) = true", "leaves (Inst.CallTo _) = false", "o3_bytes contracts"),
    ("a flag is still known in another function", PROCESSOR, "outside core = record core { flags = undefined }", "outside core = core", "o3_bytes contracts"),
    ("a line needn't keep the flags that the next one reads", RELOCATED, "sets it at end)", "sets it at at)", "o3_bytes contracts"),
    ("a branch to a symbol reads a flag that isn't right", RELOCATED, "at _ (branch_to condition (symbol _)) = AreRead host at (tested", "at end (branch_to condition (symbol _)) = AreRead host end (tested", "o3_bytes contracts"),
    ("an address goes into X31", RELOCATED, "(register.n < 16) × Carries", "(register.n < 32) × Carries", "o3_bytes contracts"),
    ("a call may name the pool, which is no code", RELOCATED, "WaitFlows _ _ _ _ = ⊥", "WaitFlows _ _ _ _ = Unit", "o3_bytes contracts"),
    ("an address in the function is a byte off", SYMBOLS, "let far = (to + 2 ^ 21 - at)", "let far = (to + 2 ^ 21 - at + 1)", "o3_bytes contracts"),
    ("an address in the function reaches twice as far", SYMBOLS, "(to < at + 2 ^ 20)", "(to < at + 2 ^ 21)", "o3_bytes contracts"),
    ("an entry of a jump table counts the other way", SYMBOLS, "(to + 2 ^ 64 - table)", "(table + 2 ^ 64 - to)", "o3_bytes contracts"),
    ("the constants lie 8 bytes later than their address says", RELOCATED, "get_or code.bytes (pool_start + i) 0", "get_or code.bytes (pool_start + 8 + i) 0", "o3_bytes contracts"),
    ("the constants' address doesn't count their header", RELOCATED, "pool_address = entry + it.pool_start - pool_header", "pool_address = entry + it.pool_start", "o3_bytes contracts"),
    ("the constants may begin in the last line", RELOCATED, "piece.end ≤ pool_start", "piece.end ≤ pool_start + 4", "o3_bytes contracts"),
    ("the encoder's address in the function is four times too far", SYMBOL_CODE, "far / 4 * 32", "far * 32", "arm64_performs theorem"),
    ("the encoder's entry counts the other way", SYMBOL_CODE, "(to + 0x100000000 - table)", "(table + 0x100000000 - to)", "arm64_performs theorem"),
    ("the encoder loads a call's distance a word early", SYMBOL_CODE, "b: 0x98000091", "b: 0x98000071", "arm64_performs theorem"),
    ("the encoder's branch to a symbol isn't the opposite one", SYMBOL_CODE, "0x540000C0 + opposite(cond)", "0x540000C0 + crate::branches::code_of(cond)", "arm64_performs theorem"),
    ("the loop's branch isn't told that ZF is read", LOOPING, "flags at Flag.zf = eqb at 4", "flags at Flag.zf = eqb at 5", "o3_bytes contracts"),
    ("a line isn't held against what the next one reads", PASS, "if !plan.read[end / 4].is_in(next)", "if !next.is_in(next)", "o3_emit theorem"),
    ("a jump isn't held against what is read where it goes", PASS, "if !plan.read[to / 4].is_in(here) {", "if !here.is_in(here) {", "o3_emit theorem"),
    ("a branch isn't held against the flags that it tests", PASS, "if !flags::tested(cond).is_in(here) || ", "if !flags::tested(cond).is_in(next) || ", "o3_emit theorem"),
    ("a branch isn't held against the line after it", PASS, " || !next.is_in(here) {", " || !next.is_in(next) {", "o3_emit theorem"),
    ("a branch to another function isn't held against its flags", PASS, "if !are_carried(it, here, next)", "if !are_carried(it, next, next)", "o3_emit theorem"),
    ("a jump through a register isn't held against any line", PASS, "&& !anywhere.is_in(here)", "&& !here.is_in(here)", "o3_emit theorem"),
    ("flags read somewhere needn't be among those read anywhere", PASS, "!read[index].is_in(anywhere)", "!anywhere.is_in(anywhere)", "o3_emit theorem"),
    ("a label may be after the code", PASS, "labels[index] > end", "labels[index] > end + 1", "o3_emit theorem"),
    ("a label may be before where the plan has it", PASS, "plan.labels[label.id as usize] == at {", "plan.labels[label.id as usize] >= at {", "o3_emit theorem"),
    ("the code may end before the plan's end", PASS, "if at != plan.end {", "if at > plan.end {", "o3_emit theorem"),
    ("the constants' address is the code's end", PASS, "near(dst, plan.pool, here", "near(dst, plan.end, here", "o3_emit theorem"),
    ("a table's entry counts from itself", PASS, "put_entry(bytes, at, table, plan", "put_entry(bytes, at, at, plan", "o3_emit theorem"),
    ("a relocation is a byte late", LISTING, "ends[position] - 4", "ends[position] - 3", "o3_emit theorem"),
    ("a line may name constants that aren't there", LISTING, "if pool.is_empty() {", "if lines.is_empty() {", "o3_emit theorem"),
    ("the constants may reach past 31 bits", LISTING, "bytes.len() >= 1 << 31", "bytes.len() >= 1 << 32", "o3_emit theorem"),
    ("a load of one float is a store", VECTORS, "float_load_words = float_access_words 0x3C400000", "float_load_words = float_access_words 0x3C000000", "arm64_performs contracts"),
    ("a single float is stored as a double", VECTORS, "float_log Float.F32 = 2", "float_log Float.F32 = 3", "arm64_performs contracts"),
    ("the encoder loads a double where a single is asked for", VECTOR_CODE, "memory::at_way(0x3C400000, if let Float::F32 = f { 2 } else { 3 }", "memory::at_way(0x3C400000, if let Float::F32 = f { 3 } else { 3 }", "arm64_performs theorem"),
    ("a 32-bit number is converted as 64 bits", SCALARS, "from_integer_opcode Float.F32 Size.S32 = 0x1E220000", "from_integer_opcode Float.F32 Size.S32 = 0x9E220000", "arm64_performs contracts"),
    ("a number is converted as one without a sign", SCALARS, "from_integer_opcode Float.F64 Size.S64 = 0x9E620000", "from_integer_opcode Float.F64 Size.S64 = 0x9E630000", "arm64_performs contracts"),
    ("a single comes where a double is asked for", SCALARS, "from_integer_opcode Float.F64 Size.S32 = 0x1E620000", "from_integer_opcode Float.F64 Size.S32 = 0x1E220000", "arm64_performs contracts"),
    ("a single fills the lowest 64 bits", SCALARS, "low_lane_word Float.F32 d = three_registers 0x6E040400", "low_lane_word Float.F32 d = three_registers 0x6E080400", "arm64_performs contracts"),
    ("the first operand's other bits aren't copied", SCALARS, "0x4EA01C00 d first first", "0x4EA01C00 d d d", "arm64_performs contracts"),
    ("the encoder doesn't copy the first operand", SCALAR_CODE, "if dst.n == first.n {", "if dst.n == dst.n {", "arm64_performs theorem"),
    ("a sum of floats is a difference", SCALARS, "some (three_registers (0x1E202800 + if_double f) 16 x y)", "some (three_registers (0x1E203800 + if_double f) 16 x y)", "arm64_performs contracts"),
    ("a sum takes the second operand's NaN first", SCALARS, "some (three_registers (0x1E202800 + if_double f) 16 x y)", "some (three_registers (0x1E202800 + if_double f) 16 y x)", "arm64_performs contracts"),
    ("a difference is taken the other way", SCALARS, "some (three_registers (0x1E203800 + if_double f) 16 x y)", "some (three_registers (0x1E203800 + if_double f) 16 y x)", "arm64_performs contracts"),
    ("a quotient of doubles is of singles", SCALARS, "some (three_registers (0x1E201800 + if_double f) 16 x y)", "some (three_registers 0x1E201800 16 x y)", "arm64_performs contracts"),
    ("the root is of the first operand", SCALARS, "some (three_registers (opcode + if_double f) 16 y 0)", "some (three_registers (opcode + if_double f) 16 x 0)", "arm64_performs contracts"),
    ("a floor is a ceiling", SCALARS, "unary_opcode FloatUn.Floor = some 0x1E254000", "unary_opcode FloatUn.Floor = some 0x1E24C000", "arm64_performs contracts"),
    ("the encoder multiplies where it should divide", SCALAR_CODE, "registers(0x1E201800 + double", "registers(0x1E200800 + double", "arm64_performs theorem"),
    ("a fused sum adds the first operand", SCALARS, "if_double f + d * 2 ^ 10) 16 x y", "if_double f + x * 2 ^ 10) 16 x y", "arm64_performs contracts"),
    ("the least lane by its sign is taken without it", LANES, [
        (LANES, "up_to_32 w 0x4E206C00", "up_to_32 w 0x6E206C00"),
        (LANE_LEMMAS, "0x4E206C00 omega Lanewise.smin Width.W8 is_smin_8", "0x6E206C00 omega Lanewise.umin Width.W8 is_umin_8"),
    ], None, "arm64_performs contracts"),
    ("a clamped sum of lanes wraps", LANES, [
        (LANES, "some (0x6E200C00 + lane_size w)", "some (0x4E208400 + lane_size w)"),
        (LANE_LEMMAS, "0x6E200C00 omega Lanewise.uqadd Width.W8 is_uqadd_8", "0x4E208400 omega Lanewise.add Width.W8 is_add_8"),
    ], None, "arm64_performs contracts"),
    ("a sum of doubles by lanes is of singles", LANES, [
        (LANES, "some (0x4E20D400 + float_lane_size f)", "some 0x4E20D400"),
        (LANE_LEMMAS, "0x4E60D400 omega FloatPair.fadd Float.F64 is_fadd_64", "0x4E20D400 omega FloatPair.fadd Float.F32 is_fadd_32")], None, "arm64_performs contracts"),
    ("less by lanes is asked in x86's order", LANES, [
        (LANES, "(some (0x6EA0E400 + float_lane_size f)) d second first", "(some (0x6EA0E400 + float_lane_size f)) d first second"),
        (LANE_LEMMAS, "turned_run (Whole.Floats FloatLaneOp.Lt", "floats_run (Whole.Floats FloatLaneOp.Lt")], None, "arm64_performs contracts"),
    ("a difference by lanes is a sum", LANES, [
        (LANES, "some (0x4EA0D400 + float_lane_size f)", "some (0x4E20D400 + float_lane_size f)"),
        (LANE_LEMMAS, "0x4EA0D400 omega FloatPair.fsub Float.F32 is_fsub_32", "0x4E20D400 omega FloatPair.fadd Float.F32 is_fadd_32")], None, "arm64_performs contracts"),
    ("a double from memory is loaded as a single", VECTORS, [
        (VECTORS, "access_word 0x3C400000 (float_log f) 16", "access_word 0x3C400000 2 16"),
        (SCALAR_LEMMAS, "access_word 0x3C400000 (float_log f) 16", "access_word 0x3C400000 2 16"),
        (COMPARING, "access_word 0x3C400000 (float_log f) 16", "access_word 0x3C400000 2 16"),
        (FLOAT_ACCESS, "access_word 0x3C400000 (float_log f) 16", "access_word 0x3C400000 2 16"),
        (FLOAT_ACCESS, "(is_access 16 way.from way.offset small true f)", "(is_access 16 way.from way.offset small true Float.F32)"), (FLOAT_ACCESS, "in word_fits f 0x3C400000 16", "in word_fits Float.F32 0x3C400000 16")], None, "arm64_performs contracts"),
    ("a float from memory is loaded where the sum doesn't look", VECTORS, [
        (VECTORS, "access_word 0x3C400000 (float_log f) 16", "access_word 0x3C400000 (float_log f) 17"),
        (SCALAR_LEMMAS, "access_word 0x3C400000 (float_log f) 16", "access_word 0x3C400000 (float_log f) 17"),
        (COMPARING, "access_word 0x3C400000 (float_log f) 16", "access_word 0x3C400000 (float_log f) 17"),
        (FLOAT_ACCESS, "access_word 0x3C400000 (float_log f) 16", "access_word 0x3C400000 (float_log f) 17"),
        (FLOAT_ACCESS, "(is_access 16 way.from", "(is_access 17 way.from"), (FLOAT_ACCESS, "in word_fits f 0x3C400000 16", "in word_fits f 0x3C400000 17"),
        (FLOAT_ACCESS, "let small : (16 < 32) × (way.from < 32) × (way.offset < 512) = omega only (usable.from, usable.offset) in\n          let there", "let small : (17 < 32) × (way.from < 32) × (way.offset < 512) = omega only (usable.from, usable.offset) in\n          let there")], None, "arm64_performs contracts"),
    ("a fused sum takes the product away", SCALARS, "three_registers (0x1F000000 + if_double f", "three_registers (0x1F008000 + if_double f", "arm64_performs contracts"),
    ("a double is made where a single is asked for", SCALARS, "to_format_opcode Float.F32 = 0x1E624000", "to_format_opcode Float.F32 = 0x1E22C000", "arm64_performs contracts"),
    ("a fused sum keeps the first operand's other bits", SCALAR_CODE, "first.n, src), f, dst, dst)", "first.n, src), f, dst, first)", "arm64_performs theorem"),
    ("the encoder makes a single where a double is asked for", SCALAR_CODE, "{ 0x1E624000 } else { 0x1E22C000 }", "{ 0x1E624000 } else { 0x1E624000 }", "arm64_performs theorem"),
    ("floats that can't be compared come out as unequal", COMPARING, [
        (SCALARS, "compare_word f 7 5", "compare_word f 7 1"), (COMPARING, " 7 5 ", " 7 1 "), (COMPARING, "flags_from 5", "flags_from 1")],
        None, "arm64_performs contracts"),
    ("floats are compared again only if they can't be", COMPARING, [
        (SCALARS, "compare_word f 7 5", "compare_word f 6 5"), (COMPARING, " 7 5 ", " 6 5 "), (COMPARING, "holds 7", "holds 6")],
        None, "arm64_performs contracts"),
    ("a comparison of floats leaves SF as x86 does", SCALARS, "after_comparison Flag.zf = Origin.set\n", "after_comparison Flag.zf = Origin.set\nafter_comparison Flag.sf = Origin.set\n", "arm64_performs contracts"),
    # Where the word changes, so does what the lemma says that it does, and the address that x86 has refuses it.
    ("an index in the access isn't scaled", MEMORY, [
        (MEMORY, "base.n index.n (scale_bits scale) ]", "base.n index.n 0 ]"),
        (MEMORY_LEMMA, "base.n index.n (scale_bits scale)", "base.n index.n 0"),
        (MEMORY_LEMMA, "cond (eqb (scale_bits scale) 0) 0 (width_log w)", "0"),
    ], None, "arm64_performs contracts"),
    ("an index is scaled by the access's size where x86 has another", MEMORY, [
        (MEMORY, "eqb shift log)", "ltb 0 shift)"),
        (MEMORY_LEMMA, "|| eqb (scale_bits scale) (width_log w)", "|| ltb 0 (scale_bits scale)"),
    ], None, "arm64_performs contracts"),
    ("an index has 32 bits and a sign", MEMORY, [
        (MEMORY, "0x206800", "0x20C800"), (INDEX_WORDS, "0x206800", "0x20C800"), (INDEX_WORDS, "(26 + 4 * s)", "(50 + 4 * s)"),
        (MEMORY_LEMMA, "0x206800", "0x20C800"),
    ], None, "arm64_performs contracts"),
    ("the index is the base in the access", MEMORY, [
        (MEMORY, "t.n base.n index.n (scale_bits scale) ]", "t.n index.n base.n (scale_bits scale) ]"),
        (MEMORY_LEMMA, "base.n index.n (scale_bits scale)", "index.n base.n (scale_bits scale)"),
        (MEMORY_LEMMA, "Richer.indexed base.n index.n", "Richer.indexed index.n base.n"),
    ], None, "arm64_performs contracts"),
    ("an access with an index leaves out its offset", MEMORY, [
        (MEMORY, "eqb by 0 && (", "true && ("), (MEMORY_LEMMA, "both (eqb by 0) _ has", "both true _ has"),
    ], None, "arm64_performs contracts"),
    ("an access takes an index that isn't the program's", MEMORY, "is_ours index.n)) && has_one_word", "true)) && has_one_word", "arm64_performs contracts"),
    ("the sum before an access sets the flags", MEMORY, "three_registers 0x8B000000 16 n m + by", "three_registers 0xAB000000 16 n m + by", "arm64_performs contracts"),
    ("the encoder scales an index by the access's size for a scale of one", MEMORY_CODE, "if shift == 0 { 0 } else { 0x1000 }", "if log == 0 { 0 } else { 0x1000 }", "arm64_performs theorem"),
    ("the encoder takes the index for the base", MEMORY_CODE, "index.n * 0x10000 + base.n * 32", "base.n * 0x10000 + index.n * 32", "arm64_performs theorem"),
    ("the encoder extends the lower half of the index", MEMORY_CODE, "0x206800", "0x204800", "arm64_performs theorem"),
    ("the encoder forgets the offset beside an index", MEMORY_CODE, " && *disp == 0", "", "arm64_performs theorem"),
    ("the encoder compares two floats the other way round", SCALAR_CODE, "b * 0x10000 + a * 0x20", "a * 0x10000 + b * 0x20", "arm64_performs theorem"),
    ("a mask of signs folds by fifteen places", MASKS, "0xAA503A10", "0xAA503E10", "arm64_performs contracts"),
    ("a mask of signs takes each byte's second bit", MASKS, "0x6F090410 + n * 32", "0x6F0A0410 + n * 32", "arm64_performs contracts"),
    ("a mask of signs has the lower bytes above", MASKS, "0xB3781E30", "0xB3781E11", "arm64_performs contracts"),
    ("the encoder folds the upper bytes by seven twice", MASK_CODE, "d: 0xAA513A31", "d: 0xAA511E31", "arm64_performs theorem"),
    ("a blend takes the first operand where the bit is set", LANES, "three_registers 0x6E601C00 d second first", "three_registers 0x6E601C00 d first second", "arm64_performs contracts"),
    ("a blend chooses by each byte's second bit", LANES, "0x4F090400 + d * 32 + d", "0x4F0A0400 + d * 32 + d", "arm64_performs contracts"),
    ("the encoder blends into a register that is a source", LANE_CODE, "if d == first || d == second {", "if d == first {", "arm64_performs theorem"),
    ("a shift down with a sign has none", SHIFTS_BY, "at_width wide 0x9AC02800", "at_width wide 0x9AC02400", "arm64_performs contracts"),
    ("the encoder shifts the count with the sign kept", SHIFTS_BY_CODE, "registers(opcode, dst.n, reg.n, by.n)", "registers(opcode, dst.n, by.n, reg.n)", "arm64_performs theorem"),
    ("a shift by a constant doesn't keep the sign", SHIFTS, "cond wide 0x9340FC00 0x13007C00", "cond wide 0xD340FC00 0x53007C00", "arm64_performs contracts"),
    ("SAR leaves flags where they are read later", SHIFTS, "(cond sets none (some [ signed_down_word", "(cond sets (some [ signed_down_word wide d.n (count % places wide) ]) (some [ signed_down_word", "arm64_performs contracts"),
    ("the encoder's SAR has words where flags are read later", SHIFT_CODE, "        if sets {\n            return None;\n        }\n        let opcode = if wide { 0x9340FC00 }", "        let opcode = if wide { 0x9340FC00 }", "arm64_performs theorem"),
    ("a product with memory has its lower half above", QUIETLY, "three_registers 0x9B007C00 l 2 m, three_registers 0xAA000000 h 31 16", "three_registers 0x9B007C00 h 2 m, three_registers 0xAA000000 l 31 16", "arm64_performs contracts"),
    ("the encoder multiplies X16 for what was in memory", QUIET_CODE, "halves(high.n, low.n, 17)", "halves(high.n, low.n, 16)", "arm64_performs theorem"),
    ("the lowest byte goes in every half word", LANES, "spread_code Width.W8 = 1", "spread_code Width.W8 = 2", "arm64_performs contracts"),
    ("a spread takes the first operand's lane", LANES, "d second (spread_code w)", "d first (spread_code w)", "arm64_performs contracts"),
    ("the encoder spreads 32 bits for 64", LANE_CODE, "Width::W64 => of_three(0x4E000400, d, second, 8)", "Width::W64 => of_three(0x4E000400, d, second, 4)", "arm64_performs theorem"),
    ("a comparison with memory compares with V0", SCALARS, "compare_word f 14 0 a.n 16, compare_word f 7 5 a.n 16", "compare_word f 14 0 a.n 0, compare_word f 7 5 a.n 0", "arm64_performs contracts"),
    ("the encoder compares V0 with what was in memory", SCALAR_CODE, "comparing(f, a.n, 16)", "comparing(f, 0, 16)", "arm64_performs theorem"),
    ("a count of ones leaves out the upper half", BITS, [
        (BITS, "cond wide 0x9E670000 0x1E270000", "cond wide 0x1E270000 0x1E270000"),
        (BITS_LEMMA, "goes (fmov_to_d 16 n) w0 (is_to_xmm 16 n", "goes (richer (Richer.float_of_word 16 n)) w0 (is_word_to_vector 16 n")], None, "arm64_performs contracts"),
    ("a count of 32 bits counts the bits above", BITS, [
        (BITS, "cond wide 0x9E670000 0x1E270000", "cond wide 0x9E670000 0x9E670000"),
        (BITS_LEMMA, "goes (richer (Richer.float_of_word 16 n)) w0 (is_word_to_vector 16 n", "goes (fmov_to_d 16 n) w0 (is_to_xmm 16 n")], None, "arm64_performs contracts"),
    ("the encoder counts X17 in place of the operand", BITS_CODE, "{ 0x1E270000 }, 16, n, 0)", "{ 0x1E270000 }, 16, 17, 0)", "arm64_performs theorem"),
    ("the first operand's whole numbers become floats", LANES, [
        (LANES, "Cvtdq2ps) d _ second = word_of_three (some 0x4E20D800) d second 1", "Cvtdq2ps) d first _ = word_of_three (some 0x4E20D800) d first 1"),
        (PACKED_LEMMAS, "(three_registers 0x4E20D800 d b 1)", "(three_registers 0x4E20D800 d a 1)"),
        (PACKED_LEMMAS, "FloatAlone.scvtf binary32 d b", "FloatAlone.scvtf binary32 d a"),
        (PACKED_LEMMAS, "is_scvtf d b", "is_scvtf d a")], None, "arm64_performs contracts"),
    ("the encoder makes floats of the first operand", LANE_CODE, "of_three(0x4E20D800, d, second, 1)", "of_three(0x4E20D800, d, first, 1)", "arm64_performs theorem"),
    ("distances are summed twice, not three times", PACKED, [
        (PACKED, "0x6E602800 + d * 32 + d, 0x6EA02800 + d * 32 + d ]", "0x6E602800 + d * 32 + d ]"),
        (PACKED_LEMMAS, "richer (Richer.add_long_pairs 1 d d), richer (Richer.add_long_pairs 2 d d) ]", "richer (Richer.add_long_pairs 1 d d) ]"),
        (PACKED_LEMMAS, "    ((refl, λ _. refl, λ _. (refl, refl, refl, refl, refl)), ((refl, λ _. refl, λ _. (refl, refl, refl, refl, refl)), tt))));\n  means = λ small. ((is_uabd", "    ((refl, λ _. refl, λ _. (refl, refl, refl, refl, refl)), tt)));\n  means = λ small. ((is_uabd"),
        (PACKED_LEMMAS, "((is_pairs_16 d small.0, omega only small), ((is_pairs_32 d small.0, omega only small), tt))));", "((is_pairs_16 d small.0, omega only small), tt)));")], None, "arm64_performs contracts"),
    ("the encoder sums distances twice, not three times", LANE_CODE, "            d: 0x6EA02800 + d * 32 + d,\n", "            d: 0x6E602800 + d * 32 + d,\n", "arm64_performs theorem"),
    ("a product by lanes is the first operand's square", PACKED, [
        (PACKED, "0x0EA12810 + second * 32", "0x0EA12810 + first * 32"),
        (PACKED_LEMMAS, "Richer.cut false Cut.xtn 2 16 b", "Richer.cut false Cut.xtn 2 16 a"),
        (PACKED_LEMMAS, "is_lower_second b small.2", "is_lower_second a (omega only small)")], None, "arm64_performs contracts"),
    ("the encoder multiplies the first operand by itself", LANE_CODE, "three(0x0EA12810 + second * 32,", "three(0x0EA12810 + first * 32,", "arm64_performs theorem"),
    ("a shift by lanes takes a count's lowest byte as it is", PACKED, [
        (PACKED, "[ 0x4F010411, three_registers 0x6EA06C00 17 second 17, three_registers 0x6EA04400 d first 17 ]", "[ three_registers 0x6EA04400 d first second ]"),
        (SHIFTING, "  first = richer (Richer.fill true 2 32 17);\n  others = [ richer (Richer.lanewise true Lanewise.umin 2 17 b 17), richer (Richer.lanewise true Lanewise.ushl 2 d a 17) ];\n  quiet = ((refl, λ _. refl, λ _. (refl, refl, refl, refl, refl)), ((refl, λ _. refl, λ _. (refl, refl, refl, refl, refl)),\n    ((refl, λ _. refl, λ _. (refl, refl, refl, refl, refl)), tt)));\n  means = λ small. ((is_most, omega only []), ((is_umin_32 17 b 17 (omega only small), omega only small), ((is_ushl_32 d a 17 (omega only small), omega only small), tt)));", "  first = richer (Richer.lanewise true Lanewise.ushl 2 d a b);\n  others = [];\n  quiet = ((refl, λ _. refl, λ _. (refl, refl, refl, refl, refl)), tt);\n  means = λ small. ((is_ushl_32 d a b (omega only small), omega only small), tt);"),
        (SHIFTING, "(itself, (no_scratch a small.1).1, second_is b fits) (shifts_32 true", "itself (shifts_32 true")], None, "arm64_performs contracts"),
    ("a shift by lanes stops at 31", PACKED, [
        (PACKED, "0x4F010411", "0x4F0007F1"),
        (PACKED_WORDS, "decode 0x4F010411 ≡ some (richer (Richer.fill true 2 32 17))", "decode 0x4F0007F1 ≡ some (richer (Richer.fill true 2 31 17))"),
        (SHIFTING, "Richer.fill true 2 32 17", "Richer.fill true 2 31 17")], None, "arm64_performs contracts"),
    ("a shift right by lanes goes left", PACKED, [
        (PACKED, "0x6EA0BA31, three_registers", "three_registers"),
        (SHIFTING, "richer (Richer.alone Alone.neg 2 17 17), ", ""),
        (SHIFTING, "((refl, λ _. refl, λ _. (refl, refl, refl, refl, refl)), ((refl, λ _. refl, λ _. (refl, refl, refl, refl, refl)), tt))));\n  means = λ small. ((is_most", "((refl, λ _. refl, λ _. (refl, refl, refl, refl, refl)), tt)));\n  means = λ small. ((is_most"),
        (SHIFTING, "((is_negated_32, omega only []),\n    ((is_ushl_32 d a 17 (omega only small), omega only small), tt))));", "((is_ushl_32 d a 17 (omega only small), omega only small), tt)));")], None, "arm64_performs contracts"),
    ("the encoder shifts the counts by the numbers", LANE_CODE, "three(0x4F010411, registers(0x6EA06C00, 17, second, 17), registers(0x6EA04400, d, first, 17))", "three(0x4F010411, registers(0x6EA06C00, 17, first, 17), registers(0x6EA04400, d, second, 17))", "arm64_performs theorem"),
    ("a long lane is emptied only from 128", PACKED, [
        (PACKED, "0x6F7A0411", "0x6F790411"),
        (PACKED_WORDS, "decode (0x6F7A0411 + n * 32) ≡ some (richer (Richer.shift_right 3 6 17 n))", "decode (0x6F790411 + n * 32) ≡ some (richer (Richer.shift_right 3 7 17 n))"),
        (SHIFTING, "Richer.shift_right 3 6 17 b", "Richer.shift_right 3 7 17 b")], None, "arm64_performs contracts"),
    ("the encoder shifts long lanes right by V17", LANE_CODE, "registers(0x6EE04400, d, 17, 16)", "registers(0x6EE04400, d, 17, 17)", "arm64_performs theorem"),
]


def check(proof, crate, step):
    """What refuses it, or none."""
    if step == "contracts":
        proof.interface(crate)
        code, said = proof.contracts(crate)
        return said if code else None
    try: proof.theorem(crate)  # with `typing` after it
    except Surprise as e: return str(e)


def refusal(said, file, text_of=lambda at: "", claim=None):
    """Where the first error is, what it says, and whether it shows the variant wrong. ../refused.py has the rule."""
    it = refused.judge(said, text_of, claim, EXAMPLES)
    return it.place or None, it.reason, it.shown


def one_wrong(tree, proof, variant):
    """Tries one of WRONG, and raises Surprise if it is accepted, refused by another step, or shows nothing. The control has
    to be accepted. No step writes what is known of the crates below the goals, so that is only linked."""
    (name, file, old, new, where), claim = variant[:5], (*variant[5:], None)[0]  # the lemma where it has to fail, if it says so
    goals = GOALS if not where or where.split()[0] in GOALS else (where.split()[0],)
    edits = [(file, old, new)] if isinstance(old, str) else old  # a list changes each place, everywhere it stands
    keep, texts = OUT + "/wrong", {}
    for name_of, was, becomes in edits:
        text = texts.get(name_of) or open(f"{tree}/rattle/{name_of}").read()
        if was not in text: raise Surprise(f"{name_of} has no: {was}")
        texts[name_of] = text.replace(was, becomes, 1 if isinstance(old, str) else -1)
    shutil.rmtree(keep, ignore_errors=True)
    os.makedirs(keep)
    for it in os.listdir(proof.out):
        if it.split(".")[0] not in goals: os.symlink(f"{proof.out}/{it}", f"{keep}/{it}"); continue
        prove.subprocess.run(["cp", "-cRp" if sys.platform == "darwin" else "-Rp", f"{proof.out}/{it}", keep], check=True)
    sources = {at: os.readlink(f"{tree}/rattle/{at}") for at in texts}
    try:
        for at, text in texts.items():
            os.remove(f"{tree}/rattle/{at}")
            open(f"{tree}/rattle/{at}", "w").write(text)
        other, found = Proof(tree, keep), None
        for step in [f"{c} {s}" for s in ("contracts", "theorem") for c in goals]:
            said = check(other, *step.split())
            if said: found = step; break
    finally:
        for at, source in sources.items():
            if os.path.lexists(f"{tree}/rattle/{at}"): os.remove(f"{tree}/rattle/{at}")
            os.symlink(source, f"{tree}/rattle/{at}")
        shutil.rmtree(keep, ignore_errors=True)
    refused.keep(OUT + "/said", name, said)
    if found != where: raise Surprise(f"{name}: {found}, not {where}\n{(said or '')[:3000]}")
    if not where: print(f"accepted: {name}", flush=True); return
    def text_of(at): return texts.get(at) or (open(f"{tree}/rattle/{at}").read() if os.path.exists(f"{tree}/rattle/{at}") else "")
    place, reason, shown = refusal(said, file, text_of, claim)
    if not shown: raise Surprise(f"NOT SHOWN by {found}, at {place}: {name}\n    {reason}")
    print(f"refused by {found}, at {place}: {name}\n    {reason}", flush=True)


def wrong(tree, proof):
    """Tries each, and fails at the end if one of them did."""
    failed = []
    for variant in WRONG:
        if ABOUT and not any(word in variant[1] for word in ABOUT): continue
        try: one_wrong(tree, proof, variant)
        except Surprise as e: failed.append(variant[0]); print(f"FAILED: {e}", flush=True)
    if failed: raise Surprise(f"{len(failed)} of the wrong variants show nothing: {'; '.join(failed)}")


def left_out(proof):
    """How many modules each crate has and which the compiler isn't given, if that is what left_out.tsv here says."""
    parts.RECORD = os.path.dirname(os.path.realpath(__file__)) + "/left_out.tsv"
    found = parts.left_out(proof, CRATES, crates_needed(), theorems_needed())
    if said := parts.differs(found, OUT, True): raise Surprise(said)
    return found


ABOUT = []  # parts of files' names: only these files' wrong variants are tried


def asked(may_choose=False):
    """The crate to start from, or none, whether to try the wrong variants. An unknown word ends it."""
    words, start = WORDS[2:], None
    if "--from" in words:
        at = words.index("--from")
        start = (words[at + 1:] or [""])[0]
        if start not in CRATES: sys.exit(f"--from takes a crate, and {start or 'nothing'} is none")
        del words[at:at + 2]
    if may_choose and words[:2] == ["--wrong", "--about"] and words[2:]:
        ABOUT[:] = words[2:]
        del words[1:]
    for word in ABOUT:
        if not any(word in v[1] for v in WRONG): sys.exit(f"--about takes parts of files' names, and no variant's file has {word}")
    if words not in ([], ["--wrong"]): sys.exit("usage: prove.py OUT [--from CRATE] [--wrong" + (" [--about FILE...]]" if may_choose else "]"))
    return start, bool(words)


def crates_needed():
    """The goals, TOP and the crates below them, in the order that they are proved."""
    return list(dict.fromkeys(c for g in (*GOALS, TOP) for c in below(g) + [g]))


def theorems_needed():
    """Those of crates_needed() that get `theorem` too. ../prove.py has the theorems of the baseline's crates."""
    return [c for c in prove.theorems_needed(crates_needed()) if c not in prove.THEOREMS]


def main():
    start, tries_wrong = asked(True)
    tree = OUT + "/tree"
    os.makedirs(OUT, exist_ok=True)
    if not start: shutil.rmtree(OUT + "/proved", ignore_errors=True)
    lay_out(tree)
    proof = Proof(tree, OUT + "/proved")
    found = left_out(proof)
    if said := parts.told(found): print(said, flush=True)
    proof.logic()
    crates, with_theorem = crates_needed(), theorems_needed()
    if start: crates = crates[crates.index(start):]
    for crate in crates:
        said = check(proof, crate, "contracts")
        if said: raise Surprise(f"{crate} contracts was refused:\n{said[:6000]}")
    for crate in [c for c in with_theorem if c in crates]:
        said = check(proof, crate, "theorem")
        if said: raise Surprise(said)
    whole = [c for c in crates if not found[c][1]]
    print(f"accepted: contracts of {len(whole)} crates and theorems of {', '.join(c for c in with_theorem if c in whole)}", flush=True)
    for c in crates:
        if c not in whole: print(f"{parts.verdict(c, found)}", flush=True)
    if tries_wrong: wrong(tree, proof)


if __name__ == "__main__":
    try: main()
    except Surprise as e: sys.exit(f"FAILED: {e}")
