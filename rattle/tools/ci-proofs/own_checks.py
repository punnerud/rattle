#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""own_checks.py: the original's own checks that are no steps of a proof, as two jobs of the part `x86`.

`x86-original` runs reference/check.sh, lemmas_test and trusted_test, and checks each AnTT library that no logic step reads, as bazel/check_antt.sh
does. `antt-tests` runs AnTT's own `cargo test` on Linux, where all of its tests can run. No step of the two is ever taken from an earlier run."""
import json, os, re, sys, tempfile, time
import lemmas, one_step, original, trusted

RATTLE = lemmas.RATTLE
JOBS = ("x86-original", "antt-tests")
# What bazel/check_antt.sh lets every project file list.
AXIOMS = {"Prim.Axiom.lem", "Prim.Axiom.ac"}
# One rustc of antt-elab took 10 GB on a Mac, and the machine has 16. The other setting saves 8 GB of disk. A step gets no such variable from outside.
TESTS = ["env", "CARGO_BUILD_JOBS=1", "CARGO_INCREMENTAL=0", "cargo", "test", "--locked", "--workspace", "--no-fail-fast"]


def libraries():
    """Each AnTT library that no logic step reads, with the axioms that its build file allows it."""
    found = {}
    for kind, label in original.targets():
        if kind != "antt_library": continue
        folder, name = label.split(":")
        words, = [w for rule, w in trusted.rules(folder) if rule == "antt_library" and w["name"] == name]
        found[folder] = set(words.get("axioms", ()))
    return found


def steps(job):
    if job == "antt-tests": return ["antt's own tests: every program passed"]
    return ["original reference/check.sh", "original trusted_test", *(f"original lemmas_test on {it}" for it in ("x86-64", "arm64")), *(f"original library {it}" for it in libraries())]


def projects(folder, found=None):
    """The project file of the library and of each that it mounts, all the way down, by its real path."""
    found = {} if found is None else found
    at = os.path.realpath(f"{folder}/antt-project.json")
    if at not in found:
        with open(at) as f: text = f.read()
        # As in bazel/check_antt.sh: a backslash could spell the key another way.
        if "\\" in text: raise ValueError(f"{at} has a backslash")
        found[at] = json.loads(text)
        for mount in found[at].get("mounts", {}).values(): projects(os.path.join(os.path.dirname(at), mount), found)
    return found


def axioms_of(folder):
    """Those that its project file or one below it lists. AnTT accepts whichever they are."""
    return {a for its in projects(folder).values() for a in its.get("axioms", ())}


def run_antt(result, name, words, cwd, see=None):
    """Runs one command with what it leaves in a cache of its own. Its text is printed, and is given to `see`."""
    with tempfile.TemporaryDirectory() as cache:
        os.environ["ANTT_CACHE_DIR"] = cache
        start = time.time()
        code, text, usage = one_step.run(words, cwd)
        result.command(name, code, time.time() - start, usage)
    print(f"{name}: exit {code}\n{text[-20000:]}", flush=True)
    result.step(name, "accepted" if one_step.accepted(code) and (see is None or see(text)) else "refused")


def run_original(result):
    antt, threads = os.environ["ANTT"], os.environ.get("THREADS", "4")
    run_antt(result, "original reference/check.sh", ["bash", RATTLE + "/reference/check.sh"], RATTLE)
    run_antt(result, "original trusted_test", [sys.executable, "-B", trusted.__file__], RATTLE, lambda text: re.search(r"^logic/generated:trusted_test: [1-9]\d* files read, 0 faults$", text, re.M))
    for arm64 in (False, True):
        code, said = lemmas.check(arm64, True)
        name = f"original lemmas_test on {'arm64' if arm64 else 'x86-64'}"
        print(f"{name}: exit {code}\n{said}", flush=True)
        result.step(name, "refused" if code else "accepted")
    for folder, allowed in libraries().items():
        name = f"original library {folder}"
        if more := axioms_of(f"{RATTLE}/{folder}") - AXIOMS - allowed:
            print(f"{name}: a project file lists {', '.join(sorted(more))}, which its build file doesn't allow"); result.step(name, "refused"); continue
        run_antt(result, name, [antt, "check", "-j", threads, folder + "/src"], RATTLE, lambda text: re.search(r" [1-9]\d* declaration\(s\) admitted, 0 not\b", text))


def counted(text):
    """What cargo says of each test program: passed, failed, ignored. And how many programs there are."""
    its = [tuple(map(int, m)) for m in re.findall(r"^test result: \w+\. (\d+) passed; (\d+) failed; (\d+) ignored;", text, re.M)]
    return [sum(column) for column in zip(*its)] or [0, 0, 0], len(its)


def run_tests(result, words=TESTS):
    """AnTT's tests as cargo runs them, so without those marked `#[ignore]`. The result has the counts, and the verdict says them."""
    def see(text):
        (passed, failed, ignored), programs = counted(text)
        result.has["tests"] = {"programs": programs, "passed": passed, "failed": failed, "ignored": ignored}
        return programs and passed and not failed
    run_antt(result, steps("antt-tests")[0], words, os.path.realpath(RATTLE + "/../antt"), see)


def told(results):
    """For the verdict: what AnTT's tests were, and what they leave out."""
    return [f"AnTT's own tests on Linux: {t['passed']} passed in {t['programs']} programs, {t['failed']} failed. {t['ignored']} are marked to be run by name, and **weren't run here**."
            for r in results if (t := r.get("tests"))]
