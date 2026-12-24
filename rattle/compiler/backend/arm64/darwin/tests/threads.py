#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""threads.py: changes to `refinement/threads` that have to be refused, and where; and the alarm in Threads.antt.

    ANTT=... threads.py OUT     (OUT is a new folder, for a copy)"""
import os, re, shutil, subprocess, sys
here = os.path.dirname(os.path.realpath(__file__)); rattle = here.split("/compiler/backend/")[0]; out = os.path.abspath(sys.argv[1])
part = "compiler/backend/refinement/threads"
S, B, M, T = "src/Start.antt", "src/Proofs/Solo/Beginning.antt", "src/Machine.antt", "src/Proofs/Theorem.antt"
P, R = "src/Proofs/Steps/Moves.antt", "src/Races.antt"
with_none = "(first.mapped address ≡ in_range (get_or given no_pages) address)\n            × "
wrong = {
    "a stack that nothing says is there": (S, "      pub has_stack : first.has_stack ≡ is_some given\n", "      pub has_stack : is_some given ≡ is_some given\n", "starts_with_none starts_booting"),
    "more pages than the stack": (S, with_none, with_none.replace("(first.mapped address ≡ in_range (get_or given no_pages) address)",
        "(in_range (get_or given no_pages) address ≡ true → first.mapped address ≡ true)"), "starts_with_none starts_booting"),
    "a stack in the program's own memory": (S, "          → host.is_loaded address ≡ false\n      pub none", "          → in_range (get_or given no_pages) address ≡ true\n      pub none", "starts_with_none starts_booting"),
    "a stack that the process may claim again": (B, "    given = given;", "    given = none;", "starts_booting"),
    "a stack for a process that has none": (T, "source layouts none first linked", "source layouts (some (range 0 0)) first linked", "threads_are_correct"),
    # `threads_never_race`: the other threads' pictures stay, and no two threads race along a run.
    "a step that keeps its own thread's picture too": (P, "    pub others : (other : ThreadId) (thread : Thread)\n        → ¬ (other ≡ id)", "    pub others : (other : ThreadId) (thread : Thread)\n        → other ≡ other", "followed_owing follows_spawn follows_wake"),
    "pictures that stay, of threads that haven't started": (P, "        → get_elem? ghost.threads other ≡ some thread\n        → later.locals", "        → some thread ≡ some thread\n        → later.locals", "follows_spawn"),
    "a thread that doesn't race with itself": (R, "    pub writes_alone : (one two : ThreadId)\n        → ¬ (one ≡ two)", "    pub writes_alone : (one two : ThreadId)\n        → one ≡ one", "booting_has_no_race core_has_no_race next_accesses_are_apart"),
    "an atomic write that nobody meets": (R, "        → IsPlain (reach one start log first).rights\n        → (address : ℕ) → lets_write", "        → start ≡ start\n        → (address : ℕ) → lets_write", "core_has_no_race next_accesses_are_apart"),
    "a plain read that no atomic write meets": (R, "        → ¬ IsPlain (reach two", "        → IsPlain (reach two", "core_has_no_race"),
    "bytes that stay though the thread itself moves": (R, "(id : ThreadId)\n      → ¬ (id ≡ mover)", "(id : ThreadId)\n      → id ≡ id", "booting_keeps_reads step_keeps_reads"),
    "bytes that stay though the thread may not read them": (R, "lets_read (races.reach id start log is_at).rights address ≡ true\n      → seen_by", "address ≡ address\n      → seen_by", "step_keeps_reads"),
    "bytes that stay though the thread reads them by an atomic": (R, "      → IsPlain (races.reach id start log is_at).rights\n", "      → start ≡ start\n", "step_keeps_reads"),
}
os.makedirs(f"{out}/compiler/backend/refinement")
for d in ["antt", "logic", "compiler/lemmas"]: os.symlink(f"{rattle}/{d}", f"{out}/{d}")
for d in os.listdir(f"{rattle}/compiler/backend/refinement"):
    if d != "threads" and os.path.isdir(f"{rattle}/compiler/backend/refinement/{d}"): os.symlink(f"{rattle}/compiler/backend/refinement/{d}", f"{out}/compiler/backend/refinement/{d}")
shutil.copytree(f"{rattle}/{part}", f"{out}/{part}")

def check(texts):
    """What is refused with these texts in place of the library's, and what is said."""
    kept = {}
    for f, text in texts.items():
        p = f"{out}/{part}/{f}"; kept[p] = open(p).read() if os.path.exists(p) else None; open(p, "w").write(text)
    r = subprocess.run([os.environ["ANTT"], "check", "-j", "1", "."], cwd=f"{out}/{part}", capture_output=True, text=True)
    said = r.stdout + r.stderr; found = set()
    for p, text in kept.items(): os.remove(p) if text is None else open(p, "w").write(text)
    # `in` is the declaration; those that only rest on a refused one don't count.
    for m in re.finditer(r"(?m)^\./src/[^:\n]*:\d+:\d+: (?!note|warning|DependsOn)\w+: (?:in `([\w-]+)`)?(.*)", said): found.add(m[1] or (re.search(r"\(in `([\w-]+)`\)", m[2]) or [0, m[2][:80]])[1])
    return r.returncode, said, found

def read(f): return open(f"{rattle}/{part}/{f}").read()

bad = 0
def tell(good, text):
    global bad; bad += not good; print("ok " if good else "BAD", text, flush=True)
code, said, _ = check({}); tell(code == 0, "as it is: " + (said.strip().split("\n")[-1] if code == 0 else "REFUSED\n" + said[-3000:]))
code, said, _ = check({S: read(S).replace("-- How a process starts.", "-- How a process starts!")}); tell(code == 0, f"a comment: {'accepted' if code == 0 else 'REFUSED'}")
for name, (f, old, new, steps) in wrong.items():
    assert read(f).count(old) == 1, (name, read(f).count(old))
    text = read(f).replace(old, new)
    if "range 0 0" in new: text = text.replace("use none\n", "use none, some\n").replace("use in_range\n", "use in_range, range\n")
    code, said, found = check({f: text})
    tell(code == 1 and found and found <= set(steps.split()), f"{name}: " + (f"refused in {', '.join(sorted(found))}" if code else "ACCEPTED"))
lib = read("src/Lib.antt") + "pub mod Alarm\n"
code, said, found = check({"src/Alarm.antt": open(f"{here}/Threads.antt").read(), "src/Lib.antt": lib})
tell(code == 1 and found == {"has_stack_and_none"} and "`grind`" in said, f"the alarm: refused in {', '.join(sorted(found))}, and `finds_one` rings")
if bad: print(said[-3000:])
print(f"{'FAILED' if bad else 'passed'}: {bad} surprises"); sys.exit(bad > 0)
