#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""own_checks.py: the original's own checks that are no steps of a proof, as two jobs of the part `x86`.

`x86-original` runs reference/check.sh, lemmas_test and trusted_test, and checks each AnTT library that no logic step reads, as bazel/check_antt.sh
does. `antt-tests` runs AnTT's own `cargo test` on Linux, where all of its tests can run. No step of the two is ever taken from an earlier run.
`hardware` also has two steps from here: AnTT gets its memory from the system by numbers of its own, and those for macOS are used only on a Mac."""
import json, os, re, shutil, sys, tempfile, time
import lemmas, one_step, original, trusted

RATTLE = lemmas.RATTLE
JOBS = ("x86-original", "antt-tests")
# What bazel/check_antt.sh lets every project file list.
AXIOMS = {"Prim.Axiom.lem", "Prim.Axiom.ac"}
# One rustc of antt-elab took 10 GB on a Mac, and the machine has 16. The other setting saves 8 GB of disk. A step gets no such variable from outside.
TESTS = ["env", "CARGO_BUILD_JOBS=1", "CARGO_INCREMENTAL=0", "cargo", "test", "--locked", "--workspace", "--no-fail-fast"]

# Where AnTT gets its memory from the system, with the numbers that it uses there. Its proof takes them on trust, and Miri doesn't look at them.
RAW = "antt/kernels/proved/store/src/raw.rs"
MEANT = {"darwin": {"MAP": "MAP_PRIVATE | MAP_ANON | MAP_NORESERVE", "LARGE": None, "GIVE_BACK": "MADV_FREE"},
         "linux": {"MAP": "MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE", "LARGE": "MADV_HUGEPAGE", "GIVE_BACK": "MADV_DONTNEED"}}
NUMBERS = "antt's numbers for memory are those of this system's sys/mman.h"
MEMORY = "antt's own tests of its memory pass on this Mac"
# One at a time: each heap reserves many GB of addresses, and side by side they went past our `ulimit -v` of 900 GB.
MEMORY_TESTS = ["env", "RUST_TEST_THREADS=1", "CARGO_INCREMENTAL=0", "cargo", "test", "--locked", "--package", "antt-proved-store", "--lib"]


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
    if job == "antt-tests": return ["antt's own tests: every program passed", NUMBERS]
    return ["original reference/check.sh", "original trusted_test", *(f"original lemmas_test on {it}" for it in ("x86-64", "arm64")), *(f"original library {it}" for it in libraries())]


# The crates of macOS's table of functions. Nothing of the compiler mounts them, so no step of a proof reads them.
MAC_TABLES = [f"logic/macos/{name}" for name in ("calls", "signatures", "system", "descriptors", "host")]


# That what crates assume of each call is what is proved of the table is a theorem there, in host/src/Agrees.antt.
def mac_steps(): return [f"macOS's table {folder}" for folder in MAC_TABLES]


def lay_out_mac_tables(prove, at):
    """The crates of the table and what they mount, in a folder of their own. The call table that they mount is not in git: it is made
    here from the commit's model of x86, as for the proofs, so it can't be an old one."""
    shutil.copytree(f"{prove.REPO}/rattle/logic", f"{at}/rattle/logic", symlinks=True)
    for folder in ("antt", "rattle/antt", "rattle/third_party"): os.symlink(f"{prove.REPO}/{folder}", f"{at}/{folder}")
    prove.call_table(at)
    return f"{at}/rattle"


def missing_mounts(root, folder):
    """What AnTT wouldn't find, of the crate and of all that it mounts: a source folder with no Lib.antt, and a link that ends
    nowhere. A project file that isn't there raises."""
    gone = []
    for at, its in projects(f"{root}/{folder}").items():
        src = os.path.normpath(os.path.join(os.path.dirname(at), its.get("src", "src")))
        if not os.path.isfile(f"{src}/Lib.antt"): gone.append(src)
        gone += [f"{d}/{n}" for d, _, names in os.walk(src) for n in names if not os.path.exists(f"{d}/{n}")]
    return sorted(gone)


def run_mac_tables(result, prove):
    antt, threads = os.environ["ANTT"], os.environ.get("THREADS", "4")
    with tempfile.TemporaryDirectory() as at:
        root = lay_out_mac_tables(prove, os.path.realpath(at))
        for folder in MAC_TABLES:
            name = f"macOS's table {folder}"
            if more := axioms_of(f"{root}/{folder}") - AXIOMS:
                print(f"{name}: a project file lists {', '.join(sorted(more))}"); result.step(name, "refused"); continue
            if gone := missing_mounts(root, folder):
                print(f"{name}: a library that it mounts has no Lib.antt: {', '.join(gone)}"); result.step(name, "refused"); continue
            run_antt(result, name, [antt, "check", "-j", threads, folder + "/src"], root, lambda text: re.search(r" \d+ declaration\(s\) admitted, 0 not\b", text))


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


def numbers_of(text, system):
    """The numbers in raw.rs for that system, by name. None is the one that it does without."""
    test = {"darwin": 'target_os = "macos"', "linux": 'not(target_os = "macos")'}[system]
    body, = re.findall(rf"^#\[cfg\({re.escape(test)}\)\]\nmod os \{{\n(.*?)^\}}$", text, re.M | re.S)
    found = {n: None if v == "None" else int(re.fullmatch(r"(?:Some\()?(\w+)\)?", v)[1], 0) for n, v in re.findall(r"^    pub const (\w+): [^=]+ = (.*);$", body, re.M)}
    if found.keys() != MEANT[system].keys(): raise ValueError(f"{RAW} has other numbers than we know: {', '.join(sorted(found))}")
    return found


def as_c(text, system):
    """A C file that this system's compiler accepts only if each number is the one that its name has in sys/mman.h."""
    ours = numbers_of(text, system)
    if wrong := [n for n in ours if (ours[n] is None) != (MEANT[system][n] is None)]: raise ValueError(f"{RAW}: {', '.join(wrong)} isn't what we know")
    same = [f'_Static_assert({v} == ({MEANT[system][n]}), "{n}");' for n, v in ours.items() if v is not None]
    return "\n".join(["#define _GNU_SOURCE", "#include <sys/mman.h>", *same, '_Static_assert(3 == (PROT_READ | PROT_WRITE), "read and write");', ""])


def run_numbers(result, text=None):
    if text is None:
        with open(f"{RATTLE}/../{RAW}") as f: text = f.read()
    with tempfile.TemporaryDirectory() as at:
        with open(at + "/numbers.c", "w") as f: f.write(as_c(text, sys.platform))
        run_antt(result, NUMBERS, ["cc", "-std=c11", "-fsyntax-only", at + "/numbers.c"], at)


def run_memory(result):
    """On a Mac. The numbers first: the tests also pass with some wrong ones, such as Linux's for giving memory back."""
    run_numbers(result)
    def see(text):
        (passed, failed, _), programs = counted(text)
        return programs == 1 and passed and not failed
    run_antt(result, MEMORY, MEMORY_TESTS, os.path.realpath(RATTLE + "/../antt"), see)


def told(results):
    """For the verdict: what AnTT's tests were, and what they leave out."""
    return [f"AnTT's own tests on Linux: {t['passed']} passed in {t['programs']} programs, {t['failed']} failed. {t['ignored']} are marked to be run by name, and **weren't run here**."
            for r in results if (t := r.get("tests"))]
