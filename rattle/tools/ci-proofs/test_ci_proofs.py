#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""test_ci_proofs.py: the jobs together run what check.sh runs, and the verdict lets nothing missing through.

It takes a stand-in for the compiler, so it needs no prover and checks no proof. The stand-in accepts every step, but for the
wrong variants, which it refuses where prove.py asks for that. Then the commands of `prove.py OUT --slow` are compared
with those of the jobs, word for word."""
import collections, concurrent.futures, contextlib, functools, io, json, os, re, subprocess, sys, tempfile, time, types, unittest, unittest.mock
sys.dont_write_bytecode = True
# The workflow sets these for all of its steps, and ci_proofs.py reads the first two when it is loaded. A test chooses its mode itself.
for name in ("PUT_TOGETHER", "FROM_NOTHING", "REUSE", "GITHUB_STEP_SUMMARY"): os.environ.pop(name, None)
import ci_proofs, tools

os.environ |= {"COMMIT": "c" * 40, "RUN": "1"}
for name in ("RATTLE_STORE", "RATTLE_REAL", "COPY_LAYERS"): os.environ.pop(name, None)  # ci_proofs.py stops at these, and whoever runs this may use a store
MAC_ONLY = "hardware"


def text_of(path):
    with open(path) as f: return f.read()


def put(path, text=""):
    with open(path, "w") as f: f.write(text)


def stand_in(prove, seen, out):
    """prove.py's `run`, without a compiler."""
    now = {}  # what `differs` has found for the step at hand: `run` empties it, as only the script changes the tree
    source = functools.cache(text_of)  # for the repository's own files, which nothing here changes
    def differs(tree, file):
        """The changed copy that is in the tree in place of a link, or nothing."""
        if (tree, file) not in now: now[tree, file] = copy_of(tree, file)
        return now[tree, file]
    def copy_of(tree, file):
        at = os.path.normpath(f"{tree}/{file[5:] if file.startswith('over/') else prove.A + file}")
        return text_of(at) if os.path.exists(at) and os.path.realpath(at).startswith(os.path.realpath(tree) + "/") else ""
    def edited(file, pairs):
        text = text_of(f"{prove.HERE}/{file}")
        for old, new in pairs: text = text.replace(old, new)
        return text
    def has_steps(tree, edits):
        """Whether the tree has these edits, made one after another."""
        texts = {}
        if not all(differs(tree, file) for file, *_ in edits): return False
        for file, old, new in edits: texts[file] = (texts.get(file) or source(f"{prove.HERE}/{file}")).replace(old, new)
        return all(differs(tree, file) == text for file, text in texts.items())
    def has_edits(tree, edits, count=-1):
        """Whether the tree has these edits, each with its file, and in all of those files no more."""
        texts = {}
        if not all(differs(tree, "over/" + file) for file, *_ in edits): return False
        for file, old, new in edits:
            own = f"{prove.HERE}/over/{file}"
            text = texts.get(file) or source(own if os.path.exists(own) else f"{prove.REPO}/rattle/{file}")
            texts[file] = text.replace(old, new, count)
        return all(differs(tree, "over/" + file) == text for file, text in texts.items())
    def in_lemma(tree, claim, edits, crate=None):
        """An error past the statement of the lemma, where refused.py lets it count."""
        its = prove.refused
        def at(path):
            text = text_of(path)
            for n in range(1, text.count("\n") + 2):
                # In a source file it counts a contract only by these words.
                said = f"`{claim}` has goals that its tactic doesn't prove" if path.endswith(".rt") else "the goal fails"
                if its.named_at(text, n) == claim and not its.in_signature(text, n, claim): return f"error: {said}\n --> {os.path.relpath(path, tree)}:{n}:1"
        changed = [os.path.normpath(f"{tree}/{file[5:] if file.startswith('over/') else prove.A + file}") for file in dict.fromkeys(f for f, *_ in edits)]
        # Else in another file of the same crate: its folders are src, specs, lemmas and proofs.
        crates = dict.fromkeys(re.sub(r"/(src|specs|lemmas|proofs)/.*", "", path) for path in changed)
        if crate: crates[f"{tree}/{prove.CRATES[crate][0]}"] = None  # and the one that refuses it, which may only use what is changed
        near = [f"{f}/{n}" for c in crates for f, folders, names in os.walk(c, followlinks=True) if not folders.sort() for n in sorted(names) if n.endswith((".antt", ".rt"))]
        return next(filter(None, map(at, [*changed, *near])), None) or f"error: no lemma {claim} is in the crates that the variant changes"
    def answer(tree, crate, step):
        said = answered(tree, crate, step)
        if not said or said.startswith("error:") or "\nerror:" in said: return said
        # refused.py reads why a step was refused, so the text has to be one that counts.
        place = re.search(r"--> (\S+)", said)
        return f"error: the goal fails, {' '.join(said.split())}\n --> {place[1] if place else 'x/another/Claim.antt'}:1:1\n"
    def answered(tree, crate, step):
        for _, its, claim in prove.EVERY_THEOREM:
            if isinstance(its, tuple) and has_steps(tree, its[1]): return in_lemma(tree, claim, its[1], crate) if claim and f"{crate} {step}" == its[0][-1] else ""
        text = differs(tree, prove.ENCODING)
        if text and (crate, step) == ("arm64_theory", "contracts"):
            # A control changes the same word as a wrong one, and more besides. So the one with most changes is meant.
            its = []
            for name, old, new, module in prove.EVERY_WORD:
                edits = {}
                for file, a, b in [(prove.ENCODING, old, new), *getattr(prove, "ALONG", {}).get(name, [])]: edits.setdefault(file, []).append((a, b))
                if all(differs(tree, file) == edited(file, pairs) for file, pairs in edits.items()): its.append((len(edits), module))
            module = max(its, key=lambda it: it[0])[1] if its else None
            if module: return f"--> x/arm64/theory/lemmas/{module}.antt"
        if differs(tree, prove.EXECUTE) and (crate, step) == ("arm64_theory", "contracts"):
            if hasattr(prove, "MODEL_CLAIMS"): return "\n".join(in_lemma(tree, prove.MODEL_CLAIMS[name], [(f"theory/lemmas/{m}.antt",)]) for name, *_, m in prove.WRONG_MODEL)
            return "\n".join(f"--> x/arm64/theory/lemmas/{m}.antt" for *_, m in prove.WRONG_MODEL)
        if (text := differs(tree, prove.WRITER)) and (crate, step) == ("assembler", "theorem"):
            own = [why for _, old, new, why in getattr(prove, "WRONG_WRITER", ()) if text == edited(prove.WRITER, [(old, new)])]
            return f"assembler-impl-Assembler-{own[0]}-returns" if own else "assembler-not_loadable"
        if differs(tree, prove.FIELDS) and (crate, step) == ("object", "contracts"): return "--> x/object/lemmas/Stubs.antt"
        if differs(tree, prove.REFERENCES) and (crate, step) == ("assembler", "contracts"): return "--> x/assembler/lemmas/Symbols.antt"
        if hasattr(prove, "LINES") and differs(tree, prove.LINES) and (crate, step) == ("tables", "theorem"): return "line-add-returns\nfound 1 error"
        if (crate, step) == ("first_value", "typing") and "pos 1" in text_of(f"{tree}/{prove.CRATES[crate][0]}/proofs/Invariants.antt"):
            return "COUNT doesn't have the type and first value"
        if (crate, step) == ("arm64_theorems", "contracts"):
            for file in ["theorems/lemmas/" + f for f in os.listdir(f"{prove.HERE}/theorems/lemmas")]:
                text = differs(tree, file)
                if not text: continue
                module = next((m for _, edits, m in getattr(prove, "WRONG_RACES", ())
                               if all(a in text_of(f"{prove.HERE}/{file}") for a, _ in edits) and text == edited(file, edits)), None)
                if module: return f"--> x/arm64/theorems/lemmas/{module}.antt"
        for _, file, edits, module in getattr(prove, "WRONG_MACOS", ()):
            if module and (crate, step) == ("arm64_darwin", "contracts") and differs(tree, file) == edited(file, edits): return f"--> x/arm64/darwin/lemmas/{module}.antt"
        if (crate, step) == ("arm64_darwin", "contracts"):
            for _, file, edits, module in prove.EVERY_ROUTINE:
                at = os.path.normpath(f"darwin/lemmas/{file}.antt")
                if differs(tree, at) == edited(at, edits) and module: return f"--> x/arm64/darwin/lemmas/{module}.antt"
        if hasattr(prove, "WRONG_LIMITS"):
            if differs(tree, prove.FORMS[2]) and (crate, step) == ("arm64_processor", "contracts"): return f"--> x/arm64/{prove.FORMS[2]}"
            if (text := differs(tree, prove.ENCODER)) and (crate, step) == ("assembler", "theorem"):
                why, = [why for _, old, new, why in prove.WRONG_ENCODER if text == edited(prove.ENCODER, [(old, new)])]
                if why: return f"assembler-{why}-returns"
        if hasattr(prove, "WRONG_PROGRAMS") and crate == "codegen":
            for _, file, edits, module in prove.WRONG_PROGRAMS:
                if step == "contracts" and module and differs(tree, file) == edited(file, edits): return f"--> x/codegen/lemmas/{module}.antt"
            if step == "theorem":  # each row of the code alone
                for _, file, old, new, _, claim in prove.WRONG_CODE:
                    if differs(tree, file) == edited(file, [(old, new)]): return f"\nerror: the goal fails, {claim}\n --> x/another/Claim.antt:1:1"
        for _, its, file, old, new, why in getattr(prove, "WRONG_ROUTINES", ()):
            if why and (crate, step) == (its, "theorem") and differs(tree, file) == edited(file, [(old, new)]): return f"error: the goal fails, {why}\n --> x/another/Claim.antt:1:1"
        # One variant may hold all of another's changes, and more besides. So the one with most changes is meant, and it may be one that has to be accepted.
        fits = [(len(old) if isinstance(old, list) else 1, where) for _, file, old, new, where, *_ in prove.O3_WRONG
                if (has_edits(tree, old) if isinstance(old, list) else has_edits(tree, [(file, old, new)], 1))]
        if fits and not max(fits, key=lambda it: it[0])[1]: return ""
        for _, file, old, new, where, *lemma in prove.O3_WRONG:
            if where == f"{crate} {step}" and (has_edits(tree, [(file, old, new)], 1) if isinstance(old, str) else has_edits(tree, old)):
                if lemma and lemma[0]: return in_lemma(tree, lemma[0], [(f"over/{f}", *_) for f, *_ in ([(file, old, new)] if isinstance(old, str) else old)])
                return "error: the goal fails\n --> x/another/Claim.antt:1:1"
        for edits, want in prove.QUICK_WRONG:
            if want and want[:2] == (crate, step) and has_edits(tree, edits): return f"error: the goal fails\n --> x/another/{want[2]}.antt:1:1"
    prove.EVERY_WORD, prove.EVERY_THEOREM = list(prove.WRONG_WORDS), list(prove.WRONG_THEOREMS)
    prove.EVERY_ROUTINE = list(getattr(prove, "WRONG_SYSTEM", ()))
    def check_library(folder):
        for file, _, old, new, module, *_ in getattr(prove, "WRONG_THREADS", ()):
            if module and text_of(f"{folder}/src/{file}.antt") == text_of(f"{prove.REPO}/{prove.REFINEMENT}/threads/src/{file}.antt").replace(old, new):
                return 1, (f"error: the goal fails\n --> {folder}/src/{module}.antt:1:1\n"
                           + "".join(f"threads/src/{m}.antt: 3 declaration(s) admitted, 1 rejected\n" for m in (module, "Proofs/Theorem")))
        return 0, ""
    prove.check_library = check_library
    def run(words, cwd):
        step, crate = words[1], words[words.index("--crate-name") + 1]
        seen.append(tuple(w.replace(out, "OUT") for w in words[1:]))
        now.clear()
        said = answer(cwd, crate, step)
        if said: return 1, said
        to = words[words.index("--output") + 1]
        if step == "logic": os.makedirs(to, exist_ok=True)
        else: put(to)
        return 0, ""
    return run


def play(what, out):
    """In a process of its own: check.sh's script (`whole`) or a job, with the stand-in. Prints its commands and lines."""
    prove = ci_proofs.load(out)
    prove.O3_WRONG, prove.QUICK_WRONG = [], []
    part = what.split("-")[0]
    if part in ci_proofs.SCRIPTS:
        its = ci_proofs.load_script(part, out)
        ci_proofs.load_script = lambda *_: its
        if part == "o3": prove.O3_WRONG = its.WRONG
        else: prove.QUICK_WRONG = [(its.edits_of(v), its.refused_by(v)) for v in its.WRONG]
    prove.parts.RECORD = os.environ.get("RECORD", prove.parts.RECORD)
    seen, said = [], io.StringIO()
    run = stand_in(prove, seen, os.path.realpath(out))
    def note(result, note=lambda *_: None, kept=None):
        def noted(words, cwd):
            code, text = run(words, cwd)
            note(words[words.index("--crate-name") + 1], words[1], code)
            return code, text
        return noted
    ci_proofs.measured, prove.run = note, run
    class Told: returncode, stdout = 1, ""
    prove.compare = lambda model, seed, count, *more: (count - 1, Told) if model.startswith(prove.OUT) else (count, type("Agrees", (), {"returncode": 0, "stdout": ""}))
    def order(tree=None, proof=None):  # it starts a script of its own, which has no use for a stand-in
        for name, *_, where in prove.WRONG_ORDER: print(f"refused in {where}: {name}")
        return len(prove.WRONG_ORDER)
    if hasattr(prove, "WRONG_ORDER"): prove.order = order
    def wrong_steps(tree, proof):  # it reads each function's own refusal, which a stand-in for the compiler can't give
        for _, goal, *_ in prove.WRONG_STEPS: print(f"refused in runtime: a wrong step in {goal}")
        return len(prove.WRONG_STEPS)
    if hasattr(prove, "WRONG_STEPS"): prove.wrong_steps = wrong_steps
    with contextlib.redirect_stdout(said):
        if what == "whole":
            sys.argv = ["prove.py", out, "--slow"]
            prove.main()
            if sys.platform != "darwin": prove.hardware(); prove.wrong_model(True)
        elif what.endswith("-whole"):
            (its if part == "o3" else its.performs).WORDS = ["prove.py", out, "--wrong"]
            its.main()
        else:
            if what == MAC_ONLY:
                sys.platform = "darwin"; os.uname = lambda: type("Mac", (), {"machine": "arm64"})
                own = ci_proofs.own_checks  # it needs cargo and a real Mac
                own.run_memory = lambda result: [result.step(name) for name in (own.NUMBERS, own.MEMORY)]
            ci_proofs.run(what, out)
    lines = [l for l in said.getvalue().splitlines() if re.match(r"accepted: control|refused |the model agrees", l)]
    print(json.dumps([seen, lines]))


def played(what, out, **more):
    r = subprocess.run([sys.executable, "-B", os.path.realpath(__file__), "play", what, out], capture_output=True, text=True, env={**os.environ, **more})
    if r.returncode: raise AssertionError(f"{what}: {r.stdout[-2000:]}{r.stderr[-6000:]}")
    commands, lines = json.loads(r.stdout.splitlines()[-1])
    return [tuple(c) for c in commands], lines


def stand_in_tools(at):
    """Files with the tools' names. AnTT is asked only for the text of the listings."""
    os.makedirs(at + "/generated/compiler")
    for n in ("rattle", "antt", "antt-core"):
        put(f"{at}/{n}", f"#!/bin/sh\n# {n}\n[ \"$1\" != check ] || {{ echo ' 1 declaration(s) admitted, 0 not'; exit; }}\necho '\"COUNT\"'\n"); os.chmod(f"{at}/{n}", 0o755)
    return {"RATTLE": at + "/rattle", "ANTT": at + "/antt", "GENERATED": at + "/generated"}


def results_of(at): return [json.loads(text_of(f"{at}/{n}")) for n in sorted(os.listdir(at)) if n.endswith(".json") and n != "used.json"]


# The original's lemmas_test.sh needs GNU's find. Apple's has no -printf. On Linux, where the job runs, nothing is skipped.
GNU_FIND = "GNU" in subprocess.run(["find", "--version"], capture_output=True, text=True).stdout
needs_gnu_find = unittest.skipUnless(GNU_FIND or sys.platform == "linux", "lemmas_test.sh needs GNU's find: put it first in PATH to run this")


class Steps(unittest.TestCase):
    def test_the_jobs_run_what_check_sh_runs(self):
        with tempfile.TemporaryDirectory() as at:
            at = os.path.realpath(at)
            tools = stand_in_tools(at)
            whole, whole_lines = played("whole", at + "/out", **tools)
            subprocess.run(["rm", "-rf", at + "/out"], check=True)
            ours, lines = [], []
            for job in [*ci_proofs.jobs(["arm64"]), MAC_ONLY]:
                if job == "arm64-model": subprocess.run(["rm", "-rf", at + "/out/tree"], check=True)
                c, l = played(job, at + "/out", **tools)
                ours += c; lines += l
            control = [l for l in lines if l == "accepted: control, only a comment"]
            groups = [j for j in ci_proofs.jobs(["arm64"]) if "arm64 control accepted: only a comment" in ci_proofs.fresh("steps", j).splitlines()]
            several = any("a program, only a comment" in s for j in ci_proofs.jobs(["arm64"]) for s in ci_proofs.fresh("steps", j).splitlines())
            self.assertEqual(len(control), len(groups) + several)  # wrong_programs has one of its own, with the same name
            # The control runs once in each group, so its four commands come more often. Nothing else may differ.
            more = collections.Counter(ours) - collections.Counter(whole)
            self.assertEqual(collections.Counter(whole) - collections.Counter(ours), collections.Counter())
            self.assertEqual({(c[0], c[c.index("--crate-name") + 1]) for c in more}, {("contracts", c) for c in ("assembler", "arm64_decoding", "arm64_processor", "arm64_theory")})
            self.assertEqual(sum(more.values()), 4 * (len(groups) - 1))
            names = lambda all: {re.sub(r"^refused by the proofs: .*|^refused in \w+: (?=.*)", "", l) for l in all}
            wanted = {l for l in names(whole_lines) if l}
            self.assertEqual(wanted - names(lines), set())
            print(f"\ncheck.sh --slow runs {len(whole)} commands, and the jobs the same and {sum(more.values())} of the control again")

            # The verdict on these very results, and then on ones with a fault.
            its = results_of(at + "/out")
            want = ci_proofs.expected(["arm64", "hardware"])
            sums = {k: ci_proofs.sum_of(tools[k.upper()]) for k in ("rattle", "antt")}
            needs = {n: {"result": "success"} for n in ("plan", "build", "arm64-ground", "arm64-theorems", "arm64-wrong", "arm64-model", "hardware")}
            check = lambda results=its, needs=needs, want=want: ci_proofs.faults(want, results, needs, "c" * 40, "1", sums)
            self.assertEqual(check(), [])
            def edited(job, edit):
                copy = json.loads(json.dumps(its))
                edit(next(r for r in copy if r["job"] == job))
                return check(copy)
            step = "arm64 arm64_theory theorem"
            job = next(j for j, s in want.items() if step in s)
            self.assertEqual(edited(job, lambda r: r["steps"].pop(step)), [f"{step} ({job}): missing"])
            self.assertEqual(edited(job, lambda r: r["steps"].update({step: "refused"})), [f"{step} ({job}): refused"])
            # A crate with modules left out has to say so, and one without may not.
            own = next(r for r in its if r["job"] == "arm64-ground")
            record = text_of(ci_proofs.ARM64 + "/left_out.tsv")
            self.assertEqual({f"{c}\t{p}\t{why}" for c, (_, gone) in own["left_out"].items() for p, why in gone.items()}, {l for l in record.splitlines() if l[:1] != "#"})
            count, gone = own["left_out"]["x64_linking"]
            line = next(l for l in record.splitlines() if l.startswith("x64_linking\t"))
            part = "arm64 x64_linking theorem"
            at_job = next(j for j, s in want.items() if part in s)
            self.assertEqual(next(r for r in its if r["job"] == at_job)["steps"][part], f"accepted in part: {count - len(gone)} of {count} modules of x64_linking")
            self.assertIn("and not `accepted in part", edited(at_job, lambda r: r["steps"].update({part: "accepted"}))[0])
            self.assertIn("and not `accepted`", edited(job, lambda r: r["steps"].update({step: "accepted in part: 1 of 2 modules of arm64_theory"}))[0])
            put(at + "/record", record.replace(line, line.replace(".antt", "2.antt", 1)))
            subprocess.run(["rm", "-rf", at + "/out"], check=True)
            with self.assertRaisesRegex(AssertionError, "now left out:  " + re.escape(line)): played("arm64-ground", at + "/out", RECORD=at + "/record", **tools)
            self.assertIn("didn't finish", edited(job, lambda r: r.update(finished=False))[0])
            self.assertIn("a result of commit", edited(job, lambda r: r.update(commit="d" * 40))[0])
            self.assertIn("a result of commit", edited(job, lambda r: r.update(run="2"))[0])
            self.assertIn("which no job of this run made", edited(job, lambda r: r["used"].update(rattle="0" * 64))[0])
            self.assertIn("which no job of this run made", edited(job, lambda r: r["used"].update({"arm64-ground.tar.zst": "0" * 64}))[0])
            self.assertIn("isn't in the list", edited(job, lambda r: r["steps"].update({"arm64 more theorem": "accepted"}))[0])
            self.assertIn(f"{job}: no result at all", check([r for r in its if r["job"] != job]))
            for result in ("failure", "cancelled", "skipped"):
                self.assertEqual(check(needs={**needs, "arm64-theorems": {"result": result}}), [f"job arm64-theorems: {result}"])
            self.assertEqual(check(needs={k: v for k, v in needs.items() if k != "arm64-model"}), ["job arm64-model: the verdict did not wait for it"])
            self.assertEqual(check(needs={**needs, "x86-ground": {"result": "skipped"}}), [])  # a part that wasn't asked for
            self.assertTrue(check([], {}))

    def test_x86_and_a_refusal(self):
        with tempfile.TemporaryDirectory() as at:
            at = os.path.realpath(at)
            tools = stand_in_tools(at)
            commands = [c for job in ci_proofs.jobs(["x86"]) if job not in ci_proofs.own_checks.JOBS for c in played(job, at + "/out", JOBS="3" if job == "x86-ground" else "1", THREADS="4", **tools)[0]]
            threads = lambda step: {c[c.index("--threads") + 1] for c in commands if c[0] == step}
            self.assertEqual((threads("logic"), threads("contracts")), ({"4"}, {"2"}))
            named = lambda step: [c[c.index("--crate-name") + 1] for c in commands if c[0] == step]
            self.assertEqual(sorted(named("theorem")), sorted(ci_proofs.X86))
            self.assertEqual(named("typing"), named("theorem"))
            self.assertEqual(len(named("contracts")), len(set(named("contracts"))))
            self.assertLessEqual(set(ci_proofs.X86), set(named("contracts")))
            self.assertFalse(set(ci_proofs.UNPROVED) & set(named("theorem")))
            self.assertLessEqual(set(ci_proofs.UNPROVED), set(named("contracts")))
            self.assertFalse(any(gone for r in results_of(at + "/out") for _, gone in r.get("left_out", {}).values()))
            # The rest of the compiler. Together with X86 it is every theorem_test outside folders of tests, and three crates that have none.
            more = [c for job in ci_proofs.jobs(["x86-all"])[1:] for c in played(job, at + "/out", **tools)[0]]
            proved = [c[c.index("--crate-name") + 1] for c in more if c[0] == "theorem"]
            # Each job reports the steps that the plan has for it. The real jobs take hours, and the verdict comes after all of them.
            self.assertEqual({r["job"]: sorted(r["steps"]) for r in results_of(at + "/out")}, {j: sorted(s) for j, s in ci_proofs.expected(["x86", "x86-all"]).items() if j not in ci_proofs.own_checks.JOBS})
            tested = [label.split(":")[-1] for label in ci_proofs.theorem_tests()[0]]
            self.assertEqual(sorted(proved + [c for c in ci_proofs.X86 if c in tested]), sorted(tested + ["table_listings", "logic_hashes", "compiler_source"]))
            self.assertEqual(sorted(c[c.index("--crate-name") + 1] for c in more if c[0] == "contracts"), ["fresh_pages", "o3_witness"])
            self.assertFalse([c for c in more if c[0] == "logic"])
            print(f"\nx86-all: theorems of {len(proved)} crates")
            # The crates of part shared get their theorems from jobs of their own, on the same ground.
            of_shared = [c for job in ci_proofs.jobs(["shared"]) for c in played(job, at + "/out-shared", **tools)[0] if job != "x86-ground"]
            self.assertEqual(sorted(c[c.index("--crate-name") + 1] for c in of_shared if c[0] == "theorem"), sorted(ci_proofs.the_shared()))
            print(f"shared: theorems of {len(ci_proofs.the_shared())} crates")
            # The compiler's own tests, each with `--tests` on its own steps alone, where the build has that.
            of_tests = [c for job in ci_proofs.jobs(["x86-tests"])[1:] for c in played(job, at + "/out", **tools)[0]]
            labels = ci_proofs.crates_of_tests()
            self.assertEqual(sorted(c[c.index("--crate-name") + 1] for c in of_tests if c[0] == "theorem"), sorted(l.split(":")[1].removesuffix(".tests") for l in labels))
            self.assertEqual({c[c.index("--crate-name") + 1] for c in of_tests if "--tests" in c}, {l.split(":")[1].removesuffix(".tests") for l in labels if l.endswith(".tests")})
            self.assertEqual({c[0] for c in of_tests if "--tests" in c}, {"interface", "codegen-interface", "contracts", "theorem", "typing"})
            # Six of them ask for a logic with libraries of tests. It gets those of its layer, and is checked in the job that needs it, once.
            said = {l: next(c for c in of_tests if c[0] == "theorem" and c[c.index("--crate-name") + 1] == l) for l in ("rewrite_tests", "linux_tests", "body_tests")}
            for crate, layer, more in ("rewrite_tests", "whole", "RattlePruningTests"), ("linux_tests", "backend", "RattleFunctionTests"), ("body_tests", "front", "RattleMachineTests"):
                self.assertEqual(said[crate].count("--checked-logic"), 1)
                self.assertIn(f"OUT/proved/logic-{layer}-tests", said[crate])
                libraries = [w.split("=")[0] for w in said[crate] if w.startswith("Rattle") and "=" in w]
                self.assertIn(more, libraries); self.assertEqual(len(libraries), len(set(libraries)))
                self.assertEqual("RattleRecursion" in libraries, layer == "whole")
                self.assertTrue(text_of(f"{at}/out/proved/hashes-{layer}-tests").startswith(text_of(f"{at}/out/proved/hashes-{layer}")))
            self.assertEqual(sum(c[0] == "logic" for c in of_tests), 3)
            print(f"x86-tests: theorems of {len(labels)} crates")
            job = "x86-all-3"
            steps = ci_proofs.fresh("steps", job).splitlines()
            put(at + "/refuses", "#!/bin/sh\necho no; exit 1\n"); os.chmod(at + "/refuses", 0o755)
            subprocess.run(["rm", "-rf", at + "/out/tree"], check=True)
            r = subprocess.run([sys.executable, "-B", ci_proofs.__file__, "run", job, at + "/out"], env={**os.environ, **tools, "RATTLE": at + "/refuses"}, capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            its = json.loads(text_of(f"{at}/out/{job}.json"))
            self.assertEqual(its["steps"], {s: "refused" if s.endswith("theorem") else "not tried" for s in steps})  # one that is refused doesn't stop the rest
            self.assertFalse(its["finished"])
            print(f"\nx86: {len(commands)} commands, contracts of {len(named('contracts'))} crates")
            # A real run of a job with a compiler that refuses: it ends with a fault, and its result says so.
            put(at + "/rattle", "#!/bin/sh\necho no; exit 1\n")
            r = subprocess.run([sys.executable, "-B", ci_proofs.__file__, "run", "x86-theorems-1", at + "/out2"], env={**os.environ, **tools}, capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            put(at + "/out/proved/core.contracts")
            subprocess.run(["rm", "-rf", at + "/out/tree"], check=True)
            r = subprocess.run([sys.executable, "-B", ci_proofs.__file__, "run", "x86-theorems-1", at + "/out"], env={**os.environ, **tools}, capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            its = json.loads(text_of(at + "/out/x86-theorems-1.json"))
            self.assertFalse(its["finished"])
            self.assertIn("refused", its["steps"].values())
            self.assertEqual(its["commands"][0][1], 1)

    @unittest.skipUnless(ci_proofs.has_script("o3"), "this commit has no performs/prove.py that can be run in parts")
    def test_o3_runs_what_its_script_runs(self): self.runs_what_its_script_runs("o3", "o3-wrong-1")

    @unittest.skipUnless(ci_proofs.has_script("quick"), "this commit has no quick/prove.py that can be run in parts")
    def test_quick_runs_what_its_script_runs(self):
        with_control, = [j for j in ci_proofs.jobs(["quick"]) if any("control" in s for s in ci_proofs.fresh("steps", j).splitlines())]
        self.assertEqual(ci_proofs.fresh("steps", "quick-theorems-1").splitlines(), ["quick flat theorem", "quick flat typing"])
        self.runs_what_its_script_runs("quick", with_control)

    def runs_what_its_script_runs(self, part, job):
        with tempfile.TemporaryDirectory() as at:
            at = os.path.realpath(at)
            tools = stand_in_tools(at)
            whole, _ = played(part + "-whole", at + "/out", **tools)
            subprocess.run(["rm", "-rf", at + "/out"], check=True)
            ours = [c for j in ci_proofs.jobs([part]) if not j.endswith("-recheck") for c in played(j, at + "/out", JOBS="3" if j == part + "-ground" else "1", **tools)[0]]
            self.assertEqual(collections.Counter(whole), collections.Counter(ours))
            self.reads_its_statements_again(part, at, tools)
            want, its = ci_proofs.expected([part]), results_of(at + "/out")
            sums = {k: ci_proofs.sum_of(p) for k, p in (("rattle", tools["RATTLE"]), ("antt", tools["ANTT"]), ("antt_core", at + "/antt-core"))}
            needs = {n: {"result": "success"} for n in ("plan", "build", part + "-ground", part + "-theorems", part + "-wrong", part + "-recheck")}
            self.assertEqual(ci_proofs.faults(want, its, needs, "c" * 40, "1", sums), [])
            print(f"\n{ci_proofs.SCRIPTS[part][0]} --wrong runs {len(whole)} commands, and the jobs the same")
            # With a compiler that accepts every wrong variant, each is a fault of its own, and only the control stands.
            subprocess.run(["rm", "-rf", at + "/out/tree"], check=True)
            put(at + "/rattle", '#!/bin/sh\nwhile [ "$1" != --output ]; do shift; done\n: > "$2"\n')
            r = subprocess.run([sys.executable, "-B", ci_proofs.__file__, "run", job, at + "/out"], env={**os.environ, **tools}, capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            steps = json.loads(text_of(f"{at}/out/{job}.json"))["steps"]
            self.assertEqual(steps, {s: "accepted" if "control" in s else "shows nothing" for s in want[job]})

    def reads_its_statements_again(self, part, at, tools):
        """With a stand-in for antt-core that shows the listed statements. The job's first result is of a run where one has changed."""
        folder, job = os.path.dirname(ci_proofs.SCRIPTS[part][0]), part + "-recheck"
        ask = "import sys; sys.dont_write_bytecode = True; import recheck; recheck.os.path.isdir = lambda _: True; print(*recheck.inputs([*recheck.THEOREMS, *recheck.SHARED]))"
        env = {**os.environ, **tools, "PYTHONPATH": ci_proofs.ARM64}
        for it in subprocess.run([sys.executable, "-B", "-c", ask, at + "/out", "--of", folder], env=env, check=True, capture_output=True, text=True).stdout.split():
            os.makedirs(it, exist_ok=True)
        rows = "".join(text_of(p) for p in (f"{ci_proofs.ARM64}/{f}/statements.tsv" for f in ("performs", "quick")) if os.path.exists(p))
        put(at + "/rows", rows)
        put(at + "/antt-core", f"""#!{sys.executable}
import sys
rows = dict(l.split("\\t") for l in open({at + "/rows"!r}).read().splitlines() if not l.startswith("#"))
names = [n for w, n in zip(sys.argv, sys.argv[1:]) if w == "--show"]
for n in names: print(f'-- content hash of the statement of "{{n}}": {{rows[n]}}; 0 level parameters\\n-- it rests on 1 other item; axioms: none')
print("checked: 1 item\\npassed")
""")
        os.chmod(at + "/antt-core", 0o755)
        def its():
            r = subprocess.run([sys.executable, "-B", ci_proofs.__file__, "run", job, at + "/out"], env={**env, "ANTT_CORE": at + "/antt-core"}, capture_output=True, text=True)
            return r.returncode, json.loads(text_of(f"{at}/out/{job}.json"))
        first = next(l for l in text_of(f"{ci_proofs.ARM64}/{folder}/statements.tsv").splitlines() if not l.startswith("#"))
        name, hash = first.split("\t")
        put(at + "/rows", rows.replace(first, name + "\t" + "0" * 64))
        code, result = its()
        self.assertNotEqual(code, 0)
        self.assertEqual((result["steps"], result["finished"]), ({}, False))
        self.assertIn(name + " has another statement", result["fault"])
        put(at + "/rows", rows)
        code, result = its()
        self.assertEqual((code, result["steps"]), (0, {part + " recheck statements": "accepted"}))

    def test_a_damaged_download_is_fetched_again(self):
        with tempfile.TemporaryDirectory() as at:
            put(at + "/file", "right"); subprocess.run(["tar", "--create", "--use-compress-program", "zstd", "--file", at + "/good", "--directory", at, "file"], check=True)
            with open(at + "/good", "rb") as f: good = f.read()
            bad, sum, archive = good[:-6] + bytes(b ^ 1 for b in good[-6:]), ci_proofs.sum_of(at + "/good"), at + "/in/tools.tar.zst"
            os.makedirs(at + "/in")
            def write(what):
                with open(archive, "wb") as f: f.write(what)
            def tried(first, *later, sum=sum, env={"GITHUB_RUN_ID": "7", "GITHUB_REPOSITORY": "a/b"}):
                """How often it was fetched, and whether it was refused in the end."""
                write(first); asked = []
                def download(*words):
                    asked.append(words); self.assertFalse(os.path.exists(archive)); it = later[len(asked) - 1]
                    if it is None: raise subprocess.CalledProcessError(1, "gh", stderr="no network")
                    write(it)
                subprocess.run(["rm", "-rf", at + "/out"], check=True)
                with unittest.mock.patch.object(tools, "download", download), unittest.mock.patch.dict(os.environ, env), contextlib.redirect_stderr(io.StringIO()):
                    if not env: os.environ.pop("GITHUB_RUN_ID", None)
                    try: ci_proofs.unpack_or_fetch(archive, at + "/out", sum)
                    except (SystemExit, subprocess.CalledProcessError, OSError): return len(asked), "refused"
                self.assertEqual(set(asked), {("7", "tools", at + "/in", "a/b")} if asked else set())
                self.assertEqual((text_of(at + "/out/file"), json.loads(text_of(at + "/out/used.json"))), ("right", {"tools.tar.zst": ci_proofs.sum_of(at + "/good")}))
                return len(asked), "unpacked"
            self.assertEqual(tried(good), (0, "unpacked"))
            self.assertEqual(tried(bad, good), (1, "unpacked"))
            self.assertEqual(tried(bad, bad, good), (2, "unpacked"))
            self.assertEqual(tried(bad, None, good), (2, "unpacked"))
            self.assertEqual(tried(bad, bad, bad, good), (2, "refused"))
            self.assertEqual(tried(bad, good, sum=None), (1, "unpacked"))  # only zstd's own check
            self.assertEqual(tried(good, good, good, sum="0" * 64), (2, "refused"))
            self.assertEqual(tried(good, good, sum=""), (0, "refused"))  # the job that made it has failed
            self.assertEqual(tried(bad, good, env={}), (0, "refused"))

    def test_handing_on(self):
        with tempfile.TemporaryDirectory() as at:
            os.makedirs(at + "/a/proved/x.theorem.cache")
            put(at + "/a/proved/x.theorem", "t"); put(at + "/a/proved/x.contracts", "c")
            put(at + "/a/arm64-theorems-1.json", '{"finished": true, "made": {}, "kept": {}}')
            with contextlib.redirect_stdout(io.StringIO()): ci_proofs.pack("arm64-theorems-1", at + "/a", at + "/t.tar.zst")
            sum = ci_proofs.sum_of(at + "/t.tar.zst")
            with self.assertRaises(SystemExit): ci_proofs.unpack(at + "/t.tar.zst", at + "/b", "0" * 64)
            with self.assertRaises(SystemExit): ci_proofs.unpack(at + "/t.tar.zst", at + "/b", "")
            ci_proofs.unpack(at + "/t.tar.zst", at + "/b", sum)
            self.assertEqual(sorted(os.listdir(at + "/b/proved")), ["x.theorem", "x.theorem.cache"])
            self.assertEqual(json.loads(text_of(at + "/b/used.json")), {"t.tar.zst": sum})
            # One that failed gives no sum, and packs only what its accepted steps wrote.
            put(at + "/a/arm64-theorems-1.json", '{"finished": false, "made": {}, "kept": {}}')
            with self.assertRaises(SystemExit): ci_proofs.pack("arm64-theorems-1", at + "/a", at + "/t.tar.zst")
            put(at + "/a/arm64-theorems-1.json", '{"finished": false, "made": {}, "kept": {"x theorem": {"files": {"x.theorem": "s"}}}}')
            said = io.StringIO()
            with contextlib.redirect_stdout(said): ci_proofs.pack("arm64-theorems-1", at + "/a", at + "/t.tar.zst")
            self.assertEqual(said.getvalue(), "")  # GitHub takes it as outputs, and refuses any other line
            ci_proofs.unpack(at + "/t.tar.zst", at + "/c")
            self.assertEqual(os.listdir(at + "/c/proved"), ["x.theorem"])

    def test_steps_of_an_earlier_run(self):
        """`run` itself, with a program in the compiler's place that writes its own words, twice."""
        with tempfile.TemporaryDirectory() as at:
            at = os.path.realpath(at)
            own = stand_in_tools(at)
            put(at + "/rattle", """#!/bin/sh
step=$1; while [ "$1" != --output ]; do shift; done
[ "$step" = logic ] && { mkdir -p "$2"; to=$2/checked; } || to=$2
echo "$step" > "$to"; [ "$step" != contracts ] || { mkdir -p "$2.cache"; echo term > "$2.cache/term"; }
echo "$step $2" >> "$(dirname "$0")/ran"
""")
            def go(out, run, **more):
                put(at + "/ran")
                r = subprocess.run([sys.executable, "-B", ci_proofs.__file__, "run", "arm64-ground", out], env={**os.environ, **own, "RUN": run, "JOBS": "3", **more}, capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-2000:])
                return json.loads(text_of(out + "/arm64-ground.json")), len(text_of(at + "/ran").splitlines())
            first, ran = go(at + "/out", "1")
            tables = len(ci_proofs.own_checks.mac_steps())  # AnTT runs them each time, so no later run takes them
            self.assertEqual((len(first["kept"]), len(first["commands"]), first["reused"]), (ran, ran + tables, {}))
            put(at + "/out/result.json", json.dumps(first))
            again, count = go(at + "/again", "2", EARLIER=at + "/out")
            self.assertEqual((count, set(again["reused"].values()), len(again["reused"])), (0, {"1"}, ran))
            self.assertEqual(again["steps"], first["steps"])
            self.assertEqual(again["kept"], first["kept"])  # with the run that each is from
            for name in ("core.contracts.cache/term", "logic-whole/checked"): self.assertTrue(os.path.isfile(f"{at}/again/proved/{name}"))
            # One with another key, and one whose file isn't what it was, are run again, and no others: they write the same bytes, so what reads them has the same key.
            changed = json.loads(json.dumps(first)); changed["kept"]["core interface"]["key"] = "0" * 64
            put(at + "/out/result.json", json.dumps(changed)); put(at + "/out/proved/os.interface", "damaged")
            third, count = go(at + "/third", "3", EARLIER=at + "/out")
            self.assertEqual(set(first["kept"]) - set(third["reused"]), {"core interface", "os interface"})
            self.assertEqual(count, 2)
            # What was half placed when the disk had a fault is gone, and a step that can't be noted is still accepted.
            os.makedirs(at + "/fifth/proved")
            result = ci_proofs.Result("arm64-ground", at + "/fifth")
            result.has["used"] = first["used"]
            put(at + "/out/result.json", json.dumps(first)); put(at + "/out/proved/os.interface", text_of(at + "/again/proved/os.interface"))
            keeps = ci_proofs.Kept(result, at + "/out")
            def fault(source, to): put(to, "half"); raise OSError("no space")
            keeps.store.clone = fault
            to, old = at + "/fifth/proved/os.interface", first["kept"]["os interface"]
            with contextlib.redirect_stdout(io.StringIO()) as said: self.assertIsNone(keeps.take("os interface", (old["key"], old["exact"], {"--output": to})))
            self.assertIn("no space", said.getvalue()); self.assertFalse(os.path.exists(to))
            with contextlib.redirect_stdout(io.StringIO()) as said: keeps.keep("os interface", [], "/none", ("k",) * 4, "")
            self.assertIn("isn't kept", said.getvalue())
            put(at + "/antt-core", "another"); put(at + "/rattle", text_of(at + "/rattle") + "# another\n")
            r = subprocess.run([sys.executable, "-B", ci_proofs.__file__, "run", "arm64-ground", at + "/fourth"], env={**os.environ, **own, "EARLIER": at + "/out"}, capture_output=True, text=True)
            self.assertIn("another compiler", r.stderr)
            # The verdict: a fault in a run that may take none, and never a full check in one that may.
            want = {"arm64-ground": ci_proofs.fresh("steps", "arm64-ground").splitlines()}
            needs = {n: {"result": "success"} for n in ("plan", "build", "arm64-ground")}
            sums = {k: again["used"][k] for k in ("rattle", "antt")}
            self.assertEqual(ci_proofs.faults(want, [again], needs, "c" * 40, "2", sums, True), [])
            self.assertEqual(ci_proofs.faults(want, [again], needs, "c" * 40, "2", sums), ["arm64-ground: steps of runs 1, and this run may take none"])
            os.makedirs(at + "/results"); put(at + "/results/a.json", json.dumps(again)); put(at + "/needs", "{}")
            said, faults = io.StringIO(), ci_proofs.faults
            ci_proofs.faults = lambda *_: []
            try:
                with contextlib.redirect_stdout(said), self.assertRaises(SystemExit) as end: ci_proofs.verdict(list(ci_proofs.PARTS), at + "/results", at + "/needs")
            finally: ci_proofs.faults = faults
            self.assertEqual(end.exception.code, 0)
            self.assertIn("\nfull: no. Commit", said.getvalue())
            self.assertIn(f"ACCEPTED, {ran} OF {ran + tables} STEPS REUSED from runs 1, BUT THIS IS NO FULL CHECK FROM NOTHING", said.getvalue().splitlines()[0])
            print(f"\n{ran} steps of a ground job, all taken by a second run")

    def test_the_verdict_works_out_the_lists_of_the_logic(self):
        with tempfile.TemporaryDirectory() as at:
            read = lambda job: {"job": job, "kept": {"one contracts": {"reads": {"hashes-whole": "5"}}}}
            its = ci_proofs.lists_read([read("arm64-ground"), read("x86-theorems-1"), {"job": "recheck"}])
            self.assertEqual({side: {n for n in l if n.startswith("hashes-")} for side, l in its.items()}, {side: {f"hashes-{l}" for l in ("base", "front", "backend", "whole")} for side in ("arm64", "x86")})
            # A module of a crate with modules left out is a changed copy, which the verdict writes too. Where none is left out, none is.
            self.assertIn("linux.Lib.antt", its["arm64"])
            self.assertNotIn("linux.Lib.antt", its["x86"])
            self.assertNotEqual(its["arm64"]["hashes-whole"], its["x86"]["hashes-whole"])  # only one has the ARM64 model
            self.assertEqual(its["arm64"]["hashes-base"], its["x86"]["hashes-base"])
            self.assertEqual(ci_proofs.lists_read([{"job": "arm64-ground", "kept": {"one contracts": {"reads": {"one.interface": "5"}}}}]), {})

    def test_the_result_from_a_mac(self):
        import hardware
        text = text_of(f"{ci_proofs.REPO}/{hardware.TEST}")
        parts, modules = hardware.parts_of_test(text)
        self.assertNotIn("layers", modules)
        for what, old, new, same in (("a comment", "def lay_model(tree):", "# more\ndef lay_model(tree):", True), ("a crate", "\ndef libraries():", "\ndef libraries():\n    print()", True), ("a case count", "count=1500", "count=1", False),
                                     ("a helper", 'shutil.copytree(HERE + "/model"', 'shutil.copytree(HERE + "/other"', False), ("a seed", "RUNS_HERE = [(1, [])", "RUNS_HERE = [(9, [])", False),
                                     ("a wrong model", '("CFINV does nothing"', '("CFINV does little"', False), ("another reading of the logic", "\ndef compare(", "\nEXECUTE = 'other'\ndef compare(", False)):
            with self.subTest(what):
                self.assertEqual(text.count(old), 1)
                self.assertEqual(hardware.parts_of_test(text.replace(old, new))[0] == parts, same)
        # `name` is used in the test, and a list that only has a comprehension over `name` isn't part of it. With `:=` it is.
        for more, same in (("ANOTHER = [name for name in range(3)]\n", True), ("ANOTHER = [(name := i) for i in range(3)]\n", False)):
            with self.subTest(more): self.assertEqual(hardware.parts_of_test(text.replace("\ndef compare(", "\n" + more + "\ndef compare("))[0] == parts, same)
        with self.assertRaisesRegex(ValueError, "another form"): hardware.parts_of_test(text.replace("    if slow:\n", "    if slow or 1:\n"))
        # The key has what a link leads to, and changes with it.
        all, found = hardware.files_of("HEAD")
        there = os.path.relpath(os.path.realpath(f"{ci_proofs.REPO}/rattle/logic/semantics/integers/src/Integer.antt"), ci_proofs.REPO)
        self.assertTrue(there.startswith("rattle/third_party/") and there in found)
        self.assertFalse({p for p in found if p.startswith("rattle/compiler/") and not p.startswith("rattle/compiler/backend/arm64/model/")})
        before = hardware.key("HEAD")
        with unittest.mock.patch.object(hardware, "files_of", lambda commit: (all | {there: "another"}, found)): self.assertNotEqual(hardware.key("HEAD"), before)
        with unittest.mock.patch.object(hardware, "files_of", lambda commit: (all | {"README.md": "another"}, found)): self.assertEqual(hardware.key("HEAD"), before)
        steps, its = ci_proofs.fresh("steps", "hardware").splitlines(), hardware.pin.pin()
        good = {"job": "hardware", "commit": its["commit"], "run": its["run"], "finished": True, "reused": {}, "steps": {s: "accepted" for s in steps}, "commands": [], "used": {}, "made": {}, "kept": {}}
        self.assertEqual(hardware.fault(good, steps), "")
        for what, more in {"another run": {"run": "1"}, "another commit": {"commit": "0"}, "not finished": {"finished": False}, "taken itself": {"reused": {"a": "1"}}, "a step less": {"steps": {s: "accepted" for s in steps[1:]}},
                           "a step more": {"steps": good["steps"] | {"more": "accepted"}}, "a wrong model accepted": {"steps": good["steps"] | {steps[1]: "refused"}}}.items():
            with self.subTest(what): self.assertNotEqual(hardware.fault(good | more, steps), "")
        with unittest.mock.patch.object(hardware, "key", lambda commit: commit), self.assertRaisesRegex(ValueError, "has changed since"): hardware.take(steps)
        # The verdict takes it itself, and a job that was skipped without that is a fault.
        with tempfile.TemporaryDirectory() as at:
            os.makedirs(at + "/results"); put(at + "/needs", json.dumps({"plan": {"result": "success"}, "hardware": {"result": "skipped"}}))
            def gone(steps): raise ValueError("no such artifact")
            for take, together, code in (lambda steps: json.loads(json.dumps(good)), True, 0), (gone, True, 1), (lambda steps: good, False, 1):
                said = io.StringIO()
                with unittest.mock.patch.object(hardware, "take", take), unittest.mock.patch.multiple(ci_proofs, TOGETHER=together, broken=lambda *_: []), contextlib.redirect_stdout(said), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as end:
                    ci_proofs.verdict(["hardware"], at + "/results", at + "/needs")
                self.assertEqual(end.exception.code, code or 10, said.getvalue()[:900])
                self.assertEqual(f"is from run {its['run']}, as nothing that it rests on has changed" in said.getvalue().splitlines()[0], not code)

    def test_what_makes_a_step_run_again(self):
        """Each kind of input is changed once, and the step has to run again. The compiler is a stand-in that refuses a source with the word `wrong`."""
        with tempfile.TemporaryDirectory() as at:
            at = os.path.realpath(at)
            for d in ("tree/crate/src", "tree/proofs", "tree/Lemmas", "seed/proved"): os.makedirs(f"{at}/{d}")
            files = {"tree/crate/src/lib.rt": "fn", "tree/proofs/P.antt": "p = 1", "tree/Lemmas/L.antt": "-- said\nl = 1", "seed/proved/low.interface": "i", "seed/proved/low.contracts": "c",
                     "seed/proved/low.contracts.records": "r", "seed/proved/logic": "g",
                     "rattle": "#!/bin/sh\nwhile [ \"$1\" != --output ]; do shift; done\necho ran >> " + at + "/ran\ngrep -q wrong crate/src/lib.rt proofs/P.antt && exit 1\nenv | cut -d = -f 1 > " + at + "/env\necho out > \"$2\"\n"}
            for n, text in files.items(): put(f"{at}/{n}", text)
            os.chmod(at + "/rattle", 0o755); put(at + "/ran")
            def words(out): return [at + "/rattle", "theorem", "--target", "x86_64-linux", "--crate-name", "one", "--output", out + "/one.theorem", "--threads", "1", "--checked-logic", out + "/logic",
                "--interface", out + "/low.interface", "--contracts", out + "/low.contracts", "--antt", "Proofs/P.antt=proofs/P.antt", "--antt", "Lemmas/L.antt=Lemmas/L.antt", "--untracked", "crate/src/lib.rt"]
            count = 0
            def go(change=lambda: None, more=(), earlier=True, code=0, **patches):
                """Whether the step ran, in a new job that has the seed's result beside it."""
                nonlocal count
                count += 1; out = f"{at}/{count}"
                for n in ("low.interface", "low.contracts", "low.contracts.records", "logic"): os.makedirs(out + "/proved", exist_ok=True); put(f"{out}/proved/{n}", text_of(f"{at}/seed/proved/{n}"))
                change()
                before, here = len(text_of(at + "/ran").splitlines()), os.getcwd()
                with unittest.mock.patch.multiple(ci_proofs, TOGETHER=True, **patches), unittest.mock.patch.dict(os.environ, {"RATTLE": at + "/rattle", "RUN": str(count)}), contextlib.redirect_stdout(io.StringIO()):
                    result = ci_proofs.Result("x86-theorems-1", out)
                    ran = ci_proofs.measured(result, kept=ci_proofs.Kept(result, at + "/seed" if earlier else None))([*words(out + "/proved"), *more], at + "/tree")
                os.chdir(here)
                self.assertEqual(ran[0], code)
                for n, text in files.items(): put(f"{at}/{n}", text)
                return len(text_of(at + "/ran").splitlines()) - before == 1, result.has
            ran, seed = go(earlier=False, FROM_NOTHING=True)
            self.assertTrue(ran)
            self.assertEqual(seed["anew"], {"one theorem": "there is no earlier run to take from"})
            entry = seed["kept"]["one theorem"]
            self.assertEqual((entry["run"], entry["commit"], entry["from_nothing"], entry["step"]), ("1", "c" * 40, True, ci_proofs.STEP))
            self.assertEqual(set(entry["reads"]), {"low.interface", "low.contracts", "logic"})
            put(at + "/seed/proved/one.theorem", text_of(at + "/1/proved/one.theorem"))
            def said(**more):
                its = json.loads(json.dumps(seed)); its["kept"]["one theorem"] |= more
                put(at + "/seed/result.json", json.dumps({k: v for k, v in its.items()}))
            said()
            os.environ["ANOTHER_VARIABLE"] = "x"
            ran, again = go()
            self.assertEqual((ran, again["reused"], again["kept"]["one theorem"]), (False, {"one theorem": "1"}, entry))
            self.assertFalse(go(more=("--threads", "2"))[0])  # it only changes the time
            to = lambda n, text: lambda: put(f"{at}/{n}", text)
            here = lambda n, text: lambda: put(f"{at}/{count}/proved/{n}", text)
            def runs_for(why, its):
                self.assertEqual((its[0], its[1]["anew"], its[1]["reused"]), (True, {"one theorem": why}, {}))
            for what, change, why in (("source", to("tree/crate/src/lib.rt", "fn 2"), "root crate/src/lib.rt has changed"), ("proof", to("tree/proofs/P.antt", "p = 2"), "--antt Proofs/P.antt proofs/P.antt has changed"),
                                      ("a lemma", to("tree/Lemmas/L.antt", "-- said\nl = 2"), "--antt Lemmas/L.antt has changed"),
                                      ("a comment", to("tree/Lemmas/L.antt", "-- more\nl = 1"), "a comment has changed in a proof"),
                                      ("interface below", here("low.interface", "2"), "--interface low.interface has changed"), ("contracts below", here("low.contracts", "2"), "--contracts low.contracts has changed"),
                                      ("beside the contracts", here("low.contracts.records", "2"), "beside low.contracts.records has changed"), ("logic", here("logic", "2"), "--checked-logic logic has changed")):
                with self.subTest(what): runs_for(why, go(change))
            for flag in (("--sliced",), ("--max-type-depth", "9"), ("--processor", "avx512")):
                with self.subTest(flag): runs_for(" ".join(flag) + " is new", go(more=flag))
            for name in ("RATTLE_ANY", "ANTT_ANY"):
                with self.subTest(name), unittest.mock.patch.dict(os.environ, {name: "1"}): runs_for(f"env {name}=1 is new", go())
            with self.subTest("another way to run a step"): runs_for("one_step.py, which runs a step, has changed", go(STEP="0" * 64))
            with self.subTest("another compiler"), self.assertRaisesRegex(SystemExit, "another compiler"): go(lambda: put(at + "/rattle", files["rattle"] + "# 2\n"))
            put(at + "/rattle", files["rattle"])
            for what, more in {"a run that wasn't from nothing": {"from_nothing": False}, "an unknown origin": {"from_nothing": None}, "another key": {"key": "0" * 64}}.items():
                said(**more)
                with self.subTest(what): self.assertTrue(go()[0])
            its = json.loads(json.dumps(seed)); del its["kept"]["one theorem"]["from_nothing"], its["kept"]["one theorem"]["step"]
            put(at + "/seed/result.json", json.dumps(its))
            self.assertTrue(go()[0])  # as entries were before: only the pin's own run counts then
            named = ci_proofs.pin.pin() | {"run": "1", "seed_step": ci_proofs.STEP}
            with unittest.mock.patch.object(ci_proofs.pin, "pin", lambda: named): self.assertFalse(go()[0])
            with unittest.mock.patch.object(ci_proofs.pin, "pin", lambda: named | {"seed_step": "0" * 64}): self.assertTrue(go()[0])
            its["kept"]["one theorem"] |= {"key": "0" * 64}; del its["kept"]["one theorem"]["inputs"]
            put(at + "/seed/result.json", json.dumps(its))
            runs_for("an input has changed, and the earlier run didn't record which inputs it had", go())
            said(); put(at + "/seed/proved/one.theorem", "damaged")
            runs_for("the earlier one.theorem is missing or damaged", go())
            put(at + "/seed/proved/one.theorem", text_of(at + "/1/proved/one.theorem"))
            # A wrong source or proof is refused, though the right one is there to take, and nothing is kept of it.
            for n in ("tree/crate/src/lib.rt", "tree/proofs/P.antt"):
                ran, its = go(to(n, "wrong"), code=1)
                self.assertEqual((ran, its["kept"], its["reused"]), (True, {}, {}))
            self.assertFalse(go()[0])
            self.assertNotIn("ANOTHER_VARIABLE", text_of(at + "/env").split())  # a step doesn't see what the key doesn't have
            # The verdict of a run that is put together.
            sums = {k: named[k] for k in ("rattle", "antt", "antt_core")}
            low = {"job": "x86-ground", "run": "2", "reused": {}, "kept": {"low contracts": {"run": "2", "files": entry["reads"], "reads": {}}}}
            top = {"job": "x86-theorems-1", "run": "2", "reused": {"one theorem": "1"}, "kept": {"one theorem": entry}}
            of = lambda **more: [low, top | {"kept": {"one theorem": entry | more}}]
            self.assertEqual(ci_proofs.broken([low, top], sums), [])
            self.assertIn("doesn't count", ci_proofs.broken(of(from_nothing=False), sums)[0])
            self.assertIn("doesn't count", ci_proofs.broken(of(run="3"), sums)[0])
            self.assertIn("nothing says from where", ci_proofs.broken([low, top | {"kept": {}}], sums)[0])
            self.assertIn("that no step here made or took", ci_proofs.broken([top], sums)[0])
            # No step makes the lists of the logic's sums. The verdict's own sums decide, for the side that read one, and no job's word does.
            read = top | {"kept": {"one theorem": entry | {"reads": entry["reads"] | {"hashes-whole": "5"}}}}
            for what, lists, more in (("the same", {"x86": {"hashes-whole": "5"}}, {}), ("another sum", {"x86": {"hashes-whole": "6"}}, {}), ("another list", {"x86": {"hashes-base": "5"}}, {}),
                                      ("another side's", {"arm64": {"hashes-whole": "5"}}, {}), ("none", {}, {}), ("only a job's word", {}, {"lists": {"hashes-whole": "5"}})):
                with self.subTest(what):
                    self.assertEqual(ci_proofs.broken([low | more, read], sums, lists), [] if what == "the same" else ["x86-theorems-1: one theorem read a hashes-whole that no step here made or took"])
            self.assertIn("pin.json says", ci_proofs.broken([low, top], sums | {"rattle": "0"})[0])
            put(at + "/r.json", json.dumps(again | {"commands": [["one theorem (reused)", 0, 0, 0, 0], ["two theorem", 0, 1, 1, 1]]})); put(at + "/needs", "{}"); os.makedirs(at + "/results"); os.replace(at + "/r.json", at + "/results/r.json")
            heard = io.StringIO()
            # A pin at a run that didn't note how it ran its steps, as the first one's. A later pin has no `seed_step`, and says nothing of that.
            with unittest.mock.patch.object(ci_proofs.pin, "pin", lambda: named), unittest.mock.patch.multiple(ci_proofs, TOGETHER=True, faults=lambda *_: [], broken=lambda *_: []), contextlib.redirect_stdout(heard), self.assertRaises(SystemExit) as end:
                ci_proofs.verdict(list(ci_proofs.PARTS), at + "/results", at + "/needs")
            self.assertEqual(end.exception.code, 0)
            self.assertIn("its steps saw the runner's whole environment", heard.getvalue())
            for parts, fault, code in (["arm64"], [], 0), (list(ci_proofs.PARTS), ["one"], 1):
                with unittest.mock.patch.multiple(ci_proofs, TOGETHER=True, faults=lambda *_: [], broken=lambda *_: fault), contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as end:
                    ci_proofs.verdict(parts, at + "/results", at + "/needs")
                self.assertEqual(end.exception.code, code)
            self.assertTrue(heard.getvalue().startswith("## ACCEPTED, PUT TOGETHER FROM STEPS PROVED FROM NOTHING: 1 of 2 steps ran now, and 1 are from runs 1"), heard.getvalue()[:300])
            self.assertIn("Whether the new one accepts them is said by the next full run", heard.getvalue())

    def test_a_green_run_says_whether_it_is_the_full_check(self):
        """No fault ends green, whatever ran. `full` is yes only for every part with no step of an earlier run, and no release takes another."""
        with tempfile.TemporaryDirectory() as at:
            os.makedirs(at + "/results"); put(at + "/needs", "{}")
            ran = {"job": "arm64-ground", "commands": [["one theorem", 0, 1, 1, 1]], "steps": {}, "used": {}, "reused": {}, "kept": {}}
            taken = ran | {"commands": [["one theorem (reused)", 0, 0, 0, 0]], "reused": {"one theorem": "1"}}
            every = list(ci_proofs.PARTS)
            for what, result, parts, fault, code, full, short in (("all, from nothing", ran, every, [], 0, "yes", "ACCEPTED, 0 of 1 steps reused, the full check"),
                                                                 ("a step taken", taken, every, [], 0, "no", "ACCEPTED, 1 of 1 steps reused, no full check from nothing"),
                                                                 ("only a part", ran, ["arm64"], [], 0, "no", "ACCEPTED, 0 of 1 steps reused, no full check from nothing"),
                                                                 ("a fault", ran, every, ["one"], 1, "no", "FAILED")):
                with self.subTest(what):
                    put(at + "/results/a.json", json.dumps(result)); put(at + "/output", "")
                    with unittest.mock.patch.object(ci_proofs, "faults", lambda *_: fault), unittest.mock.patch.object(ci_proofs, "other_scripts", lambda _: []), unittest.mock.patch.object(ci_proofs, "told_library", lambda _: []), \
                         unittest.mock.patch.dict(os.environ, {"COMMIT": "c" * 40, "RUN": "2", "GITHUB_OUTPUT": at + "/output", "GITHUB_STEP_SUMMARY": ""}), contextlib.redirect_stdout(io.StringIO()) as heard, self.assertRaises(SystemExit) as end:
                        ci_proofs.verdict(parts, at + "/results", at + "/needs")
                    self.assertEqual((end.exception.code, text_of(at + "/output")), (code, f"said={short}\nfull={full}\n"))
                    self.assertIn(f"\nfull: {full}. Commit", heard.getvalue())
            flow = text_of(os.path.join(ci_proofs.REPO, ".github/workflows/ci-proofs.yml"))
            self.assertIn('name: "${{ needs.verdict.outputs.said }} (full: ${{ needs.verdict.outputs.full }})"', flow)
            self.assertIn("id: verdict", flow)

    def test_what_the_report_says(self):
        """Each origin is told as the entry has it. An old entry says nothing about it, and neither does the report, unless pin.json names its run."""
        new = {"run": "5", "commit": "a" * 40, "from_nothing": True, "key": "k1"}
        results = [{"job": "x86-ground", "commands": [["s", 0, 1, 1, 1]] * 7, "kept": {"a theorem": new, "b theorem": new | {"from_nothing": False, "run": "6"}, "c theorem": {"run": "7", "key": "k3"}, "d theorem": {"run": "8", "key": "k4"}},
                    "reused": {"a theorem": "5", "b theorem": "6", "c theorem": "7", "d theorem": "8"}, "anew": {"e theorem": "x has changed; y is new", "f theorem": "x has changed"}}]
        with unittest.mock.patch.object(ci_proofs.pin, "pin", lambda: {"run": "8", "seed_step": ci_proofs.STEP}): short, each = map("\n".join, ci_proofs.reuse(results))
        self.assertIn("4 steps are accepted with the store", short)
        self.assertIn("2 that could have been taken ran now, and 1 more are never taken", short)
        for its in ("run 5, commit aaaaaaaaa, from nothing", "run 6, commit aaaaaaaaa, not from nothing", "run 7, origin not recorded", "run 8, from nothing, as pin.json says of that run"): self.assertIn(f"- 1 from {its}\n", short + "\n")
        self.assertIn("- 2: x has changed\n- 1: y is new", short)
        self.assertIn("| x86-ground | c theorem | k3 | run 7, origin not recorded |", each)
        self.assertIn("| x86-ground | e theorem | | ran now: x has changed; y is new |", each)
        self.assertNotIn("proved from nothing", short + each)

    def test_whose_steps_count(self):
        """To put a check together, `earlier` takes the run with the most steps that count: the pin's own, or one that was started on main."""
        with tempfile.TemporaryDirectory() as at:
            put(at + "/rattle", "r"); own = ci_proofs.sum_of(at + "/rattle")
            entry = {"key": "k", "exact": "e", "said": False, "files": {}, "from_nothing": True}
            branch = {"1": "work", "2": "work", "3": "main", "4": "main"}
            has = {"1": {"a": entry}, "2": dict.fromkeys("abcd", entry), "3": dict.fromkeys("ab", entry), "4": {n: entry | {"from_nothing": n == "a"} for n in "abc"}}
            taken = []
            def download(run, name, folder, repo):
                os.makedirs(folder, exist_ok=True)
                if name.startswith("result-"): put(f"{folder}/x86-ground.json", json.dumps({"job": "x86-ground", "run": run, "commit": "c", "used": {"rattle": own}, "made": {"x86-ground.tar.zst": "s"}, "finished": True, "kept": {n: {"run": run, **it} for n, it in has[run].items()}}))
                else: taken.append(run)
            def which(runs):
                taken.clear()
                with (unittest.mock.patch.multiple(ci_proofs, TOGETHER=True, unpack=lambda *_: None), unittest.mock.patch.object(ci_proofs.pin, "pin", lambda: {"run": "1", "seed_step": ""}),
                      unittest.mock.patch.multiple(tools, download=download, runs_with=lambda *_: iter(runs), gh=lambda _, path: json.dumps({"head_branch": branch[path.split("/")[-1]]})),
                      unittest.mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "a/b", "RATTLE": at + "/rattle", "RUN": "9"}), contextlib.redirect_stdout(io.StringIO())): ci_proofs.earlier("x86-ground", at + "/earlier")
                return taken
            self.assertEqual(which(["4", "3", "2"]), ["3"])
            self.assertEqual(which(["2"]), ["1"])  # the pin's own is on a branch here, and pin.json names it

    def test_preflight(self):
        """Each kind of reference is broken once, in the texts that it reads and not on the disk. Then a result in a small repository of its own."""
        import preflight
        def told(change=lambda path, text: text, **more):
            for f in (preflight.text_of, preflight.declared): f.cache_clear()
            read, own = preflight.text_of, functools.cache(lambda path: change(path, read(path)))
            preflight.faults.clear()
            with unittest.mock.patch.dict(sys.modules), unittest.mock.patch.multiple(preflight, text_of=own, by_itself=lambda *_: None, **more):
                for name in ("prove", "layers", "parts"): sys.modules.pop(name, None)  # another test may have made it x86's
                preflight.look()
            preflight.declared.cache_clear()
            return list(preflight.faults)
        self.assertEqual(told(), [])
        line = 1 + text_of(f"{ci_proofs.ARM64}/prove.py").split('"a return that pops 16 bytes"')[0].count("\n")
        self.assertTrue(told(lambda path, text: text.replace("pop_word = 0xF8408490", "p") if path.endswith("specs/Encoding.antt") else text)[0].startswith(f"rattle/compiler/backend/arm64/prove.py:{line}: "))
        for end, old, new, said in (("quick/src/encode/words.rt", "pub fn release<level l>", "pub fn let_go<level l>", "names words.release"),
                                    ("quick/src/encode/words.rt", "pub fn release<level l>", "pub fn more<level l>(out: &mut Encoder) {}\npub fn release<level l>", "is written for"),
                                    ("specs/Encoding.antt", "pop_word = 0xF8408490", "popping = 0xF8408490", "a return that pops 16 bytes"),
                                    ("darwin/lemmas/Example.antt", "are_outside", "lie_outside", "declares calls_are_outside"),
                                    ("arm64/statements.tsv", "Rattle-assembler-", "Rattle-a_gone_crate-", "which the script doesn't prove"),
                                    # A row that `|=` adds, and one that `solved` changes.
                                    ("darwin/lemmas/Correct.antt", "end + 65536 ≤ process.registers.sp", "end + 1 ≤ process.registers.sp", "a stack below a program with arguments"),
                                    ("darwin/lemmas/Loading.antt", "rw outside refl", "rw outer refl", "a pointer in the first page")):
            with self.subTest(said): self.assertIn(said, "\n".join(told(lambda path, text: text.replace(old, new) if path.endswith(end) else text)))
        # A name that no source has, as in the two rows that run 51665253872 didn't count. One that the row declares itself passes.
        word = "pop_word = 0xF8408490"
        def rows_with(new):
            load = ci_proofs.load
            def with_row(out="/none"):
                its = load(out); its.WRONG_WORDS = [*its.WRONG_WORDS, ("a row of the test", word, new, "Words")]; return its
            with unittest.mock.patch.object(ci_proofs, "load", with_row): return [f for f in told() if "a row of the test" in f or "brings in" in f]
        self.assertEqual([f.split(": no source has the name ")[1] for f in rows_with(word + " given is_far_word")], ["is_far_word, which the row brings in"])
        self.assertEqual(rows_with(word + " given is_far_word\n  is_far_word : ℕ"), [])
        self.assertEqual(rows_with(word + " (λ is_far_word. is_far_word) -- and is_near_nothing"), [])
        load = ci_proofs.load
        def with_another(out="/none"): its = load(out); its.WRONG_ANOTHER = [("one", 2)]; return its
        with unittest.mock.patch.object(ci_proofs, "load", with_another): self.assertIn("doesn't know the shape of WRONG_ANOTHER", told()[0])
        with tempfile.TemporaryDirectory() as at:
            git = lambda *words: subprocess.run(["git", "-C", at, "-c", "user.name=a", "-c", "user.email=a", *words], check=True, capture_output=True, text=True).stdout
            os.makedirs(at + "/read"); put(at + "/read/a", "1"); put(at + "/another", "1"); put(at + "/program", "p")
            git("init", "-q"); git("add", "."); git("commit", "-q", "-m", "one")
            def found():
                for f in (preflight.text_of, preflight.files): f.cache_clear()
                preflight.faults.clear(); preflight.results(); return list(preflight.faults)
            with unittest.mock.patch.object(preflight, "ROOT", at):
                preflight.note(at + "/o.measured.json", "HEAD", at + "/program", "/any/where/o.log", ["read", "another"])
                its = json.loads(text_of(at + "/o.measured.json"))
                with self.assertRaisesRegex(SystemExit, "as soon as it is added"): preflight.note(at + "/read/o.measured.json", "HEAD", at + "/program", "o.log", ["read"])
                with self.assertRaisesRegex(SystemExit, "doesn't have gone"): preflight.note(at + "/p.measured.json", "HEAD", at + "/program", "o.log", ["gone"])
                self.assertEqual((its["log"], its["read"]["read"], len(its["compiler"])), ("o.log", git("rev-parse", "HEAD:read").strip(), 64))
                put(at + "/README.md", "[here](o.measured.json)\n"); put(at + "/other", "1"); git("add", "."); git("commit", "-q", "-m", "two")
                self.assertEqual(found(), [])  # nothing that it read has changed
                put(at + "/read/a", "2"); put(at + "/README.md", "[here](gone.measured.json)\n"); git("add", "."); git("commit", "-q", "-m", "three")
                self.assertIn("read is now", found()[0]); self.assertIn("names the result gone.measured.json", found()[1])
                put(at + "/o.measured.json", json.dumps(its | {"old": "for history"})); self.assertEqual(len(found()), 1)
            for f in (preflight.text_of, preflight.files): f.cache_clear()

    def test_the_pin(self):
        folders, used = ci_proofs.pin.crates()
        counts = lambda path: ci_proofs.pin.is_guarded(path, folders, used)
        for path in ("antt/crates/antt-elab/src/lib.rs", "rattle/logic/semantics/integers/src/Any.antt", "rattle/bootstrap/steps.sh", "rattle/compiler/lower/src/lib.rt", "rattle/compiler/cli/rattle/src/proofs.rt",
                     "rattle/compiler/cli/src/disk.rt", "rattle/compiler/proving/prover/src/contracts.rt", "rattle/compiler/backend/x86/assembler/src/lib.rt", "rattle/compiler/backend/object/src/lib.rt",
                     "rattle/compiler/backend/a_new_crate/src/lib.rt", "rattle/compiler/a_new_crate/src/lib.rt"): self.assertTrue(counts(path), path)
        for path in ("rattle/library/std/src/lib.rt", "rattle/compiler/backend/macho/src/lib.rt", "rattle/compiler/backend/runtime/darwin/shim.c", "rattle/compiler/backend/arm64/prove.py", "rattle/compiler/lower/proofs/Any.antt",
                     "rattle/compiler/cli/rattle/src/build.rt", "rattle/tools/ci-proofs/ci_proofs.py", "README.md"): self.assertFalse(counts(path), path)
        # A guarded link leads to a file of third_party, and that one counts as well. Its neighbours that no such link names don't.
        behind, link = ci_proofs.pin.behind_links(folders, used), "rattle/logic/semantics/integers/src/Integer.antt"
        there = os.path.relpath(os.path.realpath(f"{ci_proofs.REPO}/{link}"), ci_proofs.REPO)
        self.assertTrue(there.startswith("rattle/third_party/") and there in behind)
        names = [there, "rattle/third_party/a_new_one/LICENSE", "README.md", link]
        with unittest.mock.patch.object(ci_proofs.pin, "behind_links", lambda *_: behind), unittest.mock.patch.object(ci_proofs.pin.subprocess, "run", lambda *_, **__: subprocess.CompletedProcess([], 0, "\0".join(names) + "\0", "")), \
                unittest.mock.patch.object(ci_proofs.pin, "crates", lambda: (folders, used)):
            self.assertEqual(ci_proofs.pin.changed("a", "b"), [there, link])
        its = ci_proofs.pin.pin()
        self.assertEqual([len(its[k]) for k in ("rattle", "antt", "antt_core", "commit")], [64, 64, 64, 40])

    def test_a_pin_at_a_run_with_red_jobs(self):
        pin = ci_proofs.pin
        def ended(red, said, status="completed", commit="c"):
            jobs = [{"name": "arm64-ground", "conclusion": "success"}, {"name": "hardware", "conclusion": "skipped"}, {"name": "verdict", "conclusion": "failure"}] + [{"name": n, "conclusion": c} for n, c in red]
            answers = [json.dumps({"status": status, "head_sha": commit}), json.dumps({"total_count": len(jobs), "jobs": jobs})]
            with unittest.mock.patch.object(pin, "pin", lambda: {"run": "7", "commit": "c", "red": said}), unittest.mock.patch.object(pin.tools, "gh", lambda *w: answers["/jobs" in w[1]]), \
                    unittest.mock.patch.dict(os.environ, GITHUB_REPOSITORY="a/b"), contextlib.redirect_stdout(io.StringIO()) as heard:
                pin.same_red()
            return heard.getvalue()
        self.assertEqual(ended([], {}), "the pin's run is green\n")
        self.assertIn("but for arm64-wrong-3, o3-wrong-10", ended([("arm64-wrong (3)", "failure"), ("o3-wrong (10)", "cancelled")], {"arm64-wrong-3": "a", "o3-wrong-10": "b"}))
        self.assertIn("but for quick-recheck, recheck", ended([("quick-recheck", "failure"), ("recheck", "failure")], {"quick-recheck": "a", "recheck": "b"}))
        for job in ("quick-recheck", "recheck", "o3-recheck"): self.assertFalse(ci_proofs.may_keep(job))  # which is why they may be red
        for red, said, more, why in (([("arm64-wrong (3)", "failure")], {}, {}, "red in arm64-wrong-3, and pin.json names none"),
                                     ([], {"arm64-wrong-3": "a"}, {}, "red in no job, and pin.json names arm64-wrong-3"),
                                     ([("arm64-theorems (1)", "failure")], {"arm64-theorems-1": "a"}, {}, "only jobs with wrong variants and second checks"),
                                     ([("hardware", "cancelled")], {"hardware": "a"}, {}, "only jobs with wrong variants and second checks"),
                                     ([("hardware", "cancelled")], {}, {}, "red in hardware, and"),
                                     ([("arm64-wrong (3)", "failure")], {"arm64-wrong-3": " "}, {}, "each with a reason"),
                                     ([], {}, {"status": "in_progress"}, "hasn't ended"), ([], {}, {"commit": "d"}, "is of commit d")):
            with self.subTest(why), self.assertRaisesRegex(SystemExit, why): ended(red, said, **more)

    def test_a_job_with_wrong_variants_goes_on_after_a_bad_row(self):
        class Surprise(Exception): pass
        with tempfile.TemporaryDirectory() as at:
            os.makedirs(at + "/tree"); put(at + "/source", "right"); os.symlink(at + "/source", at + "/tree/file")
            rows = [("first", "bad"), ("second", "good"), ("third", "bad"), ("fourth", "good")]
            def wrong_theorems(tree, proof):  # as prove.py's: it stops at its first bad row, and leaves the tree changed
                for name, kind in prove.WRONG_THEOREMS:
                    self.assertTrue(os.path.islink(tree + "/file"), f"{name} sees the change of the row before")
                    os.remove(tree + "/file"); put(tree + "/file", "wrong"); put(tree + "/more", name)
                    if kind == "bad": raise Surprise(f"{name}: refused, but that shows nothing: x")
                    print(f"refused in here: {name}"); os.remove(tree + "/file"); os.remove(tree + "/more"); os.symlink(at + "/source", tree + "/file")
            def wrong_programs(tree, proof):  # its second list is built together
                for name, *_ in prove.WRONG_PROGRAMS: print(f"refused in there: {name}")
                raise Surprise("an error in the wrong code of codegen shows nothing: y")
            prove = types.SimpleNamespace(OUT=at, Surprise=Surprise, Proof=lambda *_: None, WRONG_WORDS=[], WRONG_THEOREMS=list(rows), wrong_theorems=wrong_theorems,
                                          wrong_programs=wrong_programs, WRONG_PROGRAMS=[("a program",)], WRONG_CODE=[("one code",), ("another",)])
            steps, heard = [], io.StringIO()
            with unittest.mock.patch.multiple(ci_proofs, of_order=lambda _: set(), measured=lambda *_: None,
                                              group=lambda *_: [*(("theorem", n) for n, _ in rows), ("several", "wrong_programs")]), \
                    contextlib.redirect_stdout(heard), self.assertRaises(Surprise) as end:
                ci_proofs.wrong(prove, at + "/tree", "arm64-wrong-1", types.SimpleNamespace(step=lambda name, *_: steps.append(name)))
            self.assertEqual(str(end.exception).split("in the log: ")[1], "first; third; wrong_programs: all of one code, another")
            self.assertEqual(steps, ["arm64 wrong one refused: second", "arm64 wrong one refused: fourth", "arm64 wrong one refused: a program, a program"])
            self.assertEqual(os.readlink(at + "/tree/file"), at + "/source"); self.assertFalse(os.path.exists(at + "/tree/more"))
            self.assertEqual(text_of(at + "/source"), "right")
            for name in ("first", "third"): self.assertIn(f"FAILED: {name}: refused", heard.getvalue())

    def test_no_step_of_a_job_that_failed(self):
        with tempfile.TemporaryDirectory() as at:
            put(at + "/rattle", "r"); own = ci_proofs.sum_of(at + "/rattle")
            for finished in (True, False):
                def download(run, name, folder, repo):
                    os.makedirs(folder)
                    put(f"{folder}/{'j.json' if name.startswith('result-') else 'j.tar.zst'}", json.dumps({"job": "j", "run": run, "commit": "c", "used": {"rattle": own}, "kept": {"a": {}}, "made": {"j.tar.zst": "s"}, "finished": finished}))
                with unittest.mock.patch.multiple(tools, runs_with=lambda *_: ["7"], download=download), unittest.mock.patch.object(ci_proofs, "unpack", lambda *_: None), \
                        unittest.mock.patch.dict(os.environ, GITHUB_REPOSITORY="a/b", RATTLE=at + "/rattle"), contextlib.redirect_stdout(io.StringIO()) as heard:
                    ci_proofs.earlier("j", at + "/earlier")
                self.assertEqual(os.path.exists(at + "/earlier"), finished)
                self.assertEqual("nothing is taken from it" in heard.getvalue(), not finished)

    def test_the_input_of_the_tools(self):
        for path, part, is_in in (("rattle/compiler/mir/src/lib.rt", "tools", True), ("rattle/compiler/mir/src/lib.rt", "image", False), ("antt/crates/antt/src/main.rs", "antt", True),
                                  ("rattle/compiler/mir/lemmas/A.antt", "tools", False), ("rattle/compiler/mir/tests/src/lib.rt", "tools", False), ("rattle/compiler/resolve/src/tests/a.rt", "tools", True),
                                  ("rattle/compiler/backend/arm64/assembler/src/lib.rt", "tools", False), ("rattle/compiler/backend/abi/tables/model/src/A.antt", "tools", True), ("rattle/logic/sep/src/A.antt", "tools", True)):
            self.assertEqual(tools.is_read(path, part), is_in, path)
        kept = tools.ROOT
        with tempfile.TemporaryDirectory() as at:
            tools.ROOT = at = os.path.realpath(at)
            try:
                for path in ("antt/a.rs", "rattle/third_party/x/b.rt", "rattle/third_party/unused", "rattle/compiler/c/lemmas/L.antt"): os.makedirs(os.path.dirname(f"{at}/{path}"), exist_ok=True); put(f"{at}/{path}", "1")
                os.makedirs(at + "/rattle/compiler/c/src"); os.symlink("../../../third_party/x/b.rt", at + "/rattle/compiler/c/src/b.rt")
                self.assertEqual(tools.inputs("tools"), ["antt/a.rs", "rattle/compiler/c/src/b.rt", "rattle/third_party/x/b.rt"])
                os.environ |= {"SEED_SHA256": "s", "ImageOS": "o", "ImageVersion": "v"}
                keys = lambda: [tools.key(p) for p in ("antt", "tools")]
                before = keys()
                put(at + "/rattle/compiler/c/lemmas/L.antt", "2"); self.assertEqual(keys(), before)
                put(at + "/rattle/third_party/x/b.rt", "2"); after = keys()  # only the link's target
                self.assertEqual((after[0], after[1] == before[1]), (before[0], False))
                os.chmod(at + "/antt/a.rs", 0o755); self.assertFalse(set(keys()) & {*before, *after})
                last = keys(); os.environ["ImageVersion"] = "w"; self.assertFalse(set(keys()) & set(last))
                os.remove(at + "/rattle/third_party/x/b.rt")
                with self.assertRaisesRegex(SystemExit, "which isn't here"): tools.inputs("tools")
            finally: tools.ROOT = kept

    def test_who_may_have_made_it(self):
        good = {"path": tools.WORKFLOW + "@main", "event": "workflow_dispatch", "head_repository": {"full_name": "a/b"}, "repository": {"full_name": "a/b"}}
        kept = tools.gh
        try:
            for change, is_ours in (({}, True), ({"event": "schedule"}, True), ({"event": "pull_request"}, False), ({"event": "pull_request_target"}, False), ({"path": ".github/workflows/other.yml"}, False),
                                    ({"head_repository": {"full_name": "fork/b"}}, False)):
                tools.gh = lambda *_: json.dumps({**good, **change})
                self.assertEqual(tools.is_ours("1", "a/b"), is_ours, change)
        finally: tools.gh = kept

    def test_keeping_the_tools(self):
        with tempfile.TemporaryDirectory() as at:
            os.makedirs(at + "/t/generated"); put(at + "/t/rattle", "r"); put(at + "/t/generated/a", "a")
            os.environ |= {"GITHUB_RUN_ID": "7", "GITHUB_REPOSITORY": "a/b"}
            with contextlib.redirect_stdout(io.StringIO()): tools.keep("tools-k", at + "/t", at + "/k.tar.zst")
            os.remove(at + "/t/from.json")
            gh, runs, download = tools.gh, tools.runs_with, tools.download
            def fake(run, name, folder, repo): os.makedirs(folder); subprocess.run(["cp", at + "/k.tar.zst", folder], check=True)
            tools.runs_with, tools.download = lambda *_: iter([made_by]), fake
            try:
                for made_by, name, is_taken in (("7", "tools-k", True), ("8", "tools-k", False), ("7", "tools-other", False)):
                    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()): self.assertEqual(tools.fetch(name, at + "/f"), is_taken)
                    if is_taken:
                        with contextlib.redirect_stdout(io.StringIO()): tools.compare(at + "/t", at + "/f")
                        put(at + "/f/rattle", "x")
                        with self.assertRaisesRegex(SystemExit, "other bytes than the kept ones: rattle"): tools.compare(at + "/t", at + "/f")
                # An answer that isn't what it should be, such as a run whose repository is gone, is no more than "there is none".
                tools.runs_with = runs
                tools.gh = lambda *w: json.dumps({"artifacts": [{"name": "tools-k", "expired": False, "created_at": "1", "workflow_run": {"id": 7}}]} if "?" in w[1] else
                                                 {"path": tools.WORKFLOW, "event": "schedule", "head_repository": None, "repository": {"full_name": "a/b"}})
                with contextlib.redirect_stderr(io.StringIO()) as said: self.assertFalse(tools.fetch("tools-k", at + "/f"))
                self.assertIn("couldn't be fetched", said.getvalue())
            finally: tools.gh, tools.runs_with, tools.download = gh, runs, download

    def test_a_list_with_an_unproved_crate(self):
        """`macho` had no theorem once. Here it is said to have none, first while it is in X86, then while it has its theorem_test, and then without that."""
        its, (tests, others) = {"macho": ["cli", "rattle"]}, ci_proofs.theorem_tests()
        without = [c for c in ci_proofs.X86 if c != "macho"]
        with unittest.mock.patch.object(ci_proofs, "UNPROVED", its):
            with self.assertRaisesRegex(SystemExit, "macho is in X86"): ci_proofs.for_x86(ci_proofs.load())
            with unittest.mock.patch.object(ci_proofs, "X86", without):
                with self.assertRaisesRegex(SystemExit, "macho is in UNPROVED, and has a theorem_test now"): ci_proofs.for_x86(ci_proofs.load())
                left = [l for l in tests if l.split(":")[-1] != "macho"]
                self.assertEqual(len(left), len(tests) - 1)
                with unittest.mock.patch.object(ci_proofs, "theorem_tests", lambda: (left, others)):
                    ci_proofs.for_x86(ci_proofs.load())
                    with unittest.mock.patch.object(ci_proofs, "UNPROVED", {"macho": ["cli"]}), self.assertRaisesRegex(SystemExit, "macho is below"): ci_proofs.for_x86(ci_proofs.load())

    def test_the_scripts_that_a_job_loaded(self):
        """One that a script loads in its own way is noted too, and the verdict names it and sees another version of it."""
        base = "rattle/compiler/backend/arm64/"
        with tempfile.TemporaryDirectory() as at:
            code = ("import sys, importlib.util as u; sys.dont_write_bytecode = True; import ci_proofs; ci_proofs.load_script('o3', sys.argv[1]); "
                    "s = u.spec_from_file_location('any', ci_proofs.ARM64 + '/targets.py'); u.module_from_spec(s); s.loader.get_code('any'); print(ci_proofs.json.dumps(ci_proofs.scripts()))")
            its = json.loads(subprocess.run([sys.executable, "-B", "-c", code, at], cwd=os.path.dirname(os.path.abspath(ci_proofs.__file__)), check=True, capture_output=True, text=True).stdout.splitlines()[-1])
        self.assertLessEqual({base + "prove.py", base + "performs/prove.py", base + "targets.py", "rattle/tools/ci-proofs/ci_proofs.py"}, set(its))
        self.assertNotIn(base + "quick/prove.py", its)
        job = {"job": "o3-wrong-1", "finished": True, "scripts": its}
        self.assertEqual(ci_proofs.other_scripts([job]), [])
        self.assertIn("doesn't say", ci_proofs.other_scripts([job | {"scripts": {}}])[0])
        self.assertIn("and the commit has", ci_proofs.other_scripts([job | {"scripts": its | {base + "prove.py": "0"}}])[0])
        self.assertIn("no such file", ci_proofs.other_scripts([job | {"scripts": {base + "gone.py": "0"}}])[0])
        named = ci_proofs.behind_the_variants([job, {"job": "o3-ground", "scripts": {base + "other.py": "0"}}])
        self.assertEqual((set(named), base + "targets.py" in named["o3"], base + "other.py" in named["o3"]), ({"o3"}, True, False))

    def test_a_variant_with_a_proof_of_its_own(self):
        import preflight
        class Its: CRATES, WRONG_THEOREMS = {"arm64_theory": []}, [("x, as the theorem says nothing of order", (["arm64_theory contracts"], []), None), ("y", (["arm64_theory contracts"], []), None)]
        self.assertEqual([ci_proofs.said_accepted(Its, n) for n, *_ in Its.WRONG_THEOREMS], ["arm64 wrong one accepted: x, as the theorem says nothing of order", "arm64 control accepted: y"])
        self.assertEqual([ci_proofs.weight_of(Its, c) for c in (("theorem", "y"), ("word", "z"))], [150, 150])
        row = ["p", "f.antt", "a", "b", None]
        self.assertEqual([ci_proofs.variant_name("o3", r, [row]) for r in (row, ["q", *row[1:]], ["r", *row[1:4], "c contracts", None])], ["o3 wrong one accepted: p", "o3 control accepted: q", "o3 wrong one refused: r"])
        def told(steps, edits, claim):
            preflight.faults.clear(); preflight.of_theorem(Its, "a row", steps, edits, claim); return " ".join(preflight.faults)
        with unittest.mock.patch.multiple(preflight, text_of=lambda path: "old : A\n", place=lambda name: name, row=lambda *_: "here", declared=lambda _: {"known"}):
            both = [("f", "old", "new"), ("f", "new", "newer")]  # the second fits only after the first
            self.assertEqual(told(["arm64_theory contracts"], both, "newer"), "")
            self.assertEqual(told(["arm64_theory contracts"], both, "known"), "")
            self.assertIn("nothing declares old", told(["arm64_theory contracts"], both, "old"))
            self.assertIn("f has 0 of: 'new'", told(["arm64_theory contracts"], both[1:], None))
            self.assertIn("gone contracts isn't a crate and a step", told(["gone contracts"], [], None))
        preflight.faults.clear()

    def test_the_verdict_says_what_is_unproved(self):
        with tempfile.TemporaryDirectory() as at:
            put(at + "/needs", "{}")
            its = {"macho": ["cli", "rattle"]}
            for name, unproved, is_said in ((["x86"], its, True), (["arm64"], its, False), (["x86"], ci_proofs.UNPROVED, False)):
                said, faults = io.StringIO(), ci_proofs.faults
                ci_proofs.faults = lambda *_: []
                try:
                    with unittest.mock.patch.object(ci_proofs, "UNPROVED", unproved), contextlib.redirect_stdout(said), self.assertRaises(SystemExit):
                        ci_proofs.verdict(name, at + "/none", at + "/needs")
                finally: ci_proofs.faults = faults
                self.assertEqual("cli and rattle rest on macho, which has no theorem" in said.getvalue().splitlines()[0], is_said)

    def test_every_crate_is_checked_or_named(self):
        """The list as it is, and then with a name too few, one too many, and one twice."""
        ask = "import sys; sys.dont_write_bytecode = True; import ci_proofs; ci_proofs.UNCHECKED = sys.argv[1]; print(len(ci_proofs.same_unchecked()))"
        text = text_of(ci_proofs.UNCHECKED)
        with tempfile.TemporaryDirectory() as at:
            def its(changed):
                put(at + "/list.md", changed)
                r = subprocess.run([sys.executable, "-B", "-c", ask, at + "/list.md"], cwd=ci_proofs.HERE, capture_output=True, text=True)
                return r.returncode, r.stdout.strip() or r.stderr.strip()
            self.assertEqual(its(text), (0, str(len(ci_proofs.said_unchecked()))))
            self.assertTrue(its(text.replace("`apply`", "it"))[1].startswith("apply has code and rests on a file of ours"))
            self.assertTrue(its(text.replace("`apply`", "`apply`, `link`"))[1].startswith("link is in UNCHECKED.md, but it is checked"))
            self.assertEqual(its(text.replace("`apply`", "`apply`, `rewrite`"))[1], "rewrite is in UNCHECKED.md twice")

    def test_the_list_of_what_the_original_checks(self):
        import original
        self.assertEqual(original.compare(), [])
        its, rows = original.targets(), list(original.rows())
        def found(targets=its, rows=rows):
            with unittest.mock.patch.multiple(original, targets=lambda: targets, rows=lambda: iter(rows)): return " ".join(original.compare())
        self.assertIn("new_kind_of_test tests/some:one is in no row", found(its + [("new_kind_of_test", "tests/some:one")]))
        self.assertRegex(found(its + [("program_test", "tests/some:one")]), r"program_test tests/\* has \d+ now, and not \d+")
        self.assertRegex(found([t for t in its if t[0] != "trusted_test"]), "trusted_test .* has 0 now, and not 1")
        self.assertIn("is no state", found(rows=[(*r[:4], "soon", r[5]) if r[1] == "trusted_test" else r for r in rows]))
        # Theorems that a part proves can't be called open, and the other way round.
        self.assertIn("the parts prove", found(rows=[(*r[:4], "open", r[5]) if r[1] == "theorem_test" else r for r in rows]))
        self.assertIn("the parts prove", found(rows=[(*r[:4], "part:x86", r[5]) if r[1] == "theorem_test" else r for r in rows]))

    @needs_gnu_find
    def test_lemmas_test_passes_over_no_crate(self):
        """lemmas_test.sh finds crates by the names in their build files, and says nothing of one that has none."""
        import lemmas
        darwin = lemmas.OURS + "darwin"
        with tempfile.TemporaryDirectory() as at:
            lemmas.lay_out(at, True)
            self.assertEqual(lemmas.name_in(f"{at}/{darwin}/BUILD.bazel"), "arm64_darwin")
        real = lemmas.name_in
        for name, said in (None, f"no name: {darwin}"), ("other", f"{darwin}/BUILD.bazel says other, and our scripts say arm64_darwin"):
            with unittest.mock.patch.object(lemmas, "name_in", lambda build: name if build.endswith(darwin + "/BUILD.bazel") else real(build)):
                code, text = lemmas.check(True)
                self.assertEqual(code, 1); self.assertIn(said, text)

    @needs_gnu_find
    def test_a_spec_that_names_a_lemma_module(self):
        """lemmas_test accepts both trees as they are. With one import from lemmas/ more in a spec of ours, it refuses the one for ARM64 and names the module."""
        import lemmas
        real, spec = lemmas.lay_out, lemmas.OURS + "loading/specs/Image.antt"
        def changed(tree, arm64):
            real(tree, arm64)
            if not arm64: return
            text = text_of(f"{tree}/{spec}")
            os.remove(f"{tree}/{spec}")
            put(f"{tree}/{spec}", re.sub("^from ", "from Rattle.arm64_loading.specs.Lemmas.Mapping use ends_inside\nfrom ", text, count=1, flags=re.M))
        for arm64 in (False, True): self.assertEqual(lemmas.check(arm64, True), (0, ""))
        with unittest.mock.patch.object(lemmas, "lay_out", changed):
            self.assertEqual(lemmas.check(False), (0, ""))
            code, text = lemmas.check(True)
        self.assertEqual((code, re.findall(r"^Rattle\..*", text, re.M)), (1, ["Rattle.arm64_loading.specs.Lemmas.Mapping"]))

    def test_the_trusted_files(self):
        """The rule's own answer is that all is well. Then with a file too few in its list, one too many, and a library that isn't trusted."""
        import trusted
        words, = [w for rule, w in trusted.rules("logic/generated") if rule == "trusted_test"]
        self.assertEqual(trusted.check("logic/generated", words)[0], [])
        first, *rest = words["with_proofs"]
        self.assertEqual(trusted.check("logic/generated", words | {"with_proofs": rest})[0], [first + " imports Proofs/"])
        self.assertEqual(trusted.check("logic/generated", words | {"with_proofs": [first, *rest, "logic/specs/src/Lib.antt"]})[0], ["logic/specs/src/Lib.antt no longer imports Proofs/"])
        self.assertIn("logic/triples is below a trusted library", trusted.check("logic/generated", words | {"folders": [f for f in words["folders"] if f != "logic/triples"]})[0])

    def test_antts_numbers_for_memory(self):
        """Both systems' numbers are read, and this system's compiler refuses a wrong one."""
        import own_checks
        text = text_of(f"{ci_proofs.REPO}/{own_checks.RAW}")
        self.assertEqual(own_checks.numbers_of(text, "darwin"), {"MAP": 0x1042, "LARGE": None, "GIVE_BACK": 5})
        self.assertEqual(own_checks.numbers_of(text, "linux"), {"MAP": 0x4022, "LARGE": 14, "GIVE_BACK": 4})
        for name, old, new in (("nothing", "", ""), ("MAP", "0x1042", "0x4022"), ("MAP", "0x1042", "0x1041"), ("GIVE_BACK", "= 5;", "= 4;")) if sys.platform == "darwin" else (("nothing", "", ""), ("MAP", "0x4022", "0x1042"), ("GIVE_BACK", "= 4;", "= 5;")):
            with self.subTest(name + new), tempfile.TemporaryDirectory() as at:
                result = ci_proofs.Result("hardware", at)
                with contextlib.redirect_stdout(io.StringIO()) as said: own_checks.run_numbers(result, text.replace(old, new) if old else text)
                self.assertEqual(result.has["steps"], {own_checks.NUMBERS: "refused" if old else "accepted"}, said.getvalue())
        with self.assertRaises(ValueError): own_checks.as_c(text.replace("LARGE: Option<i32> = None", "LARGE: Option<i32> = Some(1)"), "darwin")
        with self.assertRaises(ValueError): own_checks.numbers_of(text.replace("pub const LARGE", "pub const HUGE"), "darwin")

    def test_the_tables_mounts_are_in_git_or_made_by_the_job(self):
        import own_checks
        prove = ci_proofs.load()
        with tempfile.TemporaryDirectory() as at:
            at = os.path.realpath(at)
            os.mkdir(at + "/git")
            its = subprocess.run(["git", "-C", ci_proofs.REPO, "archive", "HEAD", "rattle/logic", "rattle/antt", "antt", "rattle/third_party", "x86-model"], capture_output=True, check=True).stdout
            subprocess.run(["tar", "-x", "-C", at + "/git"], input=its, check=True)
            old, prove.REPO = prove.REPO, at + "/git"
            try: root = own_checks.lay_out_mac_tables(prove, at + "/made")
            finally: prove.REPO = old
            for folder in own_checks.MAC_TABLES: self.assertEqual(own_checks.missing_mounts(root, folder), [], folder)

    def test_the_originals_own_checks(self):
        import own_checks
        self.assertEqual(own_checks.counted("test result: ok. 3 passed; 0 failed; 1 ignored; 0 measured\nx\ntest result: FAILED. 2 passed; 1 failed; 0 ignored; 0"), ([5, 1, 1], 2))
        self.assertEqual(own_checks.counted("nothing"), ([0, 0, 0], 0))
        # A project file that lists an axiom which its build file doesn't allow, in a library below.
        with tempfile.TemporaryDirectory() as at:
            for name, text in ("a", '{"mounts": {"B": "../b"}, "axioms": ["Prim.Axiom.lem"]}'), ("b", '{"mounts": {"A": "../a"}, "axioms": ["B.any"]}'):
                os.mkdir(f"{at}/{name}"); put(f"{at}/{name}/antt-project.json", text)
            self.assertEqual(own_checks.axioms_of(at + "/a") - own_checks.AXIOMS, {"B.any"})
            put(at + "/b/antt-project.json", '{"\\u0061xioms": ["B.any"]}')
            with self.assertRaises(ValueError): own_checks.axioms_of(at + "/a")
        for folder, allowed in own_checks.libraries().items(): self.assertLessEqual(own_checks.axioms_of(f"{ci_proofs.REPO}/rattle/{folder}"), own_checks.AXIOMS | allowed, folder)
        # cargo's exit code isn't enough: a run with no test, or with one that failed, isn't accepted.
        with tempfile.TemporaryDirectory() as at:
            def its(text, code=0):
                result = ci_proofs.Result("antt-tests", at)
                with contextlib.redirect_stdout(io.StringIO()): own_checks.run_tests(result, [sys.executable, "-c", f"import sys; print({text!r}); sys.exit({code})"])
                return list(result.has["steps"].values())
            self.assertEqual(its("test result: ok. 3 passed; 0 failed; 1 ignored;"), ["accepted"])
            for text, code in ("", 0), ("test result: ok. 3 passed; 0 failed; 1 ignored;", 1), ("test result: FAILED. 3 passed; 1 failed; 1 ignored;", 0): self.assertEqual(its(text, code), ["refused"])

    def test_the_rules_of_a_build_file(self):
        import original
        with tempfile.TemporaryDirectory() as at, unittest.mock.patch.object(original, "ROOT", at):
            with open(at + "/BUILD.bazel", "w") as f:
                f.write('load("a", "b")\nsh_test(name = "short")\n[program_test(\n    name = "it_" + n,\n    proofs = [],\n) for n in "ab"]\nrattle_library(\n    name = "last",\n)\n')
            self.assertEqual({(rule, words["name"]) for rule, words in original.calls("BUILD.bazel")}, {("sh_test", "short"), ("program_test", "'it_' + n"), ("rattle_library", "last")})

    def test_preflight_reads_the_paths_of_the_ports_checks(self):
        import preflight
        lines = ["from pathlib import Path", "import os", "HERE = os.path.dirname(os.path.realpath(__file__))", "def main(folder):",
                 "    with open(HERE + '/own.txt') as f:", "        runtime = Path('../../../compiler/runtime')", "        code = (runtime/'encode.rt').read_text()",
                 "        more = (folder/'x.rt').read_text(), os.path.join(HERE, '..', f'{HERE}.tsv')", "    runtime = folder", "    return (runtime/'gone.rt').read_text()", "ROOT = os.path.normpath(HERE + '/../../..')", "text = open(ROOT + '/logic/gone.antt')"]
        script = preflight.PORT + "M7-any/check.py"
        with unittest.mock.patch.object(preflight, "text_of", lambda path: "\n".join(lines)): found = preflight.paths_in(script)
        self.assertLessEqual({(5, f"{preflight.ROOT}/{preflight.PORT}M7-any/own.txt"), (6, "../../../compiler/runtime"), (7, "../../../compiler/runtime/encode.rt")}, set(found))
        self.assertFalse([p for _, p in found if p.endswith("runtime/gone.rt")])
        with unittest.mock.patch.multiple(preflight, text_of=lambda path: "\n".join(lines), files=lambda: [script], faults=[], looked={}):
            preflight.of_port()
            self.assertEqual(preflight.faults, [f"{script}:6: there is no rattle/compiler/runtime", f"{script}:7: there is no rattle/compiler/runtime/encode.rt", f"{script}:12: there is no rattle/logic/gone.antt"])

    def test_recheck_lists_every_theorem(self):
        """`recheck` starts late, and stops before it reads any term if statements.tsv lacks one of prove.py's theorems."""
        ask = """import os, sys; sys.dont_write_bytecode = True; sys.argv = ["recheck.py", "/none", *sys.argv[1:]]
import recheck; print(*recheck.left_out([l.split("\\t")[0] for l in open(recheck.LIST) if not l.startswith("#")]), sep=", ")"""
        env = {**os.environ, "RATTLE": "/none", "ANTT": "/none", "PYTHONPATH": ci_proofs.ARM64}
        for of in ("", "performs", "quick"):  # a generator gets its list when someone has read its statements
            if of and not os.path.exists(f"{ci_proofs.ARM64}/{of}/statements.tsv"): continue
            words = [sys.executable, "-B", "-c", ask, *(["--of", of] if of else [])]
            said = subprocess.run(words, env=env, check=True, capture_output=True, text=True).stdout.strip()
            self.assertEqual(said, "", f"{of or 'the baseline'}'s statements.tsv lacks these")

    def test_every_crate_that_ships_with_a_theorem_is_in_a_part(self):
        """By the steps that the jobs of our rounds have, and not by the list that the part shared is made from."""
        ships = ci_proofs.shipped()
        theirs = [c for c in ships if c not in ci_proofs.without_theorem(ships)]
        steps = [s.split() for its in ci_proofs.expected(["arm64", "o3", "quick", "shared", "library"]).values() for s in its]
        proved = {s[1] for s in steps if s[-1] == "theorem"}
        nowhere = [c for c in theirs if c not in proved and c not in ci_proofs.said_unchecked()]
        self.assertEqual(nowhere, [])
        self.assertLessEqual({c for c in ships if ci_proofs.is_library(ships, c)}, set(ci_proofs.library_crates()))
        of_shared = {s[1] for job, its in ci_proofs.expected(["shared"]).items() if job != "x86-ground" for s in (it.split() for it in its)}
        self.assertFalse(of_shared & set(ci_proofs.said_unchecked()))
        self.assertLessEqual(of_shared, set(ships))

    def test_the_library_for_macos(self):
        """With a stand-in for mac-library.sh: a crate counts only with the mark of its proof."""
        with tempfile.TemporaryDirectory() as at:
            crates = ci_proofs.library_crates()
            self.assertLessEqual({"access", "alloc", "core", "global", "heap", "os", "std"}, set(crates))
            def ran(out, done, code):
                os.makedirs(out)
                words = ["sh", "-c", "".join(f"mkdir -p {out}/library/cache/crates/{c}-1; : > {out}/library/cache/crates/{c}-1/{c}.done; " for c in done) + f"exit {code}"]
                result = ci_proofs.Result("library", out)
                ci_proofs.run_library(result, out, words)
                return result.has["steps"]
            self.assertEqual(ran(at + "/all", crates, 0), {s: "accepted" for s in ci_proofs.steps_of("library")})
            self.assertEqual([s for s, r in ran(at + "/one", crates[1:], 1).items() if r != "accepted"], [ci_proofs.PROGRAM, f"library {crates[0]} theorem"])
            with self.assertRaises(SystemExit): ci_proofs.run_library(ci_proofs.Result("library", at + "/all"), at + "/all", ["true"])
        self.assertIn("std's own macOS layer isn't read", ci_proofs.told_library(["library"])[0])
        self.assertIn("weren't checked here", ci_proofs.told_library(["arm64"])[0])

    def test_which_rows_to_try(self):
        import rows_to_try as its
        source = 'A = "a.antt"\nWRONG = [\n    ("one", A, "x", "y", None),\n    ("two", "b", "x", "y", "c d"),\n]\n'
        rows, others = its.rows_of(source)
        self.assertEqual(sorted(rows), ["one", "two"])
        self.assertNotEqual(rows["one"], its.rows_of(source.replace("a.antt", "z.antt"))[0]["one"])  # a name that the row uses
        self.assertEqual(rows["two"], its.rows_of(source.replace('"x", "y", None', '"x", "z", None'))[0]["two"])
        lemma = "  pub f : A\n  f = g\n      h\n\n  pub i : B\n  i = f\n"
        self.assertEqual(its.lemma_at(lemma, "f"), "  pub f : A\n  f = g\n      h")
        self.assertNotEqual(its.lemma_at(lemma, "f"), its.lemma_at(lemma.replace("      h", "      j"), "f"))
        self.assertEqual(its.lemma_at(lemma, "f"), its.lemma_at(lemma.replace("i = f", "i = g"), "f"))
        with tempfile.TemporaryDirectory() as at:
            os.makedirs(at + "/all/result-x"); os.makedirs(at + "/logs"); put(at + "/all/result-x/x.json", '{"commit": "c"}')
            put(at + "/logs/o3-wrong-1.log", "refused by a contracts, at p/Q.antt:3: one\naccepted, as the control has to be: two\nFAILED: x\n")
            put(at + "/logs/quick-wrong-1.log", "refused in Q, at p/Q.antt:4: three\naccepted: four\n")
            self.assertEqual(its.said_last(at), ("c", {("o3", "one"): ("p/Q.antt", 3), ("o3", "two"): None, ("quick", "three"): ("p/Q.antt", 4), ("quick", "four"): None}))

    def test_ci_proofs(self):
        for bad in ("", "arm", "recheck", "all arm64"):
            with self.assertRaises(SystemExit): ci_proofs.asked(bad)
        self.assertEqual(ci_proofs.asked("all"), list(ci_proofs.PARTS))
        self.assertEqual(ci_proofs.asked("all x86-all"), [*ci_proofs.PARTS, "x86-all"])
        with tempfile.TemporaryDirectory() as at:
            put(at + "/old.py", "\ndef check(proof, crate, step):\n")
            for part, (_, *more) in list(ci_proofs.SCRIPTS.items()):
                for path in ("/none", at + "/old.py"):
                    with unittest.mock.patch.dict(ci_proofs.SCRIPTS, {part: (os.path.relpath(path, ci_proofs.ARM64), *more)}):
                        with self.assertRaisesRegex(SystemExit, f"no part {part}"): ci_proofs.asked("all " + part)
        # Two outputs of a job with one name would hide each other.
        names = [l.split("=")[0] for l in ci_proofs.fresh("plan", "x86-all").splitlines()]
        self.assertEqual(len(names), len(set(names)))
        said = " ".join(ci_proofs.not_here(["x86-all"]))
        self.assertNotIn("has no theorem", said)
        for words in ("std has unproved modules", "the compiler's own tests weren't checked here"): self.assertIn(words, said)


class TheoremsAndFollows(unittest.TestCase):
    def test_only_the_named_uses_pass(self):
        says = ci_proofs.load().names_follows
        its = "from Rattle.assembler.specs.Follows use "
        self.assertFalse(says(its + "Allows, Chip\n"))
        self.assertFalse(says(its + "Chip\n"))
        for line in (its + "Follows", "use Follows", its + "Allows", its + "Allows, Chip, Follows", its + "Chip, Allows", its + "Allows, Chip, HasCode",
                     "from Rattle.arm64_theory.specs.Lemmas.Follows use Allows, Chip", "  (follows : Follows chip)"):
            self.assertTrue(says(line + "\n"), line)


class Build(unittest.TestCase):
    def test_env_gets_its_options_before_its_variables(self):
        # After the first NAME=value, env takes an option for the program to run.
        text = text_of(f"{ci_proofs.HERE}/build.sh").replace("\\\n", " ")
        calls = [line.split() for line in text.splitlines() if line.split()[:1] == ["env"]]
        self.assertTrue(calls)
        for words in calls:
            given = False
            for word in words[1:]:
                if word == "cargo":
                    break
                given = given or "=" in word
                self.assertFalse(given and word.startswith("-"), " ".join(words))

# The tests that take minutes are started first, so that none of them is left to run alone at the end.
SLOW = ("test_o3_runs_what_its_script_runs", "test_the_jobs_run_what_check_sh_runs", "test_quick_runs_what_its_script_runs")


def every_test(tests):
    for it in tests: yield from every_test(it) if isinstance(it, unittest.TestSuite) else [it]


def side_by_side(at_once):
    """Each test in a process of its own, `at_once` at a time. What one says comes out in one piece, when it has ended."""
    names = [it.id().removeprefix("__main__.") for it in every_test(unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__]))]
    names.sort(key=lambda name: name.split(".")[-1] not in SLOW)
    def one(name):
        start = time.monotonic()
        r = subprocess.run([sys.executable, "-B", os.path.realpath(__file__), name], capture_output=True, text=True)
        return name, r, time.monotonic() - start
    start, failed, skipped = time.monotonic(), [], 0
    with concurrent.futures.ThreadPoolExecutor(at_once) as pool:
        for done in concurrent.futures.as_completed([pool.submit(one, name) for name in names]):
            name, r, took = done.result()
            # A test that did not run at all, or a process that died without a word, must not count as one that passed.
            ran = re.search(r"^Ran 1 test in ", r.stderr, re.M)
            how = "ok" if r.returncode == 0 and ran else "FAILED"
            if how == "FAILED": failed.append(name)
            elif more := re.search(r"^OK \(skipped=(\d+)\)", r.stderr, re.M): skipped += int(more[1]); how = "skipped"
            print(f"{how} {name} ({took:.0f} s)\n{r.stdout}" + (r.stderr if how == "FAILED" else ""), end="", flush=True)
    print(f"Ran {len(names)} tests in {time.monotonic() - start:.0f} s, {at_once} at a time; {skipped} skipped")
    if failed: sys.exit("".join(f"FAILED: {name}\n" for name in sorted(failed)) + f"{len(failed)} of {len(names)} tests failed")
    print("OK")


if __name__ == "__main__":
    if sys.argv[1:2] == ["play"]: play(*sys.argv[2:])
    elif sys.argv[1:]: unittest.main()
    # A Mac that is used for other things too gets two processes, and a runner all its processors.
    else: side_by_side(int(os.environ.get("TEST_JOBS") or (2 if sys.platform == "darwin" else os.cpu_count())))
