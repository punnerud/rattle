#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""threads.py: changes to `refinement/threads` that have to be refused, and where; and the alarm in Threads.antt.

    ANTT=... threads.py OUT     (OUT is a new folder, for a copy and, in OUT/said, the whole text of each refusal)"""
import os, re, shutil, subprocess, sys
here = os.path.dirname(os.path.realpath(__file__)); rattle = here.split("/compiler/backend/")[0]; out = os.path.abspath(sys.argv[1])
part = "compiler/backend/refinement/threads"
C, P, R = "../instances/src/Calls.antt", "src/Proofs/Protocol.antt", "src/Stubs.antt"
S, B, M, T = "src/Start.antt", "src/Proofs/Solo/Beginning.antt", "src/Machine.antt", "src/Proofs/Theorem.antt"
with_none = "(first.mapped address ≡ in_range (get_or given no_pages) address)\n            × "
wrong = {
    "a stack that nothing says is there": (S, "      pub has_stack : first.has_stack ≡ is_some given\n", "      pub has_stack : is_some given ≡ is_some given\n", "starts_with_none starts_booting"),
    "more pages than the stack": (S, with_none, with_none.replace("(first.mapped address ≡ in_range (get_or given no_pages) address)",
        "(in_range (get_or given no_pages) address ≡ true → first.mapped address ≡ true)"), "starts_with_none starts_booting"),
    "a stack in the program's own memory": (S, "          → host.is_loaded address ≡ false\n      pub none", "          → in_range (get_or given no_pages) address ≡ true\n      pub none", "starts_with_none starts_booting"),
    "a stack that the process may claim again": (B, "    given = given;", "    given = none;", "starts_booting"),
    "no routine for a request that may come": (R, "o ⊎ ¬ MayReach (source_in build) o", "o ⊎ ¬ ⊥", "code_plan"),
    "a program that does reach `spawn`": ([(R, "o ⊎ ¬ MayReach (source_in build) o", "o ⊎ ¬ ⊥"),
        ("src/Proofs/Solo/Systems.antt", "⊎ ¬ MayReach (source_in build) o)", "⊎ ¬ ⊥)"),
        (P, "        → ¬ MayReach (source_in build) o\n        → MirMove\n", "        → ¬ ⊥\n        → MirMove\n")], "steps_alone"),
    "a text check that overlooks `spawn`": (C, "(intrinsic spawn _) = allows.asks", "(intrinsic spawn _) = true", "of_intrinsic of_rvalue"),
    "a text check that overlooks `map_pages`": (C, "(intrinsic map_pages _) = allows.asks", "(intrinsic map_pages _) = true", "of_intrinsic of_rvalue"),
    "a failed setup after which nothing is said": (S, "            → is_set after ≡ false\n            → Prepares Then given (record cpu { registers = after }))",
        "            → is_set after ≡ false\n            → after ≡ after)", "on_entering bound_of"),
    "a stack for a process that has none": (T, "source layouts none first linked", "source layouts (some (range 0 0)) first linked", "threads_are_correct"),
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
    for m in re.finditer(r"(?m)^\./(?:\.\./instances/)?src/[^:\n]*:\d+:\d+: (?!note|warning|DependsOn)\w+: (?:in `([\w-]+)`)?(.*)", said): found.add(m[1] or m[2][:80])
    return r.returncode, said, found

def read(f): return open(f"{rattle}/{part}/{f}").read()

bad = 0
def tell(good, text):
    global bad; bad += not good; print("ok " if good else "BAD", text, flush=True)
code, said, _ = check({}); tell(code == 0, "as it is: " + (said.strip().split("\n")[-1] if code == 0 else "REFUSED\n" + said[-3000:]))
code, said, _ = check({S: read(S).replace("-- How a process starts.", "-- How a process starts!")}); tell(code == 0, f"a comment: {'accepted' if code == 0 else 'REFUSED'}")
for name, (changes, *rest) in wrong.items():
    steps = rest[-1]; texts = {}
    for f, old, new in [(changes, *rest[:-1])] if isinstance(changes, str) else changes:
        assert read(f).count(old) == 1, (name, read(f).count(old))
        texts[f] = read(f).replace(old, new)
        if "range 0 0" in new: texts[f] = texts[f].replace("use none\n", "use none, some\n").replace("use in_range\n", "use in_range, range\n")
    code, said, found = check(texts)
    os.makedirs(f"{out}/said", exist_ok=True); open(f"{out}/said/{name}.txt", "w").write(said)
    tell(code == 1 and found and found <= set(steps.split()), f"{name}: " + (f"refused in {', '.join(sorted(found))}" if code else "ACCEPTED"))
lib = read("src/Lib.antt") + "pub mod Alarm\n"
code, said, found = check({"src/Alarm.antt": open(f"{here}/Threads.antt").read(), "src/Lib.antt": lib})
tell(code == 1 and found == {"has_stack_and_none"} and "`grind`" in said, f"the alarm: refused in {', '.join(sorted(found))}, and `finds_one` rings")
if bad: print(said[-3000:])
print(f"{'FAILED' if bad else 'passed'}: {bad} surprises"); sys.exit(bad > 0)
