#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Tests refused.py: a refusal counts if one error alone shows something false, whatever is printed before it, and never by two that
only do so together."""
import itertools, sys
sys.dont_write_bytecode = True
from refused import in_signature, judge, named_at

# What the checker says of "a store of a 16-bit constant writes 32". The first error is only about how a lemma spells it.
STORE = """error: as printed, the two types first differ where one has `changed_with` (expected), right after `Sound false (plain_op (AluImm op (Rm.Mem place) (I16 number))) (`, and the other has `changed` (found)
   --> compiler/backend/arm64/performs/lemmas/Changed.antt:589:64
    |
589 | changed_with_is_sound false op writes place (Imm.I16 number) = with_memory false op writes (Imm.I16 number) refl place
    |                                                                ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
      computed as far as they go, the first 4096 bytes of the two types are identical
      expected type `Sound false (plain_op (AluImm op (Rm.Mem place) (I16 number))) (changed_with false op place (I16 number))`
      but this has type `Sound false (plain_op (AluImm op (Rm.Mem place) (I16 number))) (changed (not (is_short op number)) 1 place (operation_with false false op 17 number))`
      one side (found) is shown computed, as a hole's goal is
      (to paste this, add: from Rattle.x64.types use AluImm, I16)

error: expected type `imm_log (I16 bits) ≡ width_log (width_for (I16 bits))`, but this has type `imm_log (I16 bits) ≡ imm_log (I16 bits)`
   --> compiler/backend/arm64/performs/lemmas/Stored.antt:208:22
    |
208 | log_is (Imm.I16 _) = refl
    |                      ^^^^
      computed as far as they go, the two types are `Path ℕ 2 1` (expected) and `Path ℕ 2 2` (found)
      `bits` is not in scope here, so what is shown does not paste back as it stands: the text binds it as `_`, at 208:17; write a name there first
      (to paste this, add: from Rattle.x64.types use I16)

found 2 errors
"""
AT = "\n   --> compiler/backend/arm64/performs/lemmas/"
SPELLED, FALSE = ("error: " + it for it in STORE.removesuffix("\nfound 2 errors\n").split("error: ")[1:])
# Errors that show nothing: a name that is gone, a proof with an argument too many, how words are spelled, and two that say
# that something else is small enough.
NAME = f"error: `loaded` is not in scope{AT}Moves.antt:3:1\n\n"
IMPORT = f"error: unused name `omega` in this `use` line{AT}Moves.antt:4:1\n\n"
TYPE = f"error: expected type `a ≡ b`, but this has type `𝕀`{AT}Moves.antt:9:1\n\n"
WORDS = f"error: expected type `some words ≡ some it → AreWords words`, but this has type `none ≡ some it → AreWords words`{AT}Moves.antt:12:1\n\n"
RANGE = f"error: expected type `near_word true 16 n 0 < 2 ^ 32`, but this has type `short_word true false 16 n < 2 ^ 32`{AT}Moves.antt:14:1\n\n"
REGISTER = f"error: expected type `16 < 32`, but this has type `17 < 32`{AT}Moves.antt:15:1\n\n"
NOTHING = [SPELLED, NAME, IMPORT, TYPE, WORDS, RANGE, REGISTER]
# These say something false, though they look much like those above.
LIMIT = f"error: expected type `n < 4096`, but this has type `n < 4097`{AT}Moves.antt:17:1\n\n"
OMEGA = f"error: `omega`: the goal does not follow from what it read{AT}Moves.antt:19:1\n\n"
EXAMPLES = ("lemmas/Looping.antt",)
EXAMPLE = f"error: `omega`: the goal does not follow from what it read{AT}Looping.antt:5:1\n\n"

# The real text, in both orders, gives the same answer and names the same place.
assert SPELLED + FALSE == STORE.removesuffix("\nfound 2 errors\n") and "Changed.antt:589" in SPELLED and "Stored.antt:208" in FALSE
for text in (STORE, FALSE + "\n\n" + SPELLED):
    it = judge(text)
    assert it.shown and it.place.endswith("Stored.antt:208") and "imm_log" in it.reason, it
assert judge(FALSE).shown and not judge(SPELLED).shown

# None of those that show nothing does so together with another, in either order.
for it in NOTHING: assert not judge(it).shown, it
for a, b in itertools.permutations(NOTHING, 2): assert not judge(a + b).shown, a + b
assert not judge("".join(NOTHING)).shown and judge(NAME + TYPE).place.endswith("Moves.antt:3")  # the first, if none counts

# One that counts does so behind each of them, and is the one that is named.
for wrong in (FALSE, LIMIT, OMEGA):
    for it in NOTHING:
        for text in (it + wrong, wrong + it): assert judge(text) == judge(wrong) and judge(text).shown, text

# An example is read only if there's no other error, wherever it stands.
for text in (EXAMPLE + NAME, NAME + EXAMPLE): assert not judge(text, examples=EXAMPLES).shown, text
assert judge(EXAMPLE, examples=EXAMPLES).shown and judge(EXAMPLE + LIMIT, examples=EXAMPLES).place.endswith("Moves.antt:17")

# With a claim, it has to be one error that both counts and stands in that lemma.
LEMMAS = """pub first : a ≡ b
first = refl

pub second : (n : ℕ) → P n
second zero = by_hand zero where
  by_hand : (n : ℕ) → P n
  by_hand n = omega
second (suc n) = omega
third : Q
third = refl
"""
def error(line, says="`omega`: the goal does not follow"): return f"error: {says}\n   --> x/lemmas/Own.antt:{line}:1\n\n"
def of(text, claim): return judge(text, lambda at: LEMMAS, claim)
for text in (error(2) + error(8), error(8) + error(2)):
    assert of(text, "second").shown and of(text, "second").claim == "second" and of(text, "first").claim == "first"
    assert not of(text, "third").shown and "it had to be refused in third" in of(text, "third").reason
assert not of(error(8, "`x` is not in scope") + error(2), "second").shown  # the one in the lemma shows nothing, and the other is elsewhere
assert not of(error(4) + error(1), None).shown  # a statement, of which no claim has been tried

# A later clause belongs to the lemma, and not to the helper that stands before it. A helper keeps its own.
assert [named_at(LEMMAS, n) for n in range(1, 11)] == ["first"] * 2 + ["first", "second", "second", "by_hand", "by_hand", "second", "third", "third"]
assert not in_signature(LEMMAS, 8, "second") and in_signature(LEMMAS, 4, "second")

assert not judge("").shown and not judge("out of memory").shown
print("ok: a refusal is judged error by error, in any order")
