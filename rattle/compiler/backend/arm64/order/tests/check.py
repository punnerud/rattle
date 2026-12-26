#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""check.py: checks this crate's files with $ANTT alone, sees wrong variants refused, and runs litmus.c on this Mac.

../../prove.py proves the crate. This shows that its rules are needed: each variant breaks one rule or one statement,
and has to be refused in the declaration that is named beside it."""
import json, os, re, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.realpath(__file__))
CRATE, CACHE = os.path.dirname(HERE), os.path.realpath(HERE + "/../../../abi/tables/cache")
ORDER, FIXED, GRAPH, TABLES, SEQUENCE, EXAMPLE, PLAIN, WORDS, FEELS, NEEDS, TURNS, FAILING, WEAK, PAIRED, TOWER, IN_TURNS, DRAWN, PASSING, STEPPED, ON_ARM64, SETTLED, NEEDED, OF_RUN, MACHINE, MEETS, ROOTED, FOLLOWED, BY_WORDS, CALLS, BOTH, FENCED, COMPILED, TOUCHED, MAPPED, REUSED = "Order", "Fixed", "Graph", "Tables", "Sequence", "Example", "Plain", "Words", "Feels", "Needs", "Turns", "Failing", "Weak", "Paired", "Tower", "InTurns", "Drawn", "Passing", "Stepped", "OnArm64", "Settled", "Needed", "OfRun", "Machine", "Meets", "Rooted", "Followed", "ByWords", "Calls", "Both", "Fenced", "Compiled", "Touched", "Mapped", "Reused"
STARTING = "Starting"
GRANTING = "Granting"
GATED_RUN = "GatedRun"
PLACING, STARTED, LIFTED, SPAWNED, HANDED, LATE = "Placing", "Started", "Lifted", "Spawned", "Handed", "Late"
CLEARED = "Cleared"
MODEL = os.path.realpath(HERE + "/../../model")

WRONG = [  # what breaks, the file, the old text, the new, and who has to refuse it
    ("no barrier stands before the call that starts a thread", FENCED, "pub has_barrier : word_at at ≡ 0xD5033BBF\n  pub is_word : word_at (at + 4) < 2 ^ 32\n  pub offset : ℕ\n  pub is_call : decode (word_at (at + 4)) ≡ some (richer (Richer.call offset))\n\n-- ## In a run", "pub has_barrier : word_at at ≡ 0xD503201F\n  pub is_word : word_at (at + 4) < 2 ^ 32\n  pub offset : ℕ\n  pub is_call : decode (word_at (at + 4)) ≡ some (richer (Richer.call offset))\n\n-- ## In a run", "barrier_before_call"),
    ("a turn that finds 0 at the gate opens it", STARTING, "[ | yes _ ↦ none | no _ ↦ some n ]", "[ | yes _ ↦ some n | no _ ↦ some n ]", "shut_on"),
    ("the turn that starts a thread stores 0 at its gate", STARTING, "one_at gate a = cond (is_gate gate a) (some 1) none", "one_at gate a = cond (is_gate gate a) (some 0) none", "opens_it"),
    ("the turn that starts a thread stores at the next one's gate", STARTING, "one_at gate a = cond (is_gate gate a) (some 1) none", "one_at gate a = cond (is_gate (suc gate) a) (some 1) none", "opens_it"),
    ("a refused start opens a gate", GRANTING, "(cond (eqb (answer s 0 % 2 ^ 32) 0 && ltb (answer s 71) bound) (some (gate_of (answer s 71))) none) none", "(some (gate_of (answer s 71))) none", "refused"),
    ("a granted start opens the next thread's gate", GRANTING, "(cond (eqb (answer s 0 % 2 ^ 32) 0 && ltb (answer s 71) bound) (some (gate_of (answer s 71))) none) none", "(cond (eqb (answer s 0 % 2 ^ 32) 0 && ltb (answer s 71) bound) (some (gate_of (suc (answer s 71)))) none) none", "granted"),
    ("each turn of the step that starts opens the gate", GRANTING, "opens t j h = cond (at_first t j) (granting (where_is t j h)) none", "opens t j h = cond true (granting (where_is t j h)) none", "once"),
    ("a gate is a byte that the code can reach", GRANTING, "gates t = cond (eqb t 0) none (some (gate_of (capped t)))", "gates t = cond (eqb t 0) none (some t)", "its_gate"),
    ("a load after a swap isn't ordered after its store", GRAPH, "after_swap : {r w y : ℕ} → Pair r w → g.by_system w ≡ false → Before w y → Accesses y → Ob w y",
     "after_swap : {r w y : ℕ} → Pair r w → g.by_system w ≡ false → Before w y → Accesses y → Ob r y", "reads_after"),
    ("a swap may read its own store", GRAPH, "g.slot r ≤ g.slot w → ⊥", "g.slot r < g.slot w → ⊥", "reads_after"),
    ("a missed store of another thread says nothing", GRAPH, "missed : {r w : ℕ} → Misses r w → Apart r w → Ob r w",
     "missed : {r w : ℕ} → Misses r w → Apart r w → Ob w r", "misses_before"),
    ("a store may land inside a swap", GRAPH, "Overwrites own w → Apart r own) → ⊥", "Overwrites own w → Apart r own) → Ob r v", "acts_at_once"),
    ("a thread may miss its own store", GRAPH, "not_missed : (w r : ℕ) → Before w r → Misses r w → ⊥",
     "not_missed : (w r : ℕ) → Before w r → Misses r w → Ob w r", "misses_before"),
    ("a plain store may write the word", ORDER, "⊎ ((g.kind w ≡ swap_store) × (g.by_system w ≡ false))\n", "⊎ Stores g w\n", "stores_in_order"),
    ("the word needn't be fixed", FIXED, "          → cache.is_fixed (states.tables (suc (at.place known))) address ≡ true\n", "          → true ≡ true\n", "sees_fixed"),
    ("the load is only later in its thread", FIXED, "          → Ob g known q\n", "          → (g.thread known ≡ g.thread q) × g.slot known < g.slot q\n", "sees_fixed"),
    ("a swap that stores sees its own store", FIXED, "(states.tables (at.place w)) address\n      swaps_state r w", "(states.tables (suc (at.place w))) address\n      swaps_state r w", "swaps_state"),
    ("a swap may change other words", SEQUENCE, "        → cache.bytes after address ≡ cache.bytes before address\n", "        → cache.bytes after address ≡ cache.bytes after address\n", "with_swap"),
    ("an exchange stores another value", TABLES, "≡ cond (eqb other (g.location store)) (g.value store)", "≡ cond (eqb other (g.location store)) (g.version store)", "changes_by_exchange"),
    ("the good run's LDAR may be an LDR", EXAMPLE, "shares acquire_load 0", "shares plain_load 0", "never_stale"),
    ("a run without LDAR can't go wrong because its loads are in order", EXAMPLE, "early = row 0 1 3 4 5 6 7 2", "early = row 0 1 2 3 4 5 6 7", "stale_without_order"),
    ("what a thread does before a release needn't come before it", GRAPH, "Accesses x → Before x w → Releases w → Ob x w", "Accesses x → Before x w → Releases w → Ob w x", "is_handed_over"),
    ("what a thread does after an acquire needn't come after it", GRAPH, "Acquires r → Before r y → Accesses y → Ob r y", "Acquires r → Before r y → Accesses y → Ob y r", "is_handed_over"),
    ("starting a thread orders nothing", GRAPH, "g.slot f < g.started_at (g.thread own) → Fences own → Ob f own", "g.slot f < g.started_at (g.thread own) → Fences own → Ob own f", "is_there_at_start"),
    ("a store that depends on a load needn't come after it", GRAPH, "g.depends r w ≡ true → Ob r w", "g.depends r w ≡ true → Ob w r", "never_from_nothing"),
    ("the loads explain each other even if both stores depend on them", EXAMPLE, "circle_with_one : IsFormed (circle true false) × IsAllowed (circle true false)", "circle_with_one : IsFormed (circle true true) × IsAllowed (circle true true)", "circle_with_one"),
    ("one dependency is enough to forbid the circle", EXAMPLE, "never_from_nothing : IsAllowed (circle true true)", "never_from_nothing : IsAllowed (circle true false)", "never_from_nothing"),
    ("the thread finds another store than the sign", PLAIN, "      → ReadsFrom g sign finds", "      → ReadsFrom g w finds", "is_handed_over"),
    ("the data has later stores", PLAIN, "Overwrites g w later → ⊥", "Overwrites g w later → later ≡ later", "is_the_last"),
    ("STR for the STLR can't go wrong because the data lands first", EXAMPLE, "late = row 0 1 5 2 3 4 6 7", "late = row 0 1 2 3 4 5 6 7", "untold_without_release"),
    ("with STLR the data may be missed", EXAMPLE, "tells plain_store acquire_load", "tells release_store acquire_load", "untold_without_release"),
    ("with LDAR the data may be missed", EXAMPLE, "tells release_store plain_load", "tells release_store acquire_load", "untold_without_acquire"),
    ("LDAR is a plain load", WORDS, "(load_acquire _ _ _)) = acquire_load", "(load_acquire _ _ _)) = plain_load", "ldar_is"),
    ("STLR is a plain store", WORDS, "(store_release _ _ _)) = release_store", "(store_release _ _ _)) = plain_store", "stlr_is"),
    ("the guard is LDUR", WORDS, "guard_is : events 0xC8DFFE21", "guard_is : events 0xF85F00C1", "guard_is"),
    ("the guard is LDXR", WORDS, "guard_is : events 0xC8DFFE21", "guard_is : events 0xC85F7E21", "guard_is"),
    ("LDUR and LDAR do the same", WORDS, "(events 0xF85F00C1 now ≡ events 0xC8DFFE21 now)", "(events 0xF85F00C1 now ≡ events 0xF85F00C1 now)", "old_guard_is"),
    ("an LDADDAL that drops its result acquires", WORDS, "drops_result (ldaddal _ _ t _) = eqb t 31", "drops_result (ldaddal _ _ t _) = false", "dropped_add_is"),
    ("a CASAL that fails stores", WORDS, "cond (stores_too i now)", "cond true", "failed_cas_is"),
    ("DMB ISHLD is a DMB ISH", WORDS, "0xD50339BF) (some [ record { kind = load_fence;", "0xD50339BF) (some [ record { kind = fence;", "load_fence_is"),
    ("a CASAL that fails orders what came before it, without a fence", FAILING, "never_with_fence : IsAllowed (fails false true)", "never_with_fence : IsAllowed (fails false false)", "never_with_fence"),
    ("the fence doesn't matter", FAILING, "allowed_as_it_is : IsFormed (fails false false) × IsAllowed (fails false false)", "allowed_as_it_is : IsFormed (fails false true) × IsAllowed (fails false true)", "allowed_as_it_is"),
    ("DMB ISHLD orders nothing before it", GRAPH, "Loads r → Before r f → LoadFences f → Ob r f", "Loads r → Before r f → LoadFences f → Ob f r", "never_with_fence"),
    ("ISB is a fence", WORDS, "(eqb word 0xD5033BBF)", "(eqb word 0xD5033FDF)", "isb_is"),
    # What a word's results come from, where the unsound direction is to feel too much.
    ("a place is felt though nothing differs", FEELS, "  pub differs : ¬ (result one ≡ result other)\n", "  pub differs : result one ≡ result one\n", "zero_isn't_felt"),
    ("the lemma without its last place", FEELS, "places = 71", "places = 70", "agrees"),
    ("a flag that two states needn't agree in", FEELS, "  pub z : 67 ≡ place → s.z ≡ t.z\n", "  pub z : 71 ≡ place → s.z ≡ t.z\n", "goes_on"),
    ("MOVK ends what was in its register", FEELS, "0xD2800001 bytes 1) 0 place", "0xF2800001 bytes 1) 0 place", "write_ends_it"),
    ("X2 for XZR", FEELS, "¬ Feels (gives 0x8B0203E0 bytes 0) 31", "¬ Feels (gives 0x8B0203E0 bytes 0) 2", "zero_isn't_felt"),
    # Which loads a store needs. The first four say too much, the last two too little.
    ("a load goes into every register", NEEDS, "  pub differs : ¬ (leaves word one spot registers ≡ leaves word other spot registers)\n",
     "  pub differs : leaves word one spot registers ≡ leaves word one spot registers\n", "loads_x1_only"),
    ("a branch after the store counts", NEEDS, "by_branch : {step : ℕ} → step ≤ step_of store", "by_branch : {step : ℕ} → step ≤ suc (step_of store)", "overwritten_isn't_needed"),
    ("an address after the store counts", NEEDS, "        → step ≤ step_of store\n        → Reaches load step from\n",
     "        → step ≤ suc (step_of store)\n        → Reaches load step from\n", "overwritten_isn't_needed"),
    ("a register that is written keeps what it had", NEEDS, "0xD2800001", "0xF2800001", "movz_drops_x1"),
    ("the flag Z isn't followed", NEEDS, "place_of zeroed = 67", "place_of zeroed = 68", "agree_by_spot"),
    ("an address that the store doesn't need", NEEDS, "× ((step : ℕ) → step ≤ step_of store → (bytes : Bytes)", "× ((step : ℕ) → step ≤ suc (step_of store) → (bytes : Bytes)", "acts_alike"),
    # The threads' turns.
    ("an LDAR may come before the STLR before it", GRAPH, "→ Before w r → Acquires r → Ob w r", "→ Before w r → Acquires r → Ob w w", "in_program_order"),
    ("nothing passes an STLR", TURNS, "Acquires g x ⊎ (In x g.size × (g.kind x ≡ swap_store) × (g.by_system x ≡ false))\n      → Ob g x y", "Acquires g x ⊎ Releases g x\n      → Ob g x y", "nothing_passes"),
    # Threads that take turns.
    ("nothing orders what is before a failed compare-exchange, as without the barrier", WEAK,
     "→ code.is_fenced t k (weak.gave t) ≡ true → Writes t j\n        → weak.place t i < weak.place t j",
     "→ code.is_fenced t k (weak.gave t) ≡ true → Writes t j\n        → 0 ≤ 0", "doesn't_stop"),
    ("a failed compare-exchange orders without its barrier", WEAK, "→ code.is_fenced t k (weak.gave t) ≡ true → Writes t j", "→ code.is_fenced t k (weak.gave t) ≡ code.is_fenced t k (weak.gave t) → Writes t j", "drawn_is_kept"),
    ("a store needn't come after what it needs", WEAK,
     "weak.needs t i j → i < j → weak.place t i < weak.place t j",
     "weak.needs t i j → i < j → 0 ≤ 0", "writes_right"),
    ("what a load gave of the thread's own store needn't come from what that needed", WEAK,
     "→ weak.needs t i k → weak.needs t i j\n",
     "→ weak.needs t i k → weak.needs t i k\n", "needs_up_to"),
    ("an acquire orders nothing", WEAK,
     "atomic t i ≡ true → Reads t i → weak.place t i < weak.place t j",
     "atomic t i ≡ true → Reads t i → 0 ≤ 0", "joined_place"),
    ("a release orders nothing", WEAK,
     "atomic t j ≡ true → Writes t j → weak.place t i < weak.place t j",
     "atomic t j ≡ true → Writes t j → 0 ≤ 0", "no_later_place"),
    ("a thread's atomics may change places", WEAK,
     "atomic t i ≡ true → atomic t j ≡ true\n        → weak.place t i < weak.place t j",
     "atomic t i ≡ true → atomic t j ≡ true\n        → 0 ≤ 0", "all_there"),
    ("a load may come before the store that it reads", WEAK,
     "¬ (u ≡ t)\n        → weak.place u i < weak.place t j",
     "¬ (u ≡ t)\n        → 0 ≤ 0", "not_older"),
    ("a load that misses a store may come after it", WEAK,
     "        → weak.place t j < weak.place u i\n",
     "        → 0 ≤ 0\n", "not_newer"),
    ("an older store may come after a newer one", WEAK,
     "        → weak.place u i < weak.place v k\n",
     "        → 0 ≤ 0\n", "newer"),
    ("a thread may miss its own store in the weaker rules", WEAK,
     "        → Older a (weak.from t j a) t i → ⊥\n",
     "        → Older a (weak.from t j a) t i → 0 ≤ 0\n", "not_newer_next"),
    ("a thread's stores may land in another order", WEAK,
     "        → weak.rank a t i < weak.rank a t j\n",
     "        → 0 ≤ 0\n", "newer"),
    ("atomics of two sizes don't race", PAIRED,
     "      ⊎ ((b : ℕ) × (¬ (covers_at code first s u j b ≡ covers_at code first s v i b)))\n\n",
     "      ⊎ ((b : ℕ) × (¬ (covers_at code first s u j b ≡ covers_at code first s u j b)))\n\n", "later_kept"),
    ("a plain load races with nothing", PAIRED,
     "    pub touches : NextTouches code first other s address\n",
     "    pub touches : (n : ℕ) × (next_writes code first other s address ≡ some n)\n", "race"),
    ("part of a run may read from what isn't in it", IN_TURNS,
     "          → weak.from t j a ≡ some (u, i) → i < ends u)",
     "          → weak.from t j a ≡ some (u, i) → i < suc i)", "is_kept_too"),
    ("only the first thread goes on", TOWER,
     "    all : (t : ℕ) → t < p → Moved (suc p) turns next t\n",
     "    all : (t : ℕ) → t < p → Moved (suc p) turns next 0\n", "a_round"),
    ("an access gives what is in memory without its place", IN_TURNS,
     "    pub gave : (n t j a : ℕ) → Done code first (run code first (turns n)) t j\n",
     "    pub gave : (n t j a : ℕ) → Is weak t j\n", "runs_in_turns"),
    ("another thread's store needn't come before all parts of the load that sees it", GRAPH,
     "g.is_one y z ≡ true → Ob x z",
     "g.is_one y z ≡ true → Ob x y", "root_seen"),
    ("a thread's load may come after its own later store to the place", GRAPH,
     "g.by_system x ≡ false → g.by_system w ≡ false → Ob x w",
     "g.by_system x ≡ false → g.by_system w ≡ false → Ob w x", "lands_after"),
    ("an STLR orders what is before it with what is after it", WEAK,
     "atomic t k ≡ true → HasNeeds t k\n        → code.is_fenced t k (weak.gave t) ≡ true",
     "atomic t k ≡ true → single t k ≡ false\n        → code.is_fenced t k (weak.gave t) ≡ true", "drawn_is_kept"),
    ("the barrier may come after the store", DRAWN,
     "(g.slot f < d.number t j)",
     "(g.slot f < suc (d.number t j))", "lands_after"),
    ("a store depends on a load for one byte only", DRAWN,
     "g.depends (d.load t i a) (d.store t j b) ≡ true)\n\n  pub record IsDrawn",
     "g.depends (d.load t i a) (d.store t j a) ≡ true)\n\n  pub record IsDrawn", "by_dependency"),
    ("an atomic access may share its instruction with a plain one", DRAWN,
     "i < j → IsAtomic t i ⊎ IsAtomic t j →",
     "i < j → IsAtomic t i × IsAtomic t j →", "drawn_is_kept"),
    ("one instruction may store a byte twice", DRAWN,
     "Covering t j a → d.number t i < d.number t j",
     "Covering t j a → d.number t i ≤ d.number t j", "not_missed_here"),
    ("the bytes of a store may land at different times", DRAWN,
     "        → g.is_one (d.store t j a) (d.store t j b) ≡ true",
     "        → g.is_one (d.store t j a) (d.store t j a) ≡ true", "missed_first"),
    ("the bytes of a load may be loaded at different times", DRAWN,
     "→ g.is_one (d.load t j a) (d.load t j b) ≡ true",
     "→ g.is_one (d.load t j a) (d.load t j a) ≡ true", "seen_after"),
    ("an update may store a byte that it doesn't load", DRAWN,
     "Reading t j a → Covering t j b → Reading t j b",
     "Reading t j a → Covering t j b → Reading t j a", "goes_first"),
    ("an update that changes nothing may leave another value", DRAWN,
     "        → Reading t j a × (g.value (d.store t j a) ≡ d.gave t j a)",
     "        → Reading t j a × (g.value (d.store t j a) ≡ g.value (d.store t j a))", "is_silent"),
    ("an atomic store may be plain", DRAWN,
     "        → Releases g (d.store t j a)",
     "        → Stores g (d.store t j a)", "goes_before"),
    ("an atomic load may be plain", DRAWN,
     "Reading t j a → Acquires g (d.load t j a)",
     "Reading t j a → Loads g (d.load t j a)", "goes_first"),
    ("a call needs no barrier before or after it", DRAWN, "(f : ℕ) × Fences g f × (g.thread f ≡ suc t) × (d.number t i < g.slot f) × (g.slot f < d.number t j)",
     "(f : ℕ) × In f g.size × (g.thread f ≡ suc t) × (d.number t i < g.slot f) × (g.slot f < d.number t j)", "when_parted"),
    ("the barrier before or after a call may be a DMB ISHLD", DRAWN, "(f : ℕ) × Fences g f × (g.thread f ≡ suc t) × (d.number t i < g.slot f) × (g.slot f < d.number t j)",
     "(f : ℕ) × LoadFences g f × (g.thread f ≡ suc t) × (d.number t i < g.slot f) × (g.slot f < d.number t j)", "when_parted"),
    ("the barrier of a call may come before the earlier access", DRAWN, "(f : ℕ) × Fences g f × (g.thread f ≡ suc t) × (d.number t i < g.slot f) × (g.slot f < d.number t j)",
     "(f : ℕ) × Fences g f × (g.thread f ≡ suc t) × (g.slot f ≤ d.number t i) × (g.slot f < d.number t j)", "when_parted"),
    ("the barrier of a call may come after the later access", DRAWN, "(f : ℕ) × Fences g f × (g.thread f ≡ suc t) × (d.number t i < g.slot f) × (g.slot f < d.number t j)",
     "(f : ℕ) × Fences g f × (g.thread f ≡ suc t) × (d.number t i < g.slot f) × (d.number t j ≤ g.slot f)", "when_parted"),
    ("any two steps of the kernel's are of one call", OF_RUN, "table_and_page _ _ = false", "table_and_page _ _ = true", "two_kinds"),
    ("the kernel's update may be taken for a CASAL's", DRAWN, "→ (g.by_system (d.store t j a) ≡ false) ⊎ (Walled t j ×",
     "→ (g.by_system (d.store t j a) ≡ g.by_system (d.store t j a)) ⊎ (Walled t j ×", "from_a_write"),
    ("what was loaded is another store's value", PASSING, "source = row 0 0 0 2 0 0 0 0;", "source = row 0 0 0 0 0 0 0 0;", "is_a_run"),
    ("the store is said not to need what was loaded", PASSING, "Wants (suc zero) zero (suc zero) = Unit", "Wants (suc zero) zero (suc zero) = ⊥", "follows"),
    # The accesses of the ARM64 model.
    ("a step may need the access after it", STEPPED, "  pub is_begun : (thread slot : ℕ) → first thread (number thread slot) ≤ slot\n",
     "  pub is_begun : (thread slot : ℕ) → first thread (number thread slot) ≤ suc slot\n", "same_at"),
    ("a step finds what a later access gave", STEPPED, "        (now slot address)\n", "        (now (suc slot) address)\n", "same_found"),
    ("an access may be of another step than the one it lies in", STEPPED, "slot < first thread (suc step) → number thread slot ≡ step", "slot < first thread (suc step) → step ≡ step", "alike_by_access"),
    ("the pieces of LDAR are plain loads", ON_ARM64, "is_ldar (chip (richer (load_acquire _ _ _))) = true", "is_ldar (chip (richer (load_acquire _ _ _))) = false", "load_kind"),
    ("a plain store is STLR", ON_ARM64, "is_stlr _ = false", "is_stlr _ = true", "store_kind"),
    ("a load counts as a store", ON_ARM64, "in_kind i (some (reads address size)) = loads (is_ldar i) address size",
     "in_kind i (some (reads address size)) = stores (is_ldar i) address size", "is_as_said"),
    ("what a store needs may be given differently", SETTLED, "        → gave access a ≡ other access a) where", "        → gave access a ≡ gave access a) where", "given_alike"),
    ("the way is the same after the store too", SETTLED, "    pub same_way : (step : ℕ) → step ≤ last_step\n", "    pub same_way : (step : ℕ) → step ≤ suc last_step\n", "same_way"),
    ("an update's own load isn't among its needs", NEEDED, "NeedsIt t i j ⊎ (i ≡ j) → other", "NeedsIt t i j ⊎ (suc i ≡ j) → other", "settled"),
    ("a load may find a store after it", NEEDED, "(store < later) × (parts.number", "(later < store) × (parts.number", "no_later"),
    ("an update between needn't write", NEEDED, "finds t later store → Writes t store\n", "finds t later store → Reads t store\n", "way_of"),
    ("an update that a need goes by may come after the store", DRAWN, "    pub not_after : between ≤ j\n", "    pub not_after : between ≤ suc j\n", "by_update"),
    # A run of the machine.
    ("a step may find another byte's value", OF_RUN, "(g.value (g.source (r.load t n a))) 0\n\n    pub record IsRun", "(g.value (g.source (r.load t n 0))) 0\n\n    pub record IsRun", "state_is"),
    ("a thread may go on from anywhere", OF_RUN, "r.before t (suc n) ≡ steps.next (r.before t n) (got t n)", "r.before t (suc n) ≡ r.before t (suc n)", "state_is"),
    ("the two loads of an LDP are single-copy atomic together", OF_RUN,
     "          → r.piece_of t n a ≡ r.piece_of t n b → g.is_one (r.load t n a) (r.load t n b) ≡ true\n",
     "          → r.piece_of t n a ≡ r.piece_of t n a → g.is_one (r.load t n a) (r.load t n b) ≡ true\n", "has_events"),
    ("two accesses of a step may have the same byte", OF_RUN, "          → slot ≡ r.piece_of t n a\n", "          → slot ≡ slot\n", "is_its"),
    ("an update may be torn", OF_RUN, "≡ true → parts.first t (suc n) ≡ suc (parts.first t n)", "≡ true → parts.first t n ≤ parts.first t (suc n)", "own_is"),
    ("a store may leave another value", OF_RUN, "            × (g.value (r.store t n a) ≡ steps.leaves (r.before t n) (got t n) a)", "            × (g.value (r.store t n a) ≡ g.value (r.store t n a))", "its_value"),
    ("a load may be said to store", OF_RUN, "may_store (loads _ _ _) it = it ≡ false", "may_store (loads _ _ _) it = Unit", "left_is"),
    ("an update that stores nothing may leave something else", OF_RUN, "in_all parts.limit (does_here t n) a ≡ true → steps.leaves (r.before t n) (got t n) a ≡ got t n a", "in_all parts.limit (does_here t n) a ≡ true → got t n a ≡ got t n a", "wrote_it"),
    ("an update that has to store may leave it out", OF_RUN, "→ steps.may_fail (r.before t n) ≡ false\n          → r.stores_too t n ≡ true", "→ steps.may_fail (r.before t n) ≡ false\n          → is_update (does_here t n) ≡ true", "is_drawn"),
    ("what is after a compare-exchange needn't be a barrier", STEPPED, "(orders (next s bytes) ≡ some load_fence)", "(orders (next s bytes) ≡ orders (next s bytes))", "is_drawn"),
    ("the first example has a NOP after its CASALB", MEETS, "(cond (eqb pc 4) 0xD50339BF", "(cond (eqb pc 4) 0xD503201F", "barriers"),
    ("the compiler's barrier stands only where the CASAL fails", COMPILED,
     "(cond (eqb pc 8) 0xD50339BF (cond (eqb pc 12) 0xEB11001F\n      (cond (eqb pc 16) 0xAA1103E0 ",
     "(cond (eqb pc 8) 0xEB11001F (cond (eqb pc 12) 0x54000040\n      (cond (eqb pc 16) 0xD50339BF ", "has_barrier"),
    ("a barrier's event may be of another kind", OF_RUN, "× In f g.size × (g.kind f ≡ kind) ×", "× In f g.size × (g.kind f ≡ g.kind f) ×", "fence_at"),
    ("any word is a barrier", ON_ARM64, "(some load_fence) none)\n\n", "(some load_fence) (some fence))\n\n", "barrier_is"),
    ("DMB ISHST is a barrier for loads", ON_ARM64, "cond (eqb word 0xD50339BF) (some load_fence) none", "cond (eqb word 0xD5033ABF) (some load_fence) none", "barrier_is"),
    ("a run with fewer dependencies is allowed with more", BY_WORDS, "fewer r w ≡ true → g.depends r w ≡ true) where", "g.depends r w ≡ true → fewer r w ≡ true) where", "still_ob"),
    ("the graph has a dependency where the words have none", BY_WORDS, "holds (is_dependency load store))", "true)", "allowed_by_words"),
    ("a dependency is of the access and not of its bytes", BY_WORDS, "stored ≡ store\n", "stored ≡ load\n", "words_depend"),
    ("a store depends on what comes after it", BY_WORDS, "its_gives ReadsOwn thread from to", "its_gives ReadsOwn thread to from", "words_depend"),
    # By the access and not by the step, and a run that meets it all.
    ("the other half of an LDP goes to the first register too", NEEDS, "registers a ≡ false → one a ≡ other a", "registers a ≡ false → one a ≡ one a", "ldp_second"),
    ("a store needs what the byte after it comes from", NEEDS, "pub not_after : far < parts.offset t access + parts.size t access", "pub not_after : far < suc (parts.offset t access + parts.size t access)", "needs_first_half"),
    ("two accesses of a step may share a byte", STEPPED, "→ offset thread slot + size thread slot ≤ offset thread later", "→ offset thread slot + size thread slot ≤ suc (offset thread later)", "only_one"),
    ("the example's store depends on X4", MEETS, "eqb (half load) 1 && eqb store 35", "eqb (half load) 2 && eqb store 35", "has_dependencies"),
    ("the example's barrier comes after the store", MEETS, "(cond (eqb x 35) 3 1)", "(cond (eqb x 35) 3 4)", "has_events"),
    ("the example's CASALB stores", MEETS, "stores_too = λ _ n. eqb n 3;", "stores_too = λ _ n. eqb n 0;", "has_events"),
    ("the example's STP stores one register twice", NEEDS, "stp = 0xA9000861", "stp = 0xA9000461", "second_half_doesn't"),
    # A store that a load finds by way of an update that left the value as it was, and all of it joined.
    ("a load that reads the store itself comes after it", ROOTED, "pub root_passed : ¬ (f ≡ s) →", "pub root_passed : ¬ (f ≡ suc s) →", "root_passed"),
    ("a store needs a store that loads nothing", NEEDED, "itself : {i j : ℕ} → i ≡ j → Reads t i →", "itself : {i j : ℕ} → i ≡ j → Writes t i →", "it_reads"),
    ("a load may read the store itself where another update is said to be between", FOLLOWED, "× ¬ (its_drawing.store t k a ≡ g.source", "× (its_drawing.store t k a ≡ g.source", "goes"),
    ("only stores that order have dependencies", FOLLOWED, "≡ false\n        → NeedsIt", "≡ true\n        → NeedsIt", "goes"),
    ("the example's other threads run the same words", MEETS, "start (suc _) = still", "start (suc _) = blank", "stands_still"),
    ("munmap frees pages when it fails", CALLS, "(cond (eqb (answer s 0) 0) (pages_in (size_asked s) * (page_bytes its)) 0)", "(pages_in (size_asked s) * (page_bytes its))", "failed_frees_nothing"),
    ("munmap doesn't keep X19", CALLS, "ltb 18 n && ltb n 30", "ltb 19 n && ltb n 30", "left_b6"),
    ("munmap touches nothing", CALLS, "page_access spoils s = some (writes (s.x 0 % 2 ^ 64) (cond (eqb (answer s 0) 0) (pages_in (size_asked s) * (page_bytes its)) 0))", "page_access spoils s = none", "b3"),
    ("how much a call frees needn't be the same", NEEDS, "→ Feels (size_in (word step) bytes) (place_of from)", "→ Feels (address_in (word step) bytes) (place_of from)", "acts_alike"),
    ("the barrier before a call may come too early", OF_RUN, "× (n < m) × (m < later) × (steps.orders (r.before t m) ≡ some fence)", "× (n ≤ m) × (m < later) × (steps.orders (r.before t m) ≡ some fence)", "parted_by"),
    ("the barrier after a call may come too late", OF_RUN, "× (n < m) × (m < later) × (steps.orders (r.before t m) ≡ some fence)", "× (n < m) × (m ≤ later) × (steps.orders (r.before t m) ≡ some fence)", "parted_by"),
    ("DMB ISHLD around a call is enough", OF_RUN, "× (n < m) × (m < later) × (steps.orders (r.before t m) ≡ some fence)", "× (n < m) × (m < later) × (steps.orders (r.before t m) ≡ some load_fence)", "parted_by"),
    ("a store may depend on a load across a call", FOLLOWED, "from < n → n ≤ to → (arm64", "from < n → n < to → (arm64", "some_call"),
    ("the second example has no barrier after its call", BOTH, "(cond (eqb pc 32) 0xD5033BBF", "(cond (eqb pc 32) 0xD50339BF", "barrier_b5"),
    ("the second example's LDADDALB adds 1", BOTH, "cond (eqb n 0) 1 (cond (eqb n 1) 1 ", "cond (eqb n 0) 1 (cond (eqb n 1 || eqb n 2) 1 ", "swap_here"),
    ("the second example's last store needs no load", BOTH, "(cond (eqb pc 8) 0x38400003", "(cond (eqb pc 8) 0x38400001", "needs_it"),
    ("the second example's store isn't STLRB", BOTH, "0x089FFC01", "0x38000001", "a1"),
    # The compiler's forms.
    ("a jump may lead in between a form's words", FENCED, "(n ≡ suc m) × ((at_step t m).pc ≡ from)", "(n ≡ suc m) × ((at_step t m).pc ≡ (at_step t m).pc)", "before_first"),
    ("a store that Arm lets a failed CASAL make changes a table's word", TABLES, "word_of executable before (g.location store) ≡ g.value store\n", "g.value store ≡ g.value store\n", "changes_nothing"),
    ("nothing is asked before the call", FENCED, "pub has_barrier : word_at at ≡ 0xD5033BBF", "pub has_barrier : word_at at ≡ word_at at", "before_first"),
    ("nothing is asked after the call", FENCED, "pub has_other : word_at (at + 8) ≡ 0xD5033BBF", "pub has_other : word_at (at + 8) ≡ word_at (at + 8)", "after_second"),
    ("the program has no barrier after the call", COMPILED, "(cond (eqb pc 28) 0xD5033BBF", "(cond (eqb pc 28) 0xD503201F", "is_called"),
    # What an instruction touches.
    ("an instruction doesn't go on by the last byte that it loads", TOUCHED, "address ≤ a → a < address + size → one a ≡ other a", "address ≤ a → suc a < address + size → one a ≡ other a", "same_load"),
    ("a store leaves its own last byte", TOUCHED, "Spares (some (writes address size)) a = (address + size ≤ 2 ^ 64) × ¬ ((address ≤ a) × (a < address + size))", "Spares (some (writes address size)) a = (address + size ≤ 2 ^ 64) × ¬ ((address ≤ a) × (suc a < address + size))", "leaves_the_rest"),
    ("an STP may go round the end of memory", TOUCHED, "Stores (some (writes address size)) a = (address + size ≤ 2 ^ 64)", "Stores (some (writes address size)) a = (address ≤ address)", "stores_the_same"),
    ("what an update stores doesn't depend on memory", TOUCHED, "Stores _ _ = ⊥", "Stores _ _ = Unit", "stores_the_same"),
    ("what an update leaves doesn't depend on what it loaded", TOUCHED, "→ SameLoaded (access_of i s) one other\n    → Updates", "→ SameLoaded (access_of i s) one one\n    → Updates", "updates_the_same"),
    ("the steps after an access have to fit too", STEPPED, "can = λ t j now. all_below (suc (parts.number t j))", "can = λ t j now. all_below (suc (suc (parts.number t j)))", "code"),
    ("a step that orders may have several pieces", STEPPED, "→ (does_order d ≡ true → parts.first t (suc n) ≡ suc (parts.first t n))\n    → ((a", "→ (does_order d ≡ true → d ≡ d)\n    → ((a", "fits_it"),
    ("a race may be between accesses that no thread can come to", PAIRED, "    pub other_can : code.can other (s.slot other) (s.gave other) ≡ true\n", "    pub other_can : code.can other (suc (s.slot other)) (s.gave other) ≡ true\n", "race"),
    ("a byte that the run on ARM64 touches may be in none of its pieces", OF_RUN, "            × (touches parts.limit (does_here t n) (parts.offset t (r.piece_of t n a)) (parts.size t (r.piece_of t n a)) a ≡ true)\n", "            × (in_all parts.limit (does_here t n) a ≡ true)\n", "each_fits"),
    # A page that goes from one thread to another by way of the kernel's table.
    ("a mapping ignores the table", CALLS, "      && are_free bytes (entry_of (answer s 0)) (pages_in (size_asked s)))", "      && true)", "refused_whole"),
    ("a mapping ignores the table, and the old owner still has the page", CALLS, "      && are_free bytes (entry_of (answer s 0)) (pages_in (size_asked s)))", "      && true)", "gets_nothing"),
    ("a mapping takes its pages and stores no zeros", CALLS, "page_access clears s = some (writes (s.x 0 % 2 ^ 64) (cond (eqb (s.x 0) no_pages) 0 (pages_in (size_asked s) * (page_bytes its))))", "page_access clears s = none", "is_what"),
    ("a mapping stores no zeros, in the order where the page goes over", CALLS, "page_access clears s = some (writes (s.x 0 % 2 ^ 64) (cond (eqb (s.x 0) no_pages) 0 (pages_in (size_asked s) * (page_bytes its))))", "page_access clears s = none", "loads_zero_there"),
    ("a mapping takes those of its pages that are free", CALLS, "cond (is_granted s bytes && has_entry", "cond (true && has_entry", "refused_whole"),
    ("a mapping asks only for its first page", CALLS, "eqb (bytes (entry + count)) 0 && are_free bytes entry count", "eqb (bytes entry) 0", "one_is_taken"),
    ("an unmapping leaves the page with its owner", CALLS, "(size_asked s) a) 0 (bytes a)", "(size_asked s) a) 1 (bytes a)", "is_given_there"),
    ("the old owner has no barrier before its call", MAPPED, "(cond (eqb pc 4) 0xD5033BBF", "(cond (eqb pc 4) 0xD503201F", "walls_a"),
    ("the new owner has no barrier after its call", MAPPED, "(cond (eqb pc 44) 0xD5033BBF", "(cond (eqb pc 44) 0xD503201F", "walls_b"),
    ("the old owner has no barrier after its call", MAPPED, "(cond (eqb pc 16) 0xD5033BBF", "(cond (eqb pc 16) 0xD503201F", "walls_a"),
    ("the new owner has no barrier before its call", MAPPED, "(cond (eqb pc 32) 0xD5033BBF", "(cond (eqb pc 32) 0xD503201F", "walls_b"),
    ("a refused mapping answers 0", CALLS, "(answer s 0) no_pages\n", "(answer s 0) 0\n", "refused_whole"),
    ("a refused mapping stores zeros at what it answers", CALLS, "(cond (eqb (s.x 0) no_pages) 0 (pages_in", "(cond (eqb (s.x 0) 0) 0 (pages_in", "is_what"),
    ("the words of a call may have no second step", FENCED, "× (word_at (pc + 2 ^ 64) ≡ suc (word_at pc))", "× (word_at pc ≡ word_at pc)", "is_fenced_after"),
    ("the second example's call never gives the page back", BOTH, "(cond (eqb pc (2 ^ 64 + 44)) 0x100000015 0)", "(cond (eqb pc (2 ^ 64 + 44)) 0x100000014 0)", "b4"),
    ("the second example's table is stored before what the call leaves in the page", BOTH, "in_order = of_event 0 1 2 5 3 4 6 7 8 9 10 11 12 13 14", "in_order = of_event 0 1 2 5 3 4 6 7 12 8 9 10 11 13 14", "is_a_run"),
    ("the rules forbid the late load without the barrier before an unmapping", REUSED, "never_loads_late : IsAllowed (loads_late true) → ⊥", "never_loads_late : IsAllowed (loads_late false) → ⊥", "never_loads_late"),
    ("the rules allow the late load with that barrier", REUSED, "IsFormed (loads_late false) × IsAllowed (loads_late false)", "IsFormed (loads_late true) × IsAllowed (loads_late true)", "without_the_one_before_unmapping"),
    ("the rules forbid the stale load without the barrier after a mapping", REUSED, "never_misses_what_was_told : IsAllowed (tells_by_the_table true) → ⊥", "never_misses_what_was_told : IsAllowed (tells_by_the_table false) → ⊥", "never_misses_what_was_told"),
    ("the rules allow the stale load with that barrier", REUSED, "IsFormed (tells_by_the_table false) × IsAllowed (tells_by_the_table false)", "IsFormed (tells_by_the_table true) × IsAllowed (tells_by_the_table true)", "without_the_one_after_mapping"),
    ("the rules forbid the early look without the barrier after an unmapping", REUSED, "never_with_these : IsAllowed (looks_early true true) → ⊥", "never_with_these : IsAllowed (looks_early false true) → ⊥", "never_with_these"),
    ("the rules forbid the early look without the barrier before a mapping", REUSED, "never_with_these : IsAllowed (looks_early true true) → ⊥", "never_with_these : IsAllowed (looks_early true false) → ⊥", "never_with_these"),
    ("the rules allow the early look with both barriers", REUSED, "IsFormed (looks_early false true) × IsAllowed (looks_early false true)", "IsFormed (looks_early true true) × IsAllowed (looks_early true true)", "without_the_one_after_unmapping"),
    ("the program's own barriers are enough when both calls keep their order", REUSED, "IsFormed (outside_only true false) × IsAllowed (outside_only true false)", "IsFormed (outside_only true true) × IsAllowed (outside_only true true)", "left_value_without_order_in_mapping"),
    ("without barriers the new owner can't load the old value", REUSED, "never_with_barriers : IsAllowed (hands_over true) → ⊥", "never_with_barriers : IsAllowed (hands_over false) → ⊥", "never_with_barriers"),
    ("with barriers it can", REUSED, "IsFormed (hands_over false) × IsAllowed (hands_over false)", "IsFormed (hands_over true) × IsAllowed (hands_over true)", "old_value_without_barriers"),
    ("the kernel's updates order what is around them", REUSED, "by_system = λ n. ltb 2 n && ltb n 9;", "by_system = λ _. false;", "old_value_without_barriers"),
    ("a started thread begins with a barrier for loads alone", GATED_RUN, "word_at (start k).pc ≡ 0xD5033BBF", "word_at (start k).pc ≡ 0xD50339BF", "is_starting"),
    ("the barrier before the call that starts a thread is one for loads alone", FENCED, "pub has_barrier : word_at at ≡ 0xD5033BBF\n  pub is_word : word_at (at + 4) < 2 ^ 32\n  pub offset : ℕ\n  pub is_call : decode (word_at (at + 4)) ≡ some (richer (Richer.call offset))\n\n-- ## In a run", "pub has_barrier : word_at at ≡ 0xD50339BF\n  pub is_word : word_at (at + 4) < 2 ^ 32\n  pub offset : ℕ\n  pub is_call : decode (word_at (at + 4)) ≡ some (richer (Richer.call offset))\n\n-- ## In a run", "barrier_event"),
    ("the starts that the graph names are read one number off", GATED_RUN, "started k = ltb 0 (g.started_at (suc k))", "started k = ltb 0 (g.started_at k)", "called"),
    ("a graph may name a start that the call gave another number", "OfRun", "× (spawns (r.before t n) ≡ some k) × (u ≡ suc k)", "× (spawns (r.before t n) ≡ some k) × (u ≡ suc (suc k))", "called"),
    ("the bound on the threads' numbers is the highest number itself", GATED_RUN, "(above n) (suc (number_at n))", "(above n) (number_at n)", "is_above"),
    ("the steps that get an empty piece stop one short of the highest start", GATED_RUN, "past = 3", "past = 2", "call_under"),
    ("a start with a number past the bound opens a gate", GRANTING, "eqb (answer s 0 % 2 ^ 32) 0 && ltb (answer s 71) bound) (some", "eqb (answer s 0 % 2 ^ 32) 0) (some", "opened_gate"),
    ("the limit of the code with the gates leaves out the last gate", GRANTING, "top = parts.limit + 4 * bound + 4", "top = parts.limit + 4 * bound", "its_laws"),
    ("a new thread's access has its place before its start", PLACING, "g.thread x ≡ suc k → pos k < at.place x", "g.thread x ≡ suc k → at.place x < pos k", "child"),
    ("a thread's gate is that of the thread before it", STARTED, "pub has_gate : (t : ℕ) → its_gates (suc t) ≡ some (gate_at (suc t))", "pub has_gate : (t : ℕ) → its_gates (suc t) ≡ some (gate_at t)", "has_gate"),
    ("the turns turn the graph's order of atomic accesses round", LIFTED, "→ graph_place t s < graph_place u i\n  unfolding lifted_run", "→ graph_place u i < graph_place t s\n  unfolding lifted_run", "lifted_order"),
    ("what a step does is done at its slot without the gates", SPAWNED, "→ Done gated_code ram (run gated_code ram turns) t (done_at t s)", "→ Done gated_code ram (run gated_code ram turns) t s", "threads_in_turns"),
    ("the new thread reads the next byte's value", HANDED, "gave 1 1 a ≡ a - 63)", "gave 1 1 a ≡ a - 62)", "child_reads"),
    ("the new thread of the example has no barrier before its load", HANDED, "(cond (eqb pc 20) 0xD5033BBF", "(cond (eqb pc 20) 0xD503201F", "barrier_c"),
    ("a granted start opens no gate", GRANTING, "(some (gate_of (answer s 71))) none) none", "none none) none", "grants"),
    ("without the store after the call there is no race", LATE, "(cond (eqb pc 12) 0xB9000274", "(cond (eqb pc 12) 0xD503201F", "stores_word"),
    ("the store after the call goes where the call left nothing", LATE, "(cond (eqb pc 12) 0xB9000274", "(cond (eqb pc 12) 0xB9000001", "stores_word"),
    ("the call of the example passes attributes", HANDED, "(cond (eqb n 199) 1 0)", "(cond (eqb n 199) 1 (cond (eqb n 1) 8 0))", "no_attributes_here"),
    ("the system writes a thread's ID in four bytes", "Calls", "accesses_of tells s = some (writes (s.x 0 % 2 ^ 64) 8)", "accesses_of tells s = some (writes (s.x 0 % 2 ^ 64) 4)", "p4"),
    ("the gate of the first started thread counts as a byte of the program's", "Dropped",
     "pub bytes : (a : ℕ) → a < parts.limit →", "pub bytes : (a : ℕ) → a < parts.limit + 10 →", "gives_same"),
    ("a thread past its gate has had one turn more than it was at it", "Dropped",
     "→ (run gated ram turns).slot t ≡ k + (run plain ram kept).slot t", "→ (run gated ram turns).slot t ≡ suc k + (run plain ram kept).slot t", "further"),
    ("an address from the limit on may be moved below it", CLEARED, "(limit + 4 * (a - limit))", "(4 * (a - limit))", "moved_high"),
    ("the addresses between the moved ones hold what a moved one did", CLEARED, "(cond (ltb 0 ((a - limit) % 4)) 0", "(cond (ltb 1 ((a - limit) % 4)) 0", "cleared_free"),
    ("a new thread finds 0 at the gate that it's past", LIFTED, "asked (suc u)) ≡ 1\n", "asked (suc u)) ≡ 0\n", "lifted_gate"),
    ("a started thread has had no turn at its gate", SPAWNED, "≡ runs (skip word_at start parts its_graph its_run its_is_run ram its_events formed size is_size asked t)", "≡ runs 0", "threads_in_turns"),
    ("the parent of the example has no barrier before its call", HANDED, "(cond (eqb pc 4) 0xD5033BBF", "(cond (eqb pc 4) 0xD503201F", "barrier_p"),
    ("the call of the example asks for another routine", HANDED, "(cond (eqb n 2) 20", "(cond (eqb n 2) 24", "asks_routine"),
    ("the call of the example passes another argument", HANDED, "(cond (eqb n 3) 64", "(cond (eqb n 3) 72", "asks_argument"),
]


def project(root):
    """The crate's files under the names that the compiler gives them, with the logic that they use."""
    config = json.load(open(CACHE + "/antt-project.json"))
    mounts = {k: os.path.realpath(f"{CACHE}/{v}") for k, v in config["mounts"].items()}
    mounts["Arm64"] = MODEL
    more = [*mounts.values()]
    while more:  # what those use in turn
        at = more.pop()
        if not os.path.exists(at + "/antt-project.json"): continue
        for k, v in json.load(open(at + "/antt-project.json")).get("mounts", {}).items():
            if k not in mounts: mounts[k] = os.path.realpath(f"{at}/{v}"); more.append(mounts[k])
    mounts["RattleTableCache"] = CACHE
    json.dump({"name": "Rattle", "mounts": mounts, "native-extensions": ["nat", "char", "string"]}, open(root + "/antt-project.json", "w"))
    at = root + "/src/arm64_order/specs"
    os.makedirs(at + "/Lemmas")
    for path, text in ((root + "/src/Lib.antt", "pub mod arm64_order\n"), (root + "/src/arm64_order.antt", "pub mod specs\n"),
                       (at + ".antt", "pub mod Graph\npub mod Lemmas\n"), (at + "/Lemmas.antt", open(CRATE + "/specs/Lemmas.antt").read())):
        open(path, "w").write(text)
    return {"Graph": at + "/Graph.antt", **{f[:-5]: f"{at}/Lemmas/{f}" for f in os.listdir(CRATE + "/lemmas")}}


def main():
    with tempfile.TemporaryDirectory() as root:
        files = project(root)
        texts = {n: open(f"{CRATE}/specs/Graph.antt" if n == GRAPH else f"{CRATE}/lemmas/{n}.antt").read() for n in files}
        for n, path in files.items(): open(path, "w").write(texts[n])
        def check():
            r = subprocess.run([os.environ["ANTT"], "check", "-j", "1", "--no-cache", "src"], cwd=root, capture_output=True, text=True)
            return r.returncode, r.stdout + r.stderr
        code, said = check()
        if code or not re.search(r"\b0 not, in [\d.]+ s\s*$", said): sys.exit("the crate is refused:\n" + said[-3000:])
        print(said.strip().split("\n")[-1])
        for what, name, old, new, where in WRONG:
            if texts[name].count(old) < 1: sys.exit(f"{name} has no {old!r}")
            open(files[name], "w").write(texts[name].replace(old, new))
            code, said = check()
            open(files[name], "w").write(texts[name])
            errors = [l for l in said.split("\n") if re.match(r"src\S*: (?!note|warning|Depends)\w+: ", l)]
            refused = [n for l in errors for n in re.findall(r"in `([\w']+)`", l)]
            if any(": Scope: " in l or ": Parse: " in l for l in errors): sys.exit(f"this variant doesn't even read: {what}\n{said[:1500]}")
            if not code or where not in refused: sys.exit(f"NOT REFUSED in {where}: {what}\nrefused in {refused}\n{said[:2000]}")
            print(f"refused in {where}: {what}")
        if sys.platform == "darwin":
            subprocess.run(["clang", "-O2", "-march=armv8.1-a", "-o", root + "/litmus", HERE + "/litmus.c"], check=True)
            sys.stdout.flush()
            code = subprocess.run([root + "/litmus"], timeout=900).returncode
            # 3: a control wasn't seen, so a row beside it shows nothing on this chip. No rule was found wrong.
            if code == 3: print("the litmus tests show less on this chip than they should"); sys.exit(3)
            if code: sys.exit("the litmus tests found a surprise")


if __name__ == "__main__": main()
