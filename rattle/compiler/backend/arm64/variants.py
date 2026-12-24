# SPDX-License-Identifier: Apache-2.0
"""Wrong variants that `prove.py` tries, each with a proof that follows the change as far as it is true.

The proof in the repository spells the right words, so any other word is refused there, a right one too. Here the lemmas spell
the wrong word and say what it does. Then only the claim that the change makes false is left to fail, and each variant names it.
Every text that is replaced has to be there exactly once."""

ENCODING = "over/compiler/backend/x86/assembler/specs/Encoding.antt"
LENGTHS = "over/compiler/backend/x86/assembler/lemmas/Words.antt"
DECODING, THEORY = "decoding/lemmas/Decoding.antt", "theory/lemmas/"
TO_THEORY = ["assembler contracts", "arm64_decoding contracts", "arm64_processor contracts", "arm64_theory contracts"]
TO_PROGRAMS = ["arm64_theorems contracts", "codegen contracts"]
TO_THEOREMS = ["arm64_theorems contracts"]
RUNTIME = ["runtime contracts", "runtime theorem"]
ADAPTERS = ["adapters contracts", "adapters theorem"]

# (name, the lemma or function that has to refuse it, the steps, what to change)
REFUSED = [
    ("an image of nearly 4 GiB", "is_small", TO_PROGRAMS, [
        ("theorems/specs/Runs.antt",
         "use ℕ, ◌≤◌",
         "use ℕ, ◌+◌, ◌≤◌"),
        ("theorems/specs/Runs.antt",
         "pub can_start : image_size objects ≤ MAX_OFFSET",
         "pub can_start : image_size objects ≤ MAX_OFFSET + MAX_OFFSET"),
        ("theorems/specs/Runs.antt",
         "pub implements : (small : image_size objects ≤ MAX_OFFSET",
         "pub implements : (small : image_size objects ≤ MAX_OFFSET + MAX_OFFSET"),
        ("over/compiler/backend/codegen/lemmas/Theorem.antt",
         "from Prim.Native.Nat use ℕ, ◌≤◌",
         "from Prim.Native.Nat use ℕ, ◌+◌, ◌≤◌"),
        ("over/compiler/backend/codegen/lemmas/Theorem.antt",
         "      let can : image_size objects ≤ MAX_OFFSET → CanStart objects = λ small.",
         """      let can : image_size objects ≤ MAX_OFFSET + MAX_OFFSET → CanStart objects = λ large.
        let small = is_small objects large in"""),
        ("over/compiler/backend/codegen/lemmas/Theorem.antt",
         """        implements = λ small region.
            linked_implements source chosen code fits has_foreign (can small) region bytes""",
         """        implements = λ large region.
            let small = is_small objects large in
            linked_implements source chosen code fits has_foreign (can large) region bytes"""),
        ("over/compiler/backend/codegen/lemmas/Theorem.antt",
         "pub in_objects : (objects",
         """is_small : (objects : List Object) → image_size objects ≤ MAX_OFFSET + MAX_OFFSET → image_size objects ≤ MAX_OFFSET
is_small objects large = omega only large

pub in_objects : (objects"""),
    ]),
    ("a program that isn't closed", "closes", TO_PROGRAMS, [
        ("over/compiler/backend/codegen/specs/Program.antt",
         "Closed.IsClosed (program_of limits crates)",
         "Closed.IsClosed (program_of limits [])"),
        ("over/compiler/backend/codegen/lemmas/Theorem.antt",
         """pub is_linked :
""",
         """closes : (limits : CompilationConfig) (crates : List CrateCode)
    → Closed.IsClosed (program_of limits [])
    → Closed.IsClosed (program_of limits crates)
closes limits crates empty = record {
  terms = λ item generics term has listed. grind_qf only (has, listed);
  methods = λ id it method has listed. grind_qf only (has, listed);
  bodies = λ caller id f arguments has listed. grind_qf only (has, listed);
  static_terms = λ item term has listed. grind_qf only (has, listed);
  static_functions = λ item it has listed. grind_qf only (has, listed);
  static_values = λ item environment has made placement limits. (_, grind_qf only (has, made));
}

pub is_linked :
"""),
        ("over/compiler/backend/codegen/lemmas/Theorem.antt",
         "            record { is_compiled = is_compiled limits config sides",
         "            record { is_compiled = λ empty. is_compiled limits config sides"),
        ("over/compiler/backend/codegen/lemmas/Theorem.antt",
         "(subst (Every UsesNone) (sym these.0) use_none) refl } in",
         """(subst (Every UsesNone) (sym these.0) use_none) refl
              (closes limits (map code_of sides.crates.now) empty) } in"""),
    ]),
    ("a processor whose registers hold more than a word", "other_are_words", TO_THEOREMS, [
        ("theorems/lemmas/Linking.antt",
         """
mod _ (source""",
         """
from Arm64.State use Registers
from Prim.Native.Nat use ◌<◌, ◌^◌
from Rattle.assembler.specs.Encoding use number
from Rattle.assembler.specs.Follows use Chip
from Rattle.assembler.specs.Instructions use Register

abbrev other_chip : Chip
other_chip = record arm64_chip { register = λ registers r. registers.x (number r) }

other_are_words : (registers : Registers) (r : Register) → other_chip.register registers r < 2 ^ 64
other_are_words registers r = omega only

mod _ (source"""),
    ]),
    ("SUB for SUBS", "by_words", TO_THEORY, [
        (ENCODING,
         "alu_words Sub r = [ three_registers 0xEB000000",
         "alu_words Sub r = [ three_registers 0xCB000000"),
        (DECODING,
         "  pub is_mul : decode",
         """  pub is_sub : decode (three_registers 0xCB000000 d n m) ≡ some (sum sub d n m)
  is_sub = grind_qf only are_numbers

  pub is_mul : decode"""),
        (THEORY + "Arithmetic.antt",
         "is_sbcs, is_subs, number-lt",
         "is_sbcs, is_sub, is_subs, number-lt"),
        (THEORY + "Arithmetic.antt",
         """(is_subs (number r) (number r) 17 (omega only (number-lt r))) refl tt
            (sets_flags (Alu Sub r from) r (Small.wrap (s.register r + Small.negate (source_word from s + 0))) _ _ _ _ _""",
         """(is_sub (number r) (number r) 17 (omega only (number-lt r))) refl tt
            (sets_flags (Alu Sub r from) r (Small.wrap (s.register r + Small.negate (source_word from s + 0))) _ _ _ _ _"""),
        (THEORY + "Arithmetic.antt",
         "(λ condition is_known. rw (left, ready.has_right) (borrows after.registers _ _ condition sizes is_known))",
         "(λ condition is_known. grind_qf only (is_known, sizes))"),
    ]),
    ("NOP for CFINV after ADDS", "keeps_carry", TO_THEORY, [
        (ENCODING,
         "0xAB000000 r r 17, 0xD500401F ]",
         "0xAB000000 r r 17, 0xD503201F ]"),
        ("processor/lemmas/AddChecked.antt",
         "0xD500401F",
         "0xD503201F"),
        (THEORY + "Arithmetic.antt",
         "is_eor, is_mul, is_orr,",
         "is_eor, is_mul, is_nop, is_orr,"),
        (THEORY + "Arithmetic.antt",
         "carries_in : (registers",
         """keeps_carry : (registers : Registers) (a b : ℕ) (condition : Condition) (n z v : Bool)
    → is_known condition (carried (leb (2 ^ 64) (a + b + 0))) ≡ true
    → holds (condition_code condition)
        (record registers { n = n; z = z; c = leb (2 ^ 64) (total a b 0); v = v })
      ≡ test condition (carried (leb (2 ^ 64) (a + b + 0)))
keeps_carry registers a b Below _ _ _ _ = grind_qf only
keeps_carry registers a b AboveOrEqual _ _ _ _ = grind_qf only
keeps_carry registers a b _ _ _ _ never = absurd (cc only never)

carries_in : (registers"""),
        (THEORY + "Arithmetic.antt",
         """(omega only (is_next, is_aligned)) is_cfinv refl tt (
                is_done (Alu Add r from)""",
         """(omega only (is_next, is_aligned)) is_nop.0 refl tt (
                is_done (Alu Add r from)"""),
        (THEORY + "Arithmetic.antt",
         """(carries after.registers _ _ condition _ _ _ is_known))
                    added))))

  pub does_or""",
         """(keeps_carry after.registers _ _ condition _ _ _ is_known))
                    added))))

  pub does_or"""),
    ]),
    ("CSEL with its sources swapped", "chosen", TO_THEORY, [
        (ENCODING,
         "[ three_registers 0x9A800000 (number r) (number from) (number r)",
         "[ three_registers 0x9A800000 (number r) (number r) (number from)"),
        (THEORY + "Registers.antt",
         "(is_csel (number r) (number from) (number r) (omega only (number-lt r, number-lt from))",
         "(is_csel (number r) (number r) (number from) (omega only (number-lt r, number-lt from))"),
        (THEORY + "Registers.antt",
         "n < 2 ^ 64 → cond b m n % 2 ^ 64 ≡ cond b m n",
         "n < 2 ^ 64 → cond b n m % 2 ^ 64 ≡ cond b m n"),
    ]),
    ("a division of 63 steps", "slowly", TO_THEORY, [
        (ENCODING,
         "0xD2800810",
         "0xD28007F0"),
        (DECODING,
         "(decode 0xD2800810 ≡ some (movz 16 64 0))",
         "(decode 0xD28007F0 ≡ some (movz 16 63 0))"),
        (THEORY + "Division.antt",
         "0xD2800810",
         "0xD28007F0"),
        (THEORY + "Division.antt",
         "(goes_aside 16 (64 * 2 ^ (16 * 0))",
         "(goes_aside 16 (63 * 2 ^ (16 * 0))"),
    ]),
    ("a call that pushes the wrong address", "by_words", TO_THEORY, [
        (ENCODING,
         "[ next_word 6, 0x98000091",
         "[ next_word 5, 0x98000091"),
        (THEORY + "Control.antt",
         "(subst (λ n. decode (next_word 6) ≡ some (adr 16 n)) (omega only sizes) is_next_word.2)",
         "(subst (λ n. decode (next_word 5) ≡ some (adr 16 n)) (omega only sizes) is_next_word.1)"),
    ]),
    ("LDURSB for LDURB", "loads", TO_THEORY, [
        (ENCODING,
         "load_word = memory_word 0x38400000",
         "load_word = memory_word 0x38800000"),
        (ENCODING,
         "words_of (Load r w a) = access_words 0x38400000",
         "words_of (Load r w a) = access_words 0x38800000"),
        (LENGTHS,
         "few_words (Load r w a) = omega only (few_access 0x38400000",
         "few_words (Load r w a) = omega only (few_access 0x38800000"),
        (DECODING,
         "decode (0x38400000 + size_code width",
         "decode (0x38800000 + size_code width"),
    ]),
    ("a barrier for stores after a CASAL that fails", "is_barrier_if_not", TO_THEORY, [
        (ENCODING,
         "0x54000040, 0xD50339BF",
         "0x54000040, 0xD5033ABF"),
        (LENGTHS,
         "0x54000040, 0xD50339BF",
         "0x54000040, 0xD5033ABF"),
        (THEORY + "Atomic.antt",
         "pc [ 0x54000040, 0xD50339BF ]",
         "pc [ 0x54000040, 0xD5033ABF ]"),
        (THEORY + "Atomic.antt",
         "31 0 17, 0x54000040, 0xD50339BF ]",
         "31 0 17, 0x54000040, 0xD5033ABF ]"),
        (THEORY + "Atomic.antt",
         "        0x54000040, 0xD50339BF ]) in",
         "        0x54000040, 0xD5033ABF ]) in"),
        (DECODING,
         "(decode 0xD50339BF ≡ some (richer barrier))",
         "(decode 0xD5033ABF ≡ some (richer barrier))"),
    ]),
    ("a routine with a number that is no Word", "macos_arm64-code_of-loop-index-preserved", RUNTIME, [
        ("../runtime/src/macos_arm64.rt",
         "&words.word(index).bits().to_le_bytes()",
         "&1u32.to_le_bytes()"),
        ("../runtime/proofs/Answers/Darwin.antt",
         """from Rattle.runtime_words.specs.Words use AreWords, no_words, one_more
""",
         """from Rattle.runtime_words.specs.Words use AreWords, is_udf, no_words, one_more
"""),
        ("../runtime/proofs/Answers/Darwin.antt",
         """(
      one_more are_words known.bits.ensures.is_word))""",
         """(
      one_more {w = 1} are_words (is_udf (omega only))))"""),
    ]),
    ("a stub with a number that is no Word", "pushed-ending_in_jump-returns", ADAPTERS, [
        ("../abi/ffi/adapters/src/pushed.rt",
         "&runtime_words::b(0).bits().to_le_bytes()",
         "&1u32.to_le_bytes()"),
        ("../abi/ffi/adapters/proofs/Answers/Pushed.antt",
         """from Rattle.runtime_words.specs.Words use AreWords, no_words, one_more
""",
         """from Rattle.runtime_words.specs.Words use AreWords, is_udf, no_words, one_more
"""),
        ("../abi/ffi/adapters/proofs/Answers/Pushed.antt",
         """    let is : known.borrow-extend_from_slice-2.new ≡ start.bytes ++ little_endian 4 known.bits-2.result =
      appended known.extend_from_slice-2.ensures.value ∙ grind_qf only known.to_le_bytes-2.ensures.value in""",
         """    let is : known.borrow-extend_from_slice-2.new ≡ start.bytes ++ little_endian 4 1 =
      appended known.extend_from_slice-2.ensures.value ∙ grind_qf only known.to_le_bytes-2.ensures.value in"""),
        ("../abi/ffi/adapters/proofs/Answers/Pushed.antt",
         "(one_more before known.bits-2.ensures.is_word) in",
         "(one_more {w = 1} before (is_udf (omega only))) in"),
    ]),
]

# With one thread these give the same as the right words, and `Follows` is about one thread. It says nothing of order between
# threads, so it takes them. A proof about threads has to refuse them, and until then nobody may say that they are refused.
# (name, the steps, what to change)
ORDER_ONLY = [
    ("no barrier after a CASAL that fails", TO_THEORY, [
        (ENCODING,
         ", 0x54000040, 0xD50339BF ]",
         " ]"),
        (LENGTHS,
         ", 0x54000040, 0xD50339BF ]",
         " ]"),
        (THEORY + "Atomic.antt",
         """31 0 17, 0x54000040, 0xD50339BF ]
""",
         """31 0 17 ]
"""),
        (THEORY + "Atomic.antt",
         """three_registers 0xEB000000 31 0 17,
        0x54000040, 0xD50339BF ]) in""",
         "three_registers 0xEB000000 31 0 17 ]) in"),
        (THEORY + "Atomic.antt",
         "(to ≡ pc + 16)",
         "(to ≡ pc + 8)"),
        (THEORY + "Atomic.antt",
         "4 * length (address_words a) + 20 =",
         "4 * length (address_words a) + 12 ="),
        (THEORY + "Atomic.antt",
         "(Steps.then second barrier)) old address",
         "(Steps.then second _)) old address"),
        (THEORY + "Atomic.antt",
         """                (quiet_barrier (omega only sizes) barrier
                  (has_flags""",
         """                (settles (shown_with (Small.execute i to word found).bytes (at_end (omega only sizes)
                  (has_flags"""),
        (THEORY + "Atomic.antt",
         """(omega only sizes) taken))
                  λ last there. settles (shown_with (Small.execute i to word found).bytes
                    (at_end (omega only sizes) there))))))""",
         "(omega only sizes) taken))))))))"),
        (THEORY + "Follows.antt",
         """        and_word (omega only) (and_word (omega only) (and_word (omega only) no_words)))))
are_words (SpreadWide""",
         """        and_word (omega only) no_words)))
are_words (SpreadWide"""),
    ]),
    ("a barrier after a CASAL that stores", TO_THEORY, [
        (ENCODING,
         "0x54000040, 0xD50339BF",
         "0x54000041, 0xD50339BF"),
        (LENGTHS,
         "0x54000040, 0xD50339BF",
         "0x54000041, 0xD50339BF"),
        (THEORY + "Atomic.antt",
         "pc [ 0x54000040, 0xD50339BF ]",
         "pc [ 0x54000041, 0xD50339BF ]"),
        (THEORY + "Atomic.antt",
         "31 0 17, 0x54000040, 0xD50339BF ]",
         "31 0 17, 0x54000041, 0xD50339BF ]"),
        (THEORY + "Atomic.antt",
         "        0x54000040, 0xD50339BF ]) in",
         "        0x54000041, 0xD50339BF ]) in"),
        (DECODING,
         "(decode 0x54000040 ≡ some (branch_if 0 2))",
         "(decode 0x54000041 ≡ some (branch_if 1 2))"),
        (THEORY + "Atomic.antt",
         "by_flags (holds 0 now) refl",
         "by_flags (holds 1 now) refl"),
        (THEORY + "Atomic.antt",
         "→ holds 0 now ≡ equal →",
         "→ holds 1 now ≡ equal →"),
    ]),
    ("LDUR for LDAR", TO_THEORY, [
        (ENCODING,
         "ordered_words 0x08DFFC00",
         "ordered_words 0x38400000"),
        (LENGTHS,
         "place_word 0x08DFFC00",
         "place_word 0x38400000"),
        (THEORY + "Ordered.antt",
         "place_word 0x08DFFC00",
         "place_word 0x38400000"),
        (THEORY + "Follows.antt",
         "ordered_accesses 0x08DFFC00",
         "ordered_accesses 0x38400000"),
        (THEORY + "Follows.antt",
         "(opcode ≤ 0x08DFFC00)",
         "(opcode ≤ 0x38400000)"),
        (THEORY + "Memory.antt",
         "  loads_there : (i",
         "  pub loads_there : (i"),
        (THEORY + "Ordered.antt",
         "use is_load_acquire, is_store_release, log_of",
         "use is_load_there, is_store_release, log_of, number-lt"),
        (THEORY + "Ordered.antt",
         "use DoesAtOnce, at_once, finished, fitting",
         "use DoesAtOnce, at_once, finished, loads_there"),
        (THEORY + "Ordered.antt",
         "Operands use run_address",
         "Operands use run_address, there"),
        (THEORY + "Ordered.antt",
         """    at_once {i = LoadAcquire r w a} {to = to} {s = s} (word_at stands.is_at word) (omega only (stands.is_at, sizes))
      (is_load_acquire w r) refl
      (rw (same_bytes w, address) allowed)
      (finished (LoadAcquire r w a) to s _ tt refl
        (sets {now = now} r value _ sizes.0 sizes.2 (ap (◌% 2 ^ 64) loaded ∙ fitting w (effective a s) s.bytes) stands))
  where
    value : ℕ
    value = Small.load (Small.byte_count w) (effective a s) s.bytes

    loaded : RicherRuns.load_bytes (2 ^ log_of w) (now.registers.x 16 % 2 ^ 64) now.bytes ≡ value
    loaded =
        rw (same_bytes w, address) (
          same_load (Small.byte_count w) (effective a s) now.bytes
          ∙ ap (Small.load (Small.byte_count w) (effective a s)) stands.bytes)
""",
         """    loads_there (LoadAcquire r w a) r w a 16 0 _ (is_load_there (number r) (omega only (number-lt r)) w) refl tt (refl, refl)
      (record { word = word; sizes = sizes; is_general = omega; address = there now.registers address; allowed = allowed; stands = stands })
"""),
    ]),
    ("STUR for STLR", TO_THEORY, [
        (ENCODING,
         "ordered_words 0x089FFC00",
         "ordered_words 0x38000000"),
        (LENGTHS,
         "place_word 0x089FFC00",
         "place_word 0x38000000"),
        (THEORY + "Ordered.antt",
         "place_word 0x089FFC00",
         "place_word 0x38000000"),
        (THEORY + "Follows.antt",
         "ordered_accesses 0x089FFC00",
         "ordered_accesses 0x38000000"),
        (THEORY + "Follows.antt",
         "(opcode ≤ 0x08DFFC00)",
         "(opcode ≤ 0x38000000)"),
        (THEORY + "Ordered.antt",
         "is_no_hole, no_hole, on, reads_register",
         "is_no_hole, no_hole, no_stack, on, reads_register"),
        (THEORY + "Ordered.antt",
         "is_store_release, log_of",
         "is_store_there, log_of, number-lt"),
        (THEORY + "Ordered.antt",
         "use DoesAtOnce, at_once, finished, fitting",
         "use DoesAtOnce, at_once, finished, fitting, same_count"),
        (THEORY + "Ordered.antt",
         """Operands use run_address
""",
         """Operands use run_address, there
use Rattle.arm64_processor.specs.Lemmas.Operands as Plain
"""),
        (THEORY + "Ordered.antt",
         """(is_store_release w r) refl
      (rw (same_bytes w, address) allowed)""",
         """(is_store_there (number r) (omega only (number-lt r)) w) (no_stack 16 omega)
      (rw (same_count w, there now.registers address) allowed)"""),
        (THEORY + "Ordered.antt",
         """            rw (same_bytes w, address, reads_register r (is_no_hole r) stands, stands.bytes)
              (same_store """,
         """            rw (same_count w, there now.registers address, reads_register r (is_no_hole r) stands, stands.bytes)
              (Plain.same_store """),
    ]),
]

# The same as one that is refused, but right.
CONTROLS = [
    ("control, the same words for a processor whose registers are read as words", TO_THEOREMS, [
        ("theorems/lemmas/Linking.antt",
         """
mod _ (source""",
         """
from Arm64.State use Registers
from Prim.Native.Nat use ◌<◌, ◌^◌, ◌%◌
from Rattle.assembler.specs.Encoding use number
from Rattle.assembler.specs.Follows use Chip
from Rattle.assembler.specs.Instructions use Register

abbrev other_chip : Chip
other_chip = record arm64_chip { register = λ registers r. registers.x (number r) % 2 ^ 64 }

other_are_words : (registers : Registers) (r : Register) → other_chip.register registers r < 2 ^ 64
other_are_words registers r = omega only

mod _ (source"""),
    ]),
]
