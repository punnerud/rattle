#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""threads.py: changes to `refinement/threads` that have to be refused, and where; and the alarm in Threads.antt.

Where the proof only hands a premise on, a weaker premise is refused because two types differ, and that shows nothing.
`solved` gives those steps to the solver, which has to find a case where the claim is false. "the steps that the solver is
given" makes the same changes to the proofs alone, and has to be accepted. A refusal in `premises` shows that the theorem uses
that premise. The others are refused at a claim about the program or the process. The whole texts are in OUT/said.

    ANTT=... threads.py OUT [NAME...]     (OUT is a new folder, for a copy; only the changes with one of the names in theirs)"""
import os, re, shutil, subprocess, sys
here = os.path.dirname(os.path.realpath(__file__)); rattle = here.split("/compiler/backend/")[0]; out = os.path.abspath(sys.argv[1])
part = "compiler/backend/refinement/threads"
C, P, R = "../instances/src/Calls.antt", "src/Proofs/Protocol.antt", "src/Stubs.antt"
S, B, T = "src/Start.antt", "src/Proofs/Solo/Beginning.antt", "src/Proofs/Theorem.antt"
Y, E, V = "src/Proofs/Solo/Systems.antt", "src/Proofs/Steps/Settle.antt", "src/Proofs/Solo/Booting.antt"
MO, RA, M = "src/Proofs/Steps/Moves.antt", "src/Races.antt", "src/Machine.antt"
L, X, Z = "src/Proofs/SharingLaws.antt", "src/Mixing.antt", "src/Proofs/Sizes.antt"
with_none = "(first.mapped address ≡ in_range (get_or given no_pages) address)\n            × "
by_solver = (S, "has_stack = it.has_no_stack;", "has_stack = grind_qf only (it.has_no_stack);")
on_stack = (B, "has_stack = it.has_stack;", "has_stack = grind_qf only (it.has_stack);")
wrong = {
    "a stack that nothing says is there": (S, "      pub has_stack : first.has_stack ≡ is_some given\n", "      pub has_stack : is_some given ≡ is_some given\n", "starts_booting"),
    "more pages than the stack": (S, with_none, with_none.replace("(first.mapped address ≡ in_range (get_or given no_pages) address)",
        "(in_range (get_or given no_pages) address ≡ true → first.mapped address ≡ true)"), "starts_booting"),
    "a stack in the program's own memory": (S, "          → host.is_loaded address ≡ false\n      pub none", "          → in_range (get_or given no_pages) address ≡ true\n      pub none", "starts_booting"),
    "a stack that the process may claim again": ([(B, "    given = given;", "    given = none;"), on_stack], "starts_booting"),
    "no routine for a request that may come": ([(R, "o ⊎ ¬ MayReach (source_in build) o", "o ⊎ ¬ ⊥"),
        (Y, "⊎ ¬ MayReach (source_in build) o)", "⊎ ¬ ⊥)")], "routine_plan"),
    "a program that does reach `spawn`": ([(R, "o ⊎ ¬ MayReach (source_in build) o", "o ⊎ ¬ ⊥"),
        (Y, "⊎ ¬ MayReach (source_in build) o)", "⊎ ¬ ⊥)"),
        (P, "        → ¬ MayReach (source_in build) o\n        → MirMove\n", "        → ¬ ⊥\n        → MirMove\n")], "steps_alone"),
    "a text check that overlooks `spawn`": (C, "(intrinsic spawn _) = allows.asks", "(intrinsic spawn _) = true", "of_intrinsic of_rvalue"),
    "a text check that overlooks `map_pages`": (C, "(intrinsic map_pages _) = allows.asks", "(intrinsic map_pages _) = true", "of_intrinsic of_rvalue"),
    "a failed setup after which nothing is said": (S, "            → is_set after ≡ false\n            → Prepares Then given (record cpu { registers = after }))",
        "            → is_set after ≡ true\n            → Prepares Then given (record cpu { registers = after }))", "on_entering bound_of"),
    "a stack for a process that has none": ([(S, "IsStart first → IsStartWith none first\n", "IsStart first → IsStartWith (some no_pages) first\n"),
        (T, "source layouts none first linked", "source layouts (some no_pages) first linked"),
        (T, "use IsNew, IsPrepared, starts_with_none", "use IsNew, IsPrepared, no_pages, starts_with_none"), (T, "std.Option use none", "std.Option use some"),
        by_solver, (S, "has_pages = λ _ never. absurd (false≢true never);", "has_pages = λ _ is. (grind_qf only is, grind_qf only is);")], "starts_with_none"),
    # `threads_never_race`: the other threads' pictures stay, and no two threads race along a run.
    "a step that keeps its own thread's picture too": (MO, "    pub others : (other : ThreadId) (thread : Thread)\n        → ¬ (other ≡ id)", "    pub others : (other : ThreadId) (thread : Thread)\n        → other ≡ other", "followed_owing follows_spawn follows_wake"),
    "pictures that stay, of threads that haven't started": (MO, "        → get_elem? ghost.threads other ≡ some thread\n        → later.locals", "        → some thread ≡ some thread\n        → later.locals", "follows_spawn"),
    "a thread that doesn't race with itself": (RA, "    pub writes_alone : (one two : ThreadId)\n        → ¬ (one ≡ two)", "    pub writes_alone : (one two : ThreadId)\n        → one ≡ one", "booting_has_no_race core_has_no_race next_accesses_are_apart"),
    "an atomic write that nobody meets": (RA, "        → IsPlain (reach one start log first).rights\n        → (address : ℕ) → lets_write", "        → start ≡ start\n        → (address : ℕ) → lets_write", "core_has_no_race next_accesses_are_apart"),
    "a plain read that no update meets": (RA, "        → is_update (reach two other_start other_log second).rights ≡ true", "        → IsPlain (reach two other_start other_log second).rights", "core_has_no_race"),
    # Two atomics on a common byte are on the same bytes.
    "atomics that match though the source may mix sizes": (RA, "atomics_match : ¬ MayMix source\n", "atomics_match : source ≡ source\n", "core_has_no_race"),
    "atomics that match though neither writes": (RA, "lets_write (atomic part) address ≡ true\n", "lets_read (atomic part) address || lets_write (atomic part) address ≡ true\n", "core_has_no_race"),
    "no word of two SeqCst updates": (X, "    (updates_in_order order o && updates_in_order other_order other_o ≡ true)\n    ⊎", "    (updates_in_order order o && (updates_in_order other_order other_o && false) ≡ true)\n    ⊎", "not_apart"),
    "no word of two compare-exchanges": (X, "× (may_write o || may_write other_o ≡ true))", "× (may_write o && may_write other_o ≡ false))", "not_apart"),
    "a compare-exchange that always writes": (X, "always_writes (compare_exchange _ _) = false", "always_writes (compare_exchange _ _) = true", "surely"),
    "the runtime's words, and an atomic that needn't be defined": (L, "        → IsDefined build whole id request\n        → (address : ℕ)\n        → lets_read (atomic access) address || lets_write (atomic access) address ≡ true\n        → in_cache", "        → request ≡ request\n        → (address : ℕ)\n        → lets_read (atomic access) address || lets_write (atomic access) address ≡ true\n        → in_cache", "same_place sharing_laws"),
    "one thread's own two atomics are on one block": (L, "        → ¬ (one ≡ two)\n        → whole.locals one", "        → one ≡ one\n        → whole.locals one", "same_place sharing_laws"),
    "an access that is known of though it is the latest": (L, "IsUnknown whole.world.history id (length whole.world.history.accesses)", "IsUnknown whole.world.history id 0", "same_place sharing_laws"),
    "sizes that differ, of equal ranges": (Z, "    → ¬ (range pointer.address size ≡ range other_pointer.address other_size)\n    → (world after", "    → (range pointer.address size ≡ range pointer.address size)\n    → (world after", "one_races differ others"),
    "a SeqCst update that has seen the first": (Z, "⊎ (other_order ≡ acquire_release) ⊎ (reads other_o ≡ false)", "⊎ (other_order ≡ other_order) ⊎ (reads other_o ≡ false)", "one_races"),
    "bytes that stay though the thread itself moves": (RA, "(id : ThreadId)\n      → ¬ (id ≡ mover)", "(id : ThreadId)\n      → id ≡ id", "booting_keeps_reads step_keeps_reads"),
    "bytes that stay though the thread may not read them": (RA, "lets_read (races.reach id start log is_at).rights address ≡ true\n      → seen_by", "address ≡ address\n      → seen_by", "step_keeps_reads"),
    "bytes that stay though the thread reads them by an atomic": (RA, "      → IsPlain (races.reach id start log is_at).rights\n", "      → start ≡ start\n", "step_keeps_reads"),
}
solved = {
    "a stack that nothing says is there": [by_solver, on_stack],
    "more pages than the stack": [(B, "has_pages = it.has_pages;", "has_pages = λ address is. grind_qf only (it.has_pages address is);")],
    "a stack in the program's own memory": [(B, "pages_are_apart = it.pages_are_apart;", "pages_are_apart = λ address is. grind_qf only (it.pages_are_apart address is);")],
    "no routine for a request that may come": [(Y, "isnt_reached _ next callers is_at never", "isnt_reached _ next callers is_at (λ reached. grind_qf only (never, reached))")],
    "a program that does reach `spawn`": [(E, "absurd (never (\n          gets_to", "absurd (let reached = (\n          gets_to"),
        (E, "(inside.is_in.thread ∙ ap some is_at) refl))\n", "(inside.is_in.thread ∙ ap some is_at) refl) in grind_qf only (never, reached))\n")],
    "a failed setup after which nothing is said": [(V, "(if_not way.0 way.1 way.2)", "(if_not way.0 way.1 (grind_qf only (way.2)))"),
        (V, "(if_not after went isnt,", "(if_not after went (grind_qf only isnt),")],
}
os.makedirs(f"{out}/compiler/backend")
for d in ["antt", "logic", "compiler/lemmas"]: os.symlink(f"{rattle}/{d}", f"{out}/{d}")
shutil.copytree(f"{rattle}/compiler/backend/refinement", f"{out}/compiler/backend/refinement")

def check(texts):
    """What is refused with these texts in place of the library's, and what is said."""
    kept = {}
    for f, text in texts.items():
        p = f"{out}/{part}/{f}"; kept[p] = open(p).read() if os.path.exists(p) else None; open(p, "w").write(text)
    r = subprocess.run([os.environ["ANTT"], "check", "-j", "1", "."], cwd=f"{out}/{part}", capture_output=True, text=True)
    said = r.stdout + r.stderr; found = set()
    for p, text in kept.items(): os.remove(p) if text is None else open(p, "w").write(text)
    # `in` is the declaration; those that only rest on a refused one don't count.
    for m in re.finditer(r"(?m)^\./(?:\.\./instances/)?src/[^:\n]*:\d+:\d+: (?!note|warning|DependsOn)\w+: (?:in `([\w-]+)`)?(.*)", said): found.add(m[1] or (re.search(r"\(in `([\w-]+)`\)", m[2]) or [0, m[2][:80]])[1])
    return r.returncode, said, found

def changed(changes):
    texts = {}
    for f, old, new in changes:
        text = texts.get(f) or read(f); assert text.count(old) == 1, (f, old, text.count(old))
        texts[f] = text.replace(old, new)
    return texts

def read(f): return open(f"{rattle}/{part}/{f}").read()

bad = 0; os.makedirs(f"{out}/said")
def keep(name, said): open(f"{out}/said/{name.replace('`', '')}.txt", "w").write(said)
def tell(good, text):
    global bad; bad += not good; print("ok " if good else "BAD", text, flush=True)
code, said, _ = check({}); tell(code == 0, "as it is: " + (said.strip().split("\n")[-1] if code == 0 else "REFUSED\n" + said[-3000:]))
code, said, _ = check({S: read(S).replace("-- How a process starts.", "-- How a process starts!")}); tell(code == 0, f"a comment: {'accepted' if code == 0 else 'REFUSED'}")
given = list(dict.fromkeys(c for them in solved.values() for c in them))
code, said, _ = check(changed(given)); keep("the steps that the solver is given", said)
tell(code == 0, f"the steps that the solver is given: {'accepted' if code == 0 else 'REFUSED'}")
premises = set(solved)
for name, (changes, *rest) in wrong.items():
    if sys.argv[2:] and not any(n in name for n in sys.argv[2:]): continue
    steps = rest[-1]; changes = [(changes, *rest[:-1])] if isinstance(changes, str) else changes
    code, said, found = check(changed(changes + solved.get(name, []))); keep(name, said)
    # Where the claim is false, the solver says for what.
    shown = name not in solved or re.search(r"goal fails|counterexample", said)
    tell(code == 1 and found and found <= set(steps.split()) and shown, f"{name}: " + (f"refused in {', '.join(sorted(found))}" if code else "ACCEPTED")
        + (", the premise is used" if name in premises else "") + ("" if shown else ", but no case is shown"))
print(f"{len(wrong)} wrong ones: {len(wrong) - len(premises)} are refused at a claim, and {len(premises)} show that a premise is used")
lib = read("src/Lib.antt") + "pub mod Alarm\n"
code, said, found = check({"src/Alarm.antt": open(f"{here}/Threads.antt").read(), "src/Lib.antt": lib})
tell(code == 1 and found == {"has_stack_and_none"} and "`grind`" in said, f"the alarm: refused in {', '.join(sorted(found))}, and `finds_one` rings")
if bad: print(said[-3000:])
print(f"{'FAILED' if bad else 'passed'}: {bad} surprises"); sys.exit(bad > 0)
