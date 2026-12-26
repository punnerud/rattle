# SPDX-License-Identifier: Apache-2.0
"""Wrong variants that `prove.py` tries, each with a proof that follows the change as far as it is true.

The proof in the repository spells the right words, so any other word is refused there, a right one too. Here the lemmas spell
the wrong word and say what it does. Then only the claim that the change makes false is left to fail, and each variant names it.
Every text that is replaced has to be there exactly once."""

ENCODING = "over/compiler/backend/x86/assembler/specs/Encoding.antt"
LENGTHS = "over/compiler/backend/x86/assembler/lemmas/Words.antt"
ENCODER = "over/compiler/backend/x86/assembler/src/encode.rt"
ENCODER_ANSWERS = "over/compiler/backend/x86/assembler/proofs/Answers/Encode.antt"
DECODING, THEORY = "decoding/lemmas/Decoding.antt", "theory/lemmas/"
TO_THEORY = ["assembler contracts", "arm64_decoding contracts", "arm64_processor contracts", "arm64_theory contracts"]
TO_PROGRAMS = ["arm64_theorems contracts", "codegen contracts"]
TO_THEOREMS = ["arm64_theorems contracts"]
TO_LOADING = ["arm64_loading contracts"]
ASSEMBLER = ["assembler contracts", "assembler theorem"]
TABLES = ["tables contracts", "tables theorem"]
RUNTIME = ["runtime contracts", "runtime theorem"]
LINK = ["link contracts", "link theorem"]
ADAPTERS = ["adapters contracts", "adapters theorem"]
LEAVING = ["arm64_leaving contracts", "arm64_leaving theorem"]
LEAVES = "leaving/src/lib.rt"
OBJECT = ["object contracts", "object theorem"]
FITS = "../object/src/fits.rt"

CALLS = "order/lemmas/Calls.antt"
TO_MOVES = ["arm64_order contracts", "arm64_theorems contracts"]
TO_MOVED = TO_MOVES + ["arm64_darwin contracts"]

# (name, the lemma or function that has to refuse it, the steps, what to change)
REFUSED = [
    # The words of `write` and `read` (`order/lemmas/Calls.antt`) load and store the buffer, and nothing else.
    ("a call of `write` that loads one byte too few", "moves_all", TO_MOVES, [
        (CALLS, "accesses_of sends s = some (reads (s.x 1 % 2 ^ 64) (s.x 2 % 2 ^ 64))",
         "accesses_of sends s = some (reads (s.x 1 % 2 ^ 64) (s.x 2 % 2 ^ 64 - 1))")]),
    ("a call of `read` that stores one byte past its buffer", "moves_touches", TO_MOVES, [
        (CALLS, "accesses_of fills s = some (writes (s.x 1 % 2 ^ 64) (s.x 2 % 2 ^ 64))",
         "accesses_of fills s = some (writes (s.x 1 % 2 ^ 64) (s.x 2 % 2 ^ 64 + 1))")]),
    ("errno left as before by `read` and `write`", "tells_it", TO_MOVED, [
        (CALLS, "cond (eqb n 32) (moved_error s) (", "cond (eqb n 32) (s.x n) (")]),
    # The count and the error that the two words leave (`darwin/lemmas/Replying.antt`): no more than the rows allow, and no less.
    ("a count one past what was asked", "by_count", TO_MOVED, [
        (CALLS, "leb (answer s 0) (s.x 2 % 2 ^ 64) && ltb", "leb (answer s 0) (s.x 2 % 2 ^ 64 + 1) && ltb")]),
    ("an error one past 4095", "by_failed", TO_MOVED, [(CALLS, "(answer s 80 % 4095 + 1)", "(answer s 80 % 4096 + 1)")]),
    ("no error 4095", "reaches_failure", TO_MOVED, [(CALLS, "(answer s 80 % 4095 + 1)", "(answer s 80 % 4094 + 1)")]),
    ("no count as large as what was asked", "reaches_count", TO_MOVED, [
        (CALLS, "leb (answer s 0) (s.x 2 % 2 ^ 64) && ltb", "ltb (answer s 0) (s.x 2 % 2 ^ 64) && ltb")]),
    ("a success leaves no error", "reaches_count", TO_MOVED, [
        (CALLS, "(answer s 80 % 4095 + 1) (answer s 80)", "(answer s 80 % 4095 + 1) 0")]),
    ("a request above `INT_MAX` can't fail", "reaches_failure", TO_MOVED, [
        (CALLS, "cond (eqb (answer s 0) (2 ^ 64 - 1)) (2 ^ 64 - 1) (",
         "cond (eqb (answer s 0) (2 ^ 64 - 1) && leb (s.x 2 % 2 ^ 64) (2 ^ 31)) (2 ^ 64 - 1) (")]),
    ("any word will do where a `b` or `bl` is filled in", "is_branch", OBJECT, [
        (FITS, "word / 0x400_0000 % 32 == 5", "word / 0x400_0000 % 32 == 5 || word != 0")]),
    ("a page offset may be filled into a word of another kind", "fits", OBJECT, [
        (FITS, "is_add(read(bytes, offset + 4))", "(is_add(read(bytes, offset + 4)) || is_access(read(bytes, offset + 4)))")]),
    ("finished code that may write X18", "is_apart", LEAVING, [
        (LEAVES, "register < 18 || register >= 30", "register < 19 || register >= 30")]),
    ("finished code that may write X29", "is_apart", LEAVING, [
        (LEAVES, "register < 18 || register >= 30", "register < 18 || register >= 29")]),
    ("a pair may load any second register", "is_low", LEAVING, [
        (LEAVES, "\n        && (!is_pair || is_apart(word / 0x400 % 32))", "")]),
    ("an access may move any base", "is_low", LEAVING, [
        (LEAVES, "\n        && (!moves_base || is_apart(word / 32 % 32))", "")]),
    ("CASAL may hand back in any register", "is_low", LEAVING, [
        (LEAVES, "\n        && (word / 0x200000 % 512 != 71 || is_apart(word / 0x10000 % 32))", "")]),
    # The proof is left as it is. It is refused where the theorem hands the bound to `stays_small`, so this shows only that the
    # premise is used.
    ("an image of nearly 4 GiB", "runs_with", TO_PROGRAMS, [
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
         "from Prim.Native.Nat use suc, zero, ℕ, ◌<◌, ◌≤◌",
         "from Prim.Native.Nat use suc, zero, ℕ, ◌+◌, ◌<◌, ◌≤◌"),
        ("over/compiler/backend/codegen/lemmas/Theorem.antt",
         "      let can : image_size objects ≤ MAX_OFFSET → CanStart objects = λ small.",
         "      let can : image_size objects ≤ MAX_OFFSET + MAX_OFFSET → CanStart objects = λ small."),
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
    # What `HasCodeOf` says of the program as it was linked. The statement takes any proof of three facts, so each of them has to be there.
    ("the pointers of the image needn't fit", "mapped_with", TO_LOADING, [
        ("loading/specs/Mapping.antt",
         "All (λ it. All (PointerFits (size_of it.contents)) (pointers_of it.contents)) (definitions_of objects)",
         "All (λ it. All (λ pointer. pointer.offset ≡ pointer.offset) (pointers_of it.contents)) (definitions_of objects)"),
        ("loading/specs/Mapping.antt",
         "from std.List use List\n",
         "from std.List use List\nfrom std.Path use ◌≡◌\n"),
        ("loading/specs/Mapping.antt",
         "pointers_fit = all_fit;",
         "pointers_fit = λ k default inside i pointer is_pointer. omega only (all_fit k default inside i pointer is_pointer);")]),
    ("the branches needn't reach what they name", "mapped_with", TO_LOADING, [
        ("loading/specs/Mapping.antt",
         """        TargetsLand (address_in image) image.top (address_in image (symbol_of it))
          (relocations_of it.contents))""",
         "        All (λ r. r.offset ≡ r.offset) (relocations_of it.contents))"),
        ("loading/specs/Mapping.antt",
         "from std.List use List\n",
         "from std.List use List\nfrom std.Path use ◌≡◌\n"),
        ("loading/lemmas/Mapping.antt",
         "  pub all_land : AllLand image\n",
         """  pub all_land : AllLand image
  all_land _ _ _ _ _ _ = refl

  they_land :
      All
        (λ it.
          TargetsLand (address_in image) image.top (address_in image (symbol_of it))
            (relocations_of it.contents))
        (definitions_of objects)
"""),
        ("loading/lemmas/Mapping.antt",
         "  all_land k default inside j other listed _ =",
         "  they_land k default inside j other listed _ ="),
        ("loading/lemmas/Mapping.antt",
         "from RattleLanguage.Bytes use in_range\n",
         "from Rattle.runtime_theory.specs.Landing use TargetsLand\nfrom RattleLanguage.Bytes use in_range\nfrom RattleLemmas.Quantifiers use All\n")]),
    ("the statement doesn't promise that the tables are linked", "says_of_something", TO_THEOREMS, [
        ("theorems/specs/Runs.antt",
         "→ IsSound image ram\n        × (",
         "→ (PointersFit objects × AllLand image)\n        × ("),
        ("theorems/lemmas/Loading.antt",
         "      (is_sound source choices holds fits can region image ram started,\n        λ sound.",
         "      ((all_fit can image, all_land can image),\n        λ sound.")]),
    ("the statement speaks of facts that needn't be there", "says_of_something", TO_THEOREMS, [
        ("theorems/specs/Runs.antt",
         "→ IsSound image ram\n        × (",
         "→ (ram ≡ ram)\n        × ("),
        ("theorems/lemmas/Loading.antt",
         "      (is_sound source choices holds fits can region image ram started,\n        λ sound.",
         "      (refl,\n        λ sound.")]),
    ("an item may have any recipe, so growth isn't fixed", "same_updates", TO_THEOREMS, [
        ("theorems/specs/Runs.antt", "≡ recipes item", "≡ is_linked.recipe_of item"),
        ("theorems/lemmas/Loading.antt", "are_recipes = recipes_are_chosen source choices there space is_there fits holds refl;", "are_recipes = λ _. refl;"),
        ("theorems/lemmas/Loading.antt", "use recipes_are_chosen, tables_are_linked", "use tables_are_linked")]),
    ("another recipe for an item without one in the file", "same_recipe", TO_THEOREMS, [
        ("theorems/specs/Runs.antt", "use Choices, FitsBackend, HoldsCode\n", """use Choices, FitsBackend, HoldsCode
from Rattle.object.specs.Object use Definition
from Rattle.table_linking.specs.Objects use Choices as TableChoices, HoldsTables
from RattleDenotation.Program use Program
from RattleTables.Recipe use of_code
from std.Bool use Bool, false, true
from std.Option use none
"""),
        ("theorems/specs/Runs.antt", """
mod _ (source""", """
mod _ {program : Program} (choices : TableChoices) {definitions : List Definition}
    (holds : HoldsTables program choices definitions) where
  abbrev pub other_if : (item : Item) (test : Bool) → (test ≡ true → choices.has_recipe item ≡ true) → Recipe
  other_if item true exists = (holds.recipe item (exists refl)).recipe
  other_if _ false _ = record { argument_count = 0; word_count = 1; contents = of_code 0 none none }

  abbrev pub other_for : Item → Recipe
  other_for item = other_if item (choices.has_recipe item) λ exists. exists

mod _ (source"""),
        ("theorems/specs/Runs.antt", "from std.Path use ◌≡◌", "from std.Path use refl, ◌≡◌"),
        ("theorems/specs/Runs.antt", "from Rattle.table_linking.specs.Chosen use recipe_for\n", ""),
        ("theorems/specs/Runs.antt", "(recipe_for choices.tables holds.tables)", "(other_for choices.tables holds.tables)"),
        ("theorems/lemmas/Loading.antt", "use AllImplement, IsSound, WheneverLoaded", "use AllImplement, IsSound, WheneverLoaded, other_if"),
        ("theorems/lemmas/Loading.antt", "from std.Path use refl", """from Rattle.object.specs.Object use Definition
from Rattle.table_linking.specs.Chosen use recipe_if
from Rattle.table_linking.specs.Objects use Choices as TableChoices, HoldsTables
from RattleDenotation.Program use Program
from RattleTables.Table use Item
from std.Bool use Bool, false, true
from std.Path use refl, ◌∙◌, ◌≡◌

-- The recipes that were written are the same. The one for an item without any isn't.
pub same_recipe : {program : Program} (choices : TableChoices) {definitions : List Definition}
    (holds : HoldsTables program choices definitions)
    (item : Item) (test : Bool) (exists : test ≡ true → choices.has_recipe item ≡ true)
    → recipe_if choices holds item test exists ≡ other_if choices holds item test exists
same_recipe _ _ _ true _ = refl
same_recipe _ _ _ false _ = refl"""),
        ("theorems/lemmas/Loading.antt", "are_recipes = recipes_are_chosen source choices there space is_there fits holds refl;",
         """are_recipes = λ item. recipes_are_chosen source choices there space is_there fits holds refl item
              ∙ same_recipe choices.tables holds.tables item (choices.tables.has_recipe item) (λ exists. exists);""")]),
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
    # What the push decodes to follows its word, so what refuses it is the step that has to leave SP alone.
    ("a push that moves SP", "by_words", TO_THEORY, [
        (ENCODING,
         "push_word = 0xF81F8C90",
         "push_word = 0xF81F8FF0"),
        (DECODING,
         "str bits64 pre 16 4 504",
         "str bits64 pre 16 31 504"),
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
    # These four too do the same to one thread. `IsFollowed` asks for DMB ISHLD as the word after a CASAL.
    ("the barrier only where the CASAL fails", "exchanges", TO_THEORY, [
        (ENCODING,
         """(number r), 0xD50339BF,
      three_registers 0xEB000000 31 0 17 ]""",
         "(number r), three_registers 0xEB000000 31 0 17, 0x54000040, 0xD50339BF ]"),
        (LENGTHS,
         """(number r), 0xD50339BF,
        three_registers 0xEB000000 31 0 17 ]""",
         "(number r), three_registers 0xEB000000 31 0 17, 0x54000040, 0xD50339BF ]"),
        (THEORY + "Atomic.antt",
         "(number r), 0xD50339BF, three_registers 0xEB000000 31 0 17 ]",
         "(number r), three_registers 0xEB000000 31 0 17, 0x54000040, 0xD50339BF ]"),
        (THEORY + "Atomic.antt",
         """(number r), 0xD50339BF,
        three_registers 0xEB000000 31 0 17 ]""",
         "(number r), three_registers 0xEB000000 31 0 17, 0x54000040, 0xD50339BF ]"),
        (THEORY + "Atomic.antt",
         "4 * length (address_words a) + 16 =",
         "4 * length (address_words a) + 20 ="),
        (THEORY + "Atomic.antt",
         "(to ≡ pc + 12)",
         "(to ≡ pc + 16)"),
        (THEORY + "Atomic.antt",
         "(Steps.then first (Steps.then barrier (Steps.then compare _)))",
         "(Steps.then first (Steps.then compare over))"),
        (THEORY + "Atomic.antt",
         "(word_at after_it barrier)",
         "(word_at after_it compare)"),
        (THEORY + "Atomic.antt",
         """              (quiet_barrier (omega only sizes) (Steps.then barrier (Steps.then compare ends)) taken
                λ _ held.
                let here = with_pc (wrap (moved.pc + 4)) moved in
                quiet {next = with_flags (reg here 0) (invert (reg here 17)) 1
                    (with_pc (wrap (here.pc + 4))
                      (with_reg 31 (wrap (total (reg here 0) (invert (reg here 17)) 1)) here))}
                (word_at held.is_at compare) (omega only (held.is_at, sizes)) (is_subs 31 0 17 (omega only)) (refl, refl)
                (λ _. refl)
                (settles (shown_with (Small.execute i to word found).bytes
                  (at_end (omega only sizes)
                    (has_flags _ _ _ _ (exchanged (eqb word (s.register Rax % 256 ^ Small.byte_count w)))
                      (λ condition is_known.
                        rw (small_again result_is facts.1, result_is, expected)
                          (equal_only next word (s.register Rax % 256 ^ Small.byte_count w) condition facts.1
                            (expected_fits w (s.register Rax) (register-lt Rax old)) is_known))
                      (moves_on 31 (wrap (total (reg here 0) (invert (reg here 17)) 1))
                        (scratch_isn't_ours (omega only)) (omega only sizes) held))))))))""",
         """              (quiet {next = with_flags (reg moved 0) (invert (reg moved 17)) 1
                    (with_pc (wrap (moved.pc + 4))
                      (with_reg 31 (wrap (total (reg moved 0) (invert (reg moved 17)) 1)) moved))}
                (word_at taken.is_at compare) (omega only (taken.is_at, sizes)) (is_subs 31 0 17 (omega only)) (refl, refl)
                (λ _. refl)
                (over_barrier (omega only sizes) over
                  (has_flags _ _ _ _ (exchanged (eqb word (s.register Rax % 256 ^ Small.byte_count w)))
                    (λ condition is_known.
                      rw (small_again result_is facts.1, result_is, expected)
                        (equal_only next word (s.register Rax % 256 ^ Small.byte_count w) condition facts.1
                          (expected_fits w (s.register Rax) (register-lt Rax old)) is_known))
                    (moves_on 31 (wrap (total (reg moved 0) (invert (reg moved 17)) 1))
                      (scratch_isn't_ours (omega only)) (omega only sizes) taken))
                  λ last there. settles (shown_with (Small.execute i to word found).bytes
                    (at_end (omega only sizes) there))))))"""),
        (THEORY + "Atomic.antt",
         """  -- Puts a constant in X16.
""",
         """  is_over : decode 0x54000040 ≡ some (branch_if 0 2)
  unfolding decode
  is_over = refl

  over_barrier : {Then : Registers → Type 0} {s : Core} {now : Registers} {pc : ℕ}
      → (pc % 4 ≡ 0) × (pc + 8 < 2 ^ 47)
      → HasWords image pc [ 0x54000040, 0xD50339BF ]
      → Stands no_hole s pc (record { registers = now; bytes = s.bytes })
      → ((last : Registers)
          → Stands no_hole s (pc + 8) (record { registers = last; bytes = s.bytes })
          → Quietly arm64_chip image Then last)
      → Quietly arm64_chip image Then now
  over_barrier {Then} {s} {now} {pc} sizes (Steps.then first (Steps.then second _)) old rest =
      by_flags (holds 0 now) refl
    where
      goes_to : ℕ → Registers
      goes_to address = with_pc address now

      stays : {to address : ℕ}
          → address ≡ to
          → Stands no_hole s to (record { registers = goes_to address; bytes = s.bytes })
      stays there = record {
        is_at = there;
        register = old.register;
        xmm = old.xmm;
        wide = old.wide;
        flags = old.flags;
        bytes = refl;
      }

      by_flags : (equal : Bool) → holds 0 now ≡ equal → Quietly arm64_chip image Then now
      by_flags true is_so =
          quiet {next = goes_to (wrap (now.pc + 8))} (word_at old.is_at first) (omega only (old.is_at, sizes))
            is_over (refl, refl) (λ _. rw is_so refl)
            (rest _ (stays (omega only (old.is_at, sizes))))
      by_flags false is_so =
          let here : wrap (now.pc + 4) ≡ pc + 4 = omega only (old.is_at, sizes) in
          quiet {next = goes_to (wrap (now.pc + 4))} (word_at old.is_at first) (omega only (old.is_at, sizes))
            is_over (refl, refl) (λ _. rw is_so refl)
            (quiet {next = goes_to (wrap (wrap (now.pc + 4) + 4))} (word_at here second) (omega only (here, sizes))
              is_load_barrier (refl, refl) (λ _. refl)
              (rest _ (stays (omega only (here, sizes)))))

  -- Puts a constant in X16.
"""),
        (THEORY + "Atomic.antt",
         "use Instr, casal,",
         "use Instr, branch_if, casal,"),
        (THEORY + "Follows.antt",
         """and_word (omega only) (and_word (omega only) no_words))))
are_words (SpreadWide""",
         """and_word (omega only) (and_word (omega only) (and_word (omega only) no_words)))))
are_words (SpreadWide"""),
    ]),
    ("no barrier after a CASAL", "exchanges", TO_THEORY, [
        (ENCODING,
         """(number r), 0xD50339BF,
      three_registers 0xEB000000 31 0 17 ]""",
         "(number r), three_registers 0xEB000000 31 0 17 ]"),
        (LENGTHS,
         """(number r), 0xD50339BF,
        three_registers 0xEB000000 31 0 17 ]""",
         "(number r), three_registers 0xEB000000 31 0 17 ]"),
        (THEORY + "Atomic.antt",
         "(number r), 0xD50339BF, three_registers 0xEB000000 31 0 17 ]",
         "(number r), three_registers 0xEB000000 31 0 17 ]"),
        (THEORY + "Atomic.antt",
         """(number r), 0xD50339BF,
        three_registers 0xEB000000 31 0 17 ]""",
         "(number r), three_registers 0xEB000000 31 0 17 ]"),
        (THEORY + "Atomic.antt",
         "4 * length (address_words a) + 16 =",
         "4 * length (address_words a) + 12 ="),
        (THEORY + "Atomic.antt",
         "(to ≡ pc + 12)",
         "(to ≡ pc + 8)"),
        (THEORY + "Atomic.antt",
         "(Steps.then first (Steps.then barrier (Steps.then compare _)))",
         "(Steps.then first (Steps.then compare _))"),
        (THEORY + "Atomic.antt",
         "(word_at after_it barrier)",
         "(word_at after_it compare)"),
        (THEORY + "Atomic.antt",
         """              (quiet_barrier (omega only sizes) (Steps.then barrier (Steps.then compare ends)) taken
                λ _ held.
                let here = with_pc (wrap (moved.pc + 4)) moved in
                quiet {next = with_flags (reg here 0) (invert (reg here 17)) 1
                    (with_pc (wrap (here.pc + 4))
                      (with_reg 31 (wrap (total (reg here 0) (invert (reg here 17)) 1)) here))}
                (word_at held.is_at compare) (omega only (held.is_at, sizes)) (is_subs 31 0 17 (omega only)) (refl, refl)
                (λ _. refl)
                (settles (shown_with (Small.execute i to word found).bytes
                  (at_end (omega only sizes)
                    (has_flags _ _ _ _ (exchanged (eqb word (s.register Rax % 256 ^ Small.byte_count w)))
                      (λ condition is_known.
                        rw (small_again result_is facts.1, result_is, expected)
                          (equal_only next word (s.register Rax % 256 ^ Small.byte_count w) condition facts.1
                            (expected_fits w (s.register Rax) (register-lt Rax old)) is_known))
                      (moves_on 31 (wrap (total (reg here 0) (invert (reg here 17)) 1))
                        (scratch_isn't_ours (omega only)) (omega only sizes) held))))))))""",
         """              (quiet {next = with_flags (reg moved 0) (invert (reg moved 17)) 1
                    (with_pc (wrap (moved.pc + 4))
                      (with_reg 31 (wrap (total (reg moved 0) (invert (reg moved 17)) 1)) moved))}
                (word_at taken.is_at compare) (omega only (taken.is_at, sizes)) (is_subs 31 0 17 (omega only)) (refl, refl)
                (λ _. refl)
                (settles (shown_with (Small.execute i to word found).bytes (at_end (omega only sizes)
                  (has_flags _ _ _ _ (exchanged (eqb word (s.register Rax % 256 ^ Small.byte_count w)))
                    (λ condition is_known.
                      rw (small_again result_is facts.1, result_is, expected)
                        (equal_only next word (s.register Rax % 256 ^ Small.byte_count w) condition facts.1
                          (expected_fits w (s.register Rax) (register-lt Rax old)) is_known))
                    (moves_on 31 (wrap (total (reg moved 0) (invert (reg moved 17)) 1))
                      (scratch_isn't_ours (omega only)) (omega only sizes) taken))))))))"""),
        (THEORY + "Follows.antt",
         """and_word (omega only) (and_word (omega only) no_words))))
are_words (SpreadWide""",
         """and_word (omega only) no_words)))
are_words (SpreadWide"""),
    ]),
    ("a NOP for the barrier", "exchanges", TO_THEORY, [
        (ENCODING,
         """(number r), 0xD50339BF,
      three_registers 0xEB000000 31 0 17 ]""",
         "(number r), 0xD503201F, three_registers 0xEB000000 31 0 17 ]"),
        (LENGTHS,
         """(number r), 0xD50339BF,
        three_registers 0xEB000000 31 0 17 ]""",
         "(number r), 0xD503201F, three_registers 0xEB000000 31 0 17 ]"),
        (THEORY + "Atomic.antt",
         "(number r), 0xD50339BF, three_registers 0xEB000000 31 0 17 ]",
         "(number r), 0xD503201F, three_registers 0xEB000000 31 0 17 ]"),
        (THEORY + "Atomic.antt",
         """(number r), 0xD50339BF,
        three_registers 0xEB000000 31 0 17 ]""",
         "(number r), 0xD503201F, three_registers 0xEB000000 31 0 17 ]"),
        (THEORY + "Atomic.antt",
         "(0xD50339BF ∷ rest)",
         "(0xD503201F ∷ rest)"),
        (THEORY + "Atomic.antt",
         "(omega only (old.is_at, sizes)) is_load_barrier (refl, refl)",
         "(omega only (old.is_at, sizes)) is_nop.0 (refl, refl)"),
        (THEORY + "Atomic.antt",
         "is_load_barrier, is_movk",
         "is_load_barrier, is_nop, is_movk"),
    ]),
    ("the barrier after the comparison", "exchanges", TO_THEORY, [
        (ENCODING,
         """(number r), 0xD50339BF,
      three_registers 0xEB000000 31 0 17 ]""",
         "(number r), three_registers 0xEB000000 31 0 17, 0xD50339BF ]"),
        (LENGTHS,
         """(number r), 0xD50339BF,
        three_registers 0xEB000000 31 0 17 ]""",
         "(number r), three_registers 0xEB000000 31 0 17, 0xD50339BF ]"),
        (THEORY + "Atomic.antt",
         "(number r), 0xD50339BF, three_registers 0xEB000000 31 0 17 ]",
         "(number r), three_registers 0xEB000000 31 0 17, 0xD50339BF ]"),
        (THEORY + "Atomic.antt",
         """(number r), 0xD50339BF,
        three_registers 0xEB000000 31 0 17 ]""",
         "(number r), three_registers 0xEB000000 31 0 17, 0xD50339BF ]"),
        (THEORY + "Atomic.antt",
         "(Steps.then first (Steps.then barrier (Steps.then compare _)))",
         "(Steps.then first (Steps.then compare after))"),
        (THEORY + "Atomic.antt",
         "(word_at after_it barrier)",
         "(word_at after_it compare)"),
        (THEORY + "Atomic.antt",
         """              (quiet_barrier (omega only sizes) (Steps.then barrier (Steps.then compare ends)) taken
                λ _ held.
                let here = with_pc (wrap (moved.pc + 4)) moved in
                quiet {next = with_flags (reg here 0) (invert (reg here 17)) 1
                    (with_pc (wrap (here.pc + 4))
                      (with_reg 31 (wrap (total (reg here 0) (invert (reg here 17)) 1)) here))}
                (word_at held.is_at compare) (omega only (held.is_at, sizes)) (is_subs 31 0 17 (omega only)) (refl, refl)
                (λ _. refl)
                (settles (shown_with (Small.execute i to word found).bytes
                  (at_end (omega only sizes)
                    (has_flags _ _ _ _ (exchanged (eqb word (s.register Rax % 256 ^ Small.byte_count w)))
                      (λ condition is_known.
                        rw (small_again result_is facts.1, result_is, expected)
                          (equal_only next word (s.register Rax % 256 ^ Small.byte_count w) condition facts.1
                            (expected_fits w (s.register Rax) (register-lt Rax old)) is_known))
                      (moves_on 31 (wrap (total (reg here 0) (invert (reg here 17)) 1))
                        (scratch_isn't_ours (omega only)) (omega only sizes) held))))))))""",
         """              (quiet {next = with_flags (reg moved 0) (invert (reg moved 17)) 1
                    (with_pc (wrap (moved.pc + 4))
                      (with_reg 31 (wrap (total (reg moved 0) (invert (reg moved 17)) 1)) moved))}
                (word_at taken.is_at compare) (omega only (taken.is_at, sizes)) (is_subs 31 0 17 (omega only)) (refl, refl)
                (λ _. refl)
                (quiet_barrier (omega only sizes) after
                  (has_flags _ _ _ _ (exchanged (eqb word (s.register Rax % 256 ^ Small.byte_count w)))
                    (λ condition is_known.
                      rw (small_again result_is facts.1, result_is, expected)
                        (equal_only next word (s.register Rax % 256 ^ Small.byte_count w) condition facts.1
                          (expected_fits w (s.register Rax) (register-lt Rax old)) is_known))
                    (moves_on 31 (wrap (total (reg moved 0) (invert (reg moved 17)) 1))
                      (scratch_isn't_ours (omega only)) (omega only sizes) taken))
                  λ _ there. settles (shown_with (Small.execute i to word found).bytes
                    (at_end (omega only sizes) there))))))"""),
    ]),
    # To one thread each does the same. `Orders` says which instructions an atomic access may be made by.
    ("LDUR for LDAR", "does_ordered", TO_THEORY, [
        (ENCODING,
         "words_of (LoadAcquire r w a) = ordered_words 0x08DFFC00",
         "words_of (LoadAcquire r w a) = ordered_words 0x38400000"),
        (LENGTHS,
         "place_word 0x08DFFC00",
         "place_word 0x38400000"),
        (DECODING,
         "decode (place_word 0x08DFFC00 w (number r)) ≡ some (richer (load_acquire (log_of w) (number r) 16))",
         "decode (place_word 0x38400000 w (number r)) ≡ some (ldr (size_for w) unscaled (number r) 16 0)"),
        (THEORY + "Follows.antt",
         "(opcode ≤ 0x08DFFC00)",
         "(opcode ≤ 0x38400000)"),
        (THEORY + "Follows.antt",
         "ordered_accesses 0x08DFFC00 w",
         "ordered_accesses 0x38400000 w"),
        (THEORY + "Ordered.antt",
         "ordered_code (LoadAcquire r w _) = place_word 0x08DFFC00",
         "ordered_code (LoadAcquire r w _) = place_word 0x38400000"),
        (THEORY + "Ordered.antt",
         """use Arm64.RicherRuns
""",
         """use Arm64.Execute
from Arm64.Decode use unscaled
use Arm64.RicherRuns
use Rattle.arm64_processor.specs.Lemmas.Operands
from Rattle.arm64_decoding.specs.Lemmas.Decoding use size_for
from Rattle.arm64_theory.specs.Lemmas.Memory use same_count
"""),
        (THEORY + "Ordered.antt",
         """(is_load_acquire w r) refl
      (may_access rights tt (rw (same_bytes w, address) allowed))""",
         """(is_load_acquire w r) refl
      (may_access rights tt (rw (same_count w, Operands.there now.registers address) allowed))"""),
        (THEORY + "Ordered.antt",
         "loaded : RicherRuns.load_bytes (2 ^ log_of w) (now.registers.x 16 % 2 ^ 64) now.bytes ≡ value",
         "loaded : Execute.load (Execute.byte_count (size_for w)) (Execute.access_address unscaled 16 0 now.registers) now.bytes ≡ value"),
        (THEORY + "Ordered.antt",
         """        rw (same_bytes w, address) (
          same_load""",
         """        rw (same_count w, Operands.there now.registers address) (
          Operands.same_load"""),
    ]),
    ("STUR for STLR", "does_ordered", TO_THEORY, [
        (ENCODING,
         "words_of (StoreRelease w a r) = ordered_words 0x089FFC00",
         "words_of (StoreRelease w a r) = ordered_words 0x38000000"),
        (LENGTHS,
         "place_word 0x089FFC00",
         "place_word 0x38000000"),
        (DECODING,
         "decode (place_word 0x089FFC00 w (number r)) ≡ some (richer (store_release (log_of w) (number r) 16))",
         "decode (place_word 0x38000000 w (number r)) ≡ some (str (size_for w) unscaled (number r) 16 0)"),
        (THEORY + "Follows.antt",
         "(opcode ≤ 0x08DFFC00)",
         "(opcode ≤ 0x38000000)"),
        (THEORY + "Follows.antt",
         "ordered_accesses 0x089FFC00 w",
         "ordered_accesses 0x38000000 w"),
        (THEORY + "Ordered.antt",
         "ordered_code (StoreRelease w _ r) = place_word 0x089FFC00",
         "ordered_code (StoreRelease w _ r) = place_word 0x38000000"),
        (THEORY + "Ordered.antt",
         """use Arm64.RicherRuns
""",
         """use Arm64.Execute
from Arm64.Decode use unscaled
use Arm64.RicherRuns
use Rattle.arm64_processor.specs.Lemmas.Operands
from Rattle.arm64_decoding.specs.Lemmas.Decoding use size_for
from Rattle.arm64_theory.specs.Lemmas.Memory use same_count
"""),
        (THEORY + "Ordered.antt",
         """(is_store_release w r) refl
      (may_access rights tt (rw (same_bytes w, address) allowed))""",
         """(is_store_release w r) refl
      (may_access rights tt (rw (same_count w, Operands.there now.registers address) allowed))"""),
        (THEORY + "Ordered.antt",
         """rw (same_bytes w, address, reads_register r (is_no_hole r) stands, stands.bytes)
              (same_store""",
         """rw (same_count w, Operands.there now.registers address, reads_register r (is_no_hole r) stands, stands.bytes)
              (Operands.same_store"""),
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
        ("../runtime/proofs/Answers/Darwin.antt", "let bits = known.bits.result in", "let bits : ℕ = 1 in"),
        ("../runtime/proofs/Answers/Darwin.antt",
         """    let found = known.word.ensures.value (omega only (known.loop-index-test.is, known.count-2.ensures.value.0)) in
    let one_more_word =
      take_more (take words.count words.words) known.loop-index.index bits (found ∙ ap some (sym known.bits.ensures.value)) in
""", ""),
        ("../runtime/proofs/Answers/Darwin.antt",
         "(one_more are_words known.bits.ensures.is_word)",
         "(one_more {w = 1} are_words (is_udf (omega only)))"),
        ("../runtime/proofs/Answers/Darwin.antt",
         """      ∙ sym (one_more_byte (take known.loop-index.index (take words.count words.words)) bits)
      ∙ sym (ap bytes_of one_more_word)
""", """      ∙ grind_qf only are_bytes
"""),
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
    ("the encoder puts 4096 in ADD's twelve bits", "encode-sum-short_sum-requires", ASSEMBLER, [
        (ENCODER,
         "if n < 4096 {",
         "if n <= 4096 {"),
        (ENCODER_ANSWERS,
         """pub encode-encode-returns-clause-bytes : goal.encode-encode-returns-clause-bytes-goal
""",
         """pub encode-sum-short_sum-requires : goal.encode-sum-short_sum-requires-goal
encode-sum-short_sum-requires known =
    let fits : known.args.n < 4096 = omega only known.if-n-le4096.is in
    grind_qf

pub encode-encode-returns-clause-bytes : goal.encode-encode-returns-clause-bytes-goal
"""),
    ]),
    ("the encoder puts 4096 in SUB's twelve bits", "encode-sum-short_sum-then-n-ge18446744073709547520-requires", ASSEMBLER, [
        (ENCODER,
         "n > 0xFFFF_FFFF_FFFF_F000",
         "n >= 0xFFFF_FFFF_FFFF_F000"),
        (ENCODER_ANSWERS,
         """pub encode-encode-returns-clause-bytes : goal.encode-encode-returns-clause-bytes-goal
""",
         """pub encode-sum-short_sum-then-n-ge18446744073709547520-requires : goal.encode-sum-short_sum-then-n-ge18446744073709547520-requires-goal
encode-sum-short_sum-then-n-ge18446744073709547520-requires known =
    let fits : 2 ^ 64 - 1 - known.args.n + 1 < 4096 = omega only known.if-n-ge18446744073709547520.is in
    grind_qf

pub encode-encode-returns-clause-bytes : goal.encode-encode-returns-clause-bytes-goal
"""),
    ]),
    ("the encoder takes MOVZ alone for 2 ^ 16", "encode-constant-returns", ASSEMBLER, [
        (ENCODER,
         "if n < 1 << 16 {",
         "if n <= 1 << 16 {"),
        (ENCODER_ANSWERS,
         "encode-constant-returns known = grind (usual, encoding, code_bytes-append)",
         """encode-constant-returns known = elim known.if-n.branch [
  | inl way ↦
    let fits : known.args.n < 2 ^ 16 = omega only way.if-n.is in
    grind (usual, encoding, code_bytes-append)
  | inr way ↦ grind (usual, encoding, code_bytes-append)
]"""),
        (ENCODER_ANSWERS,
         """from std.List use append-nil
""",
         """from std.List use append-nil
from std.Logic use inl, inr
"""),
    ]),
    ("the encoder takes MOVN alone for one number more", "encode-constant-returns", ASSEMBLER, [
        (ENCODER,
         "n >= 0xFFFF_FFFF_FFFF_0000",
         "n >= 0xFFFF_FFFF_FFFE_FFFF"),
        (ENCODER_ANSWERS,
         "encode-constant-returns known = grind (usual, encoding, code_bytes-append)",
         """encode-constant-returns known = elim known.if-n.branch [
  | inl one ↦ grind (usual, encoding, code_bytes-append)
  | inr one ↦ elim one.if-n-else-n.branch [
    | inl two ↦ grind (usual, encoding, code_bytes-append)
    | inr two ↦ elim two.if-n-ge18446744073709486079.branch [
      | inl way ↦
        let fits : 2 ^ 64 - 2 ^ 16 ≤ known.args.n = omega only way.if-n-ge18446744073709486079.is in
        grind (usual, encoding, code_bytes-append)
      | inr way ↦ grind (usual, encoding, code_bytes-append)
    ]
  ]
]"""),
        (ENCODER_ANSWERS,
         "use ℕ, ◌+◌, ◌-◌, ◌<◌, ◌^◌",
         "use ℕ, ◌+◌, ◌-◌, ◌<◌, ◌^◌, ◌≤◌"),
        (ENCODER_ANSWERS,
         """from std.List use append-nil
""",
         """from std.List use append-nil
from std.Logic use inl, inr
"""),
    ]),
    ("a short jump over a branch with the same condition", "skips_if_not", TO_THEORY, [
        (ENCODING,
         "[ 0x54000040 + inverted_code c ]",
         "[ 0x54000040 + condition_code c ]"),
        (DECODING,
         "decode (0x54000040 + inverted_code c) ≡ some (branch_if (inverted_code c) 2)",
         "decode (0x54000040 + condition_code c) ≡ some (branch_if (condition_code c) 2)"),
        (THEORY + "Control.antt",
         "pub arrives_at : {image",
         """skips_if_not : (c : Condition) (registers : Registers)
    → holds (condition_code c) registers ≡ not (holds (condition_code c) registers)
skips_if_not Equal registers = refl
skips_if_not _ registers = grind_qf only

pub arrives_at : {image"""),
        (THEORY + "Control.antt",
         """      by_test true holds words =
          on (one_jump (Relative (JumpIf c) distance) (JumpIf c) (pc + 4) to distance tt refl (rw holds refl) refl
            (fits.1, fits.0) site.can_execute.0 (omega only sizes) words
            (goes_to (pc + 4) next
              (rw (inverts c now.registers, is_held, holds) (omega only (here, sizes))) site.stands))
      by_test false fails _ =
          arrives_at (Relative (JumpIf c) distance) to s tt refl
            (goes_to (Small.destination (Relative (JumpIf c) distance) to s) next
              (rw (inverts c now.registers, is_held, fails) (grind_qf only (here, sizes))) site.stands)

      by_words : HasWords image pc (words_of (Relative (JumpIf c) distance))
          → Does (Relative (JumpIf c) distance) to s now
      by_words (then first rest) =
          first_step (word_at here first) (omega only (here, sizes)) """,
         """      by_test true holds words =
          on (one_jump (Relative (JumpIf c) distance) (JumpIf c) (pc + 4) to distance tt refl (rw holds refl) refl
            (fits.1, fits.0) site.can_execute.0 (omega only sizes) words
            (goes_to (pc + 4) next
              (rw (skips_if_not c now.registers, is_held, holds) (omega only (here, sizes))) site.stands))
      by_test false fails _ =
          arrives_at (Relative (JumpIf c) distance) to s tt refl
            (goes_to (Small.destination (Relative (JumpIf c) distance) to s) next
              (rw (skips_if_not c now.registers, is_held, fails) (grind_qf only (here, sizes))) site.stands)

      by_words : HasWords image pc (words_of (Relative (JumpIf c) distance))
          → Does (Relative (JumpIf c) distance) to s now
      by_words (then first rest) =
          first_step (word_at here first) (omega only (here, sizes)) """),
    ]),
    ("a short jump that nobody notes", "assembler-impl-Assembler-jump_as-invariant_of-self", ASSEMBLER, [
        ("over/compiler/backend/x86/assembler/src/assembler.rt",
         "self.has_near = self.has_near | is_near_form(op);",
         "self.has_near = self.has_near | is_near_form(op) & false;"),
    ]),
    ("a plain load of a shared word", "line-add-returns-clause-appends", TABLES, [
        ("../abi/tables/src/line.rt",
         "asm.emit(Instruction::load_shared(to, from))",
         "asm.emit(Instruction::Mov(to, assembler::Source::Mem(from)))"),
        ("../abi/tables/proofs/Answers/Line.antt",
         "line-add-returns-clause-appends known = grind (usual, elements)",
         """line-add-returns-clause-appends known = elim known.match-line.branch [
  | inl way ↦ grind (usual, elements)
  | inr rest ↦ elim rest [
    | inl way ↦
      let same : known.args.asm.old ≡ known.not-then.asm = grind usual in
      rw (way.in-LoadShared.is, same) way.emit-in-LoadShared.ensures.appends
    | inr way ↦ grind (usual, elements)
  ]
]"""),
    ]),
    ("the linker takes a branch that is too far", "reach-check_batch_in-returns-then-not-lands_in", LINK, [
        ("../link/src/reach.rt",
         """        if !lands_in(definition, layout) {
            return Err(Error::TooFar(definition.declaration().name().clone()));""",
         """        if !lands_in(definition, layout) {
            return Ok(());""")]),
    ("the linker asks whether a branch reaches across half the image", "reach-lands_in-returns-then-all_reach", LINK, [
        ("../link/proofs/Answers/Reach.antt",
         """        rw (← known.sizes.ensures.value, ← known.padded_total-size.ensures.value,
            ← known.contents.ensures.value, ← known.relocations-relocations.ensures.value,
            ← known.all_reach.ensures.value)
          known.if-all_reach.is))""",
         """        grind_qf only
          (known.sizes.ensures.value, known.padded_total-size.ensures.value,
           known.contents.ensures.value, known.relocations-relocations.ensures.value,
           known.all_reach.ensures.value, known.if-all_reach.is)))"""),
        ("../link/src/reach.rt", "if all_reach(relocations, size) {", "if all_reach(relocations, size / 2) {")]),
    # The words of the mapping call that `map_pages` makes, on macOS.
    ("the words of a mapping write its start before they clear its pages", "told_at", TO_THEOREMS, [
        ("theorems/lemmas/InProcess.antt",
         "      → (word_at (a + 2 ^ 64) ≡ to_map_zeros) × (word_at (a + 2 ^ 64 + 2 ^ 64) ≡ to_map_start)",
         "      → (word_at (a + 2 ^ 64) ≡ to_map_start) × (word_at (a + 2 ^ 64 + 2 ^ 64) ≡ to_map_zeros)")]),
    ("a mapping's start is written in 7 bytes", "tells_as", ["arm64_order contracts", *TO_THEOREMS], [
        ("order/lemmas/Calls.antt",
         "map_access tells_start s = some (writes ((start_written s).x 0 % 2 ^ 64) 8)",
         "map_access tells_start s = some (writes ((start_written s).x 0 % 2 ^ 64) 7)")]),
    ("a mapping takes a start that the mask of 2 MiB forbids", "by_misplaced", ["arm64_order contracts", *TO_THEOREMS], [
        ("order/lemmas/Calls.antt",
         "asked s = record (sized s) { x = λ n. cond (eqb n 128 && is_misplaced s) 0 ((sized s).x n) }",
         "asked s = sized s")]),
]

# Those that do the same to one thread, and that no theorem refuses. There are none now.
# (name, the steps, what to change)
ORDER_ONLY = []

# The same as one that is refused, but right.
CONTROLS = [
    ("control, only a comment in the check of a relocation's word", OBJECT, [
        (FITS, "/// Where the first relocation is that", "/// The place of the first relocation that")]),
    ("control, only a comment in the check for X18 to X29", LEAVING, [
        (LEAVES, "/// Whether each word is by the rule.", "/// Whether each word is by this rule.")]),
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
    ("control, the same with the load that the listing asks for", TABLES, [
        ("../abi/tables/src/line.rt",
         "asm.emit(Instruction::load_shared(to, from))",
         "asm.emit(Instruction::LoadAcquire(to, assembler::Width::Bits64, from))"),
        ("../abi/tables/proofs/Answers/Line.antt",
         "line-add-returns-clause-appends known = grind (usual, elements)",
         """line-add-returns-clause-appends known = elim known.match-line.branch [
  | inl way ↦ grind (usual, elements)
  | inr rest ↦ elim rest [
    | inl way ↦
      let same : known.args.asm.old ≡ known.not-then.asm = grind usual in
      rw (way.in-LoadShared.is, same) way.emit-in-LoadShared.ensures.appends
    | inr way ↦ grind (usual, elements)
  ]
]"""),
    ]),
    ("control, the same proof with the linker's right question", LINK, [
        ("../link/proofs/Answers/Reach.antt",
         """        rw (← known.sizes.ensures.value, ← known.padded_total-size.ensures.value,
            ← known.contents.ensures.value, ← known.relocations-relocations.ensures.value,
            ← known.all_reach.ensures.value)
          known.if-all_reach.is))""",
         """        grind_qf only
          (known.sizes.ensures.value, known.padded_total-size.ensures.value,
           known.contents.ensures.value, known.relocations-relocations.ensures.value,
           known.all_reach.ensures.value, known.if-all_reach.is)))""")]),
]
