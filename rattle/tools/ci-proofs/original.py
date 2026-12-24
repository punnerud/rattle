#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""original.py: what the original project checks, and which of it we run. original.tsv has the list.

    original.py          fails if the build files and the list differ
    original.py list     prints each target that the build files have, with its kind

The original has no CI. It names its checks in rattle/README.md, in its build files and in a few scripts. Here each target of a kind that checks something is
found in the build files, each AnTT project by its file, and each script by its name. Every one has to fall under a row, the first that fits, and each row has to
have as many as it says. So a new target, a target that is gone and a kind of rule that nobody has looked at each make this fail. It doesn't see whether a
check passes. For the rows of our own parts it also compares the crates with those that ci_proofs.py plans."""
import ast, collections, fnmatch, functools, os, re, subprocess, sys
sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.realpath(__file__))
ROOT = os.path.realpath(HERE + "/../../..")
LIST = HERE + "/original.tsv"
# Our own folders, and code that others wrote.
NOT_ITS = ("rattle/third_party/", "rattle/compiler/backend/arm64/", "rattle/tools/arm64-port/", "rattle/tools/arm64-ladder/", "rattle/tests/rattle-mac/", "rattle/tools/x86-oracle/", "antt/", "x86-model/")
# Rules that check nothing by themselves. Any other kind has to be in the list. Building a crate proves it, and those count as `crate`.
PLAIN = {"alias", "all_sources", "bool_flag", "cargo_build_script", "cc_binary", "cc_library", "checked_logic", "choice", "config_setting", "constraint_value", "exports_files", "filegroup", "genrule", "int_flag",
         "label_flag", "limit", "load", "logic", "package", "platform", "printed_crate", "rattle_exports", "rattle_join", "rattle_logic", "rust_binary", "rust_library", "string_flag", "test_suite"}
CRATES = {"rattle_library", "rattle_binary"}
SCRIPTS = ("rattle/reference/check.sh", "rattle/bootstrap/recheck/recheck.sh", "x86-model/build_all.sh", "x86-model/x86-run/check.sh", "antt/Cargo.toml")


def git(*words): return subprocess.run(["git", "-C", ROOT, *words], capture_output=True, text=True, check=True).stdout


def libraries_read():
    """The folders of the AnTT libraries that a logic step reads, since the rules `logic` list them."""
    text = "".join(open(f"{ROOT}/rattle/{f}/BUILD.bazel").read() for f in ("bazel", "antt", "compiler"))
    return {label.split(":")[0] for label in re.findall(r'"//([^"]+)": "', text)}


@functools.cache
def calls(file):
    """Each rule of a build file, with its arguments as texts. A build file has Python's syntax. A rule in a loop is one here, however many targets
    it makes, and its name is then the expression."""
    text = lambda v: v.value if isinstance(v, ast.Constant) and isinstance(v.value, str) else ast.unparse(v)
    its = [n for n in ast.walk(ast.parse(open(f"{ROOT}/{file}").read())) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)]
    return [(n.func.id, words) for n in its if "name" in (words := {k.arg: text(k.value) for k in n.keywords})]


def targets():
    """Each (kind, label) of the original's that checks something."""
    found, read = [], libraries_read()
    for f in git("ls-files", "-z", "rattle/*BUILD.bazel").split("\0")[:-1]:
        if f.startswith(NOT_ITS): continue
        folder = os.path.relpath(os.path.dirname(f), "rattle")
        for rule, words in calls(f):
            if rule in PLAIN: continue
            name, kind = words["name"], "crate" if rule in CRATES else rule
            if kind == "antt_library" and folder in read: kind = "antt_library, read by a logic step"
            if kind == "crate" and not {"proofs", "specs", "unproved"} & set(words) and not any(os.path.isdir(f"{ROOT}/rattle/{folder}/{d}") for d in ("proofs", "specs")): continue
            found.append((kind, f"{folder}:{name}"))
    for f in git("ls-files", "-z", "rattle/bootstrap/*antt-project.json", "rattle/reference/antt-project.json", "rattle/reference/stage0/*antt-project.json").split("\0")[:-1]:
        found.append(("antt project", os.path.relpath(os.path.dirname(f), "rattle")))
    return found + [("script", s) for s in SCRIPTS if os.path.exists(f"{ROOT}/{s}")]


def rows():
    for n, line in enumerate(open(LIST).read().splitlines(), 1):
        if line and line[0] != "#":
            kind, where, count, state, why = line.split("\t")
            yield n, kind, where.split(), int(count), state, why


def compare():
    """What differs, a line for each."""
    its, wrong, by_row = list(rows()), [], collections.defaultdict(list)
    for kind, label in targets():
        n = next((n for n, k, where, *_ in its if k == kind and any(fnmatch.fnmatchcase(label, w) for w in where)), None)
        if n is None: wrong.append(f"{kind} {label} is in no row of original.tsv: run it, or write there that nothing does")
        else: by_row[n].append(label)
    for n, kind, where, count, state, _ in its:
        if len(by_row[n]) != count: wrong.append(f"original.tsv:{n}: {kind} {' '.join(where)} has {len(by_row[n])} now, and not {count}")
        if state.split(":")[0] not in ("part", "workflow", "hand", "open"): wrong.append(f"original.tsv:{n}: {state} is no state")
    # What the parts x86, x86-all and x86-tests prove, by the script itself.
    import ci_proofs
    ours = {f"{l.split(':')[0]}:{l.split(':')[1]}" for l in ci_proofs.theorem_tests()[0]} | set(ci_proofs.crates_of_tests())
    has = {crate_of(label) for n, kind, _, _, state, _ in its if kind == "theorem_test" and state.startswith("part:") for label in by_row[n]}
    if ours != has: wrong.append(f"the parts prove, and the list doesn't say so, or the other way round: {', '.join(sorted(ours ^ has))}")
    return wrong


def crate_of(label):
    folder, name = label.split(":", 1)
    crate = next(words["crate"] for rule, words in calls(f"rattle/{folder}/BUILD.bazel") if (rule, words["name"]) == ("theorem_test", name))
    return re.sub("^:", folder + ":", crate).removeprefix("//")


if __name__ == "__main__":
    if sys.argv[1:] == ["list"]: print("\n".join("\t".join(t) for t in targets()))
    elif sys.argv[1:]: sys.exit(__doc__)
    elif found := compare(): sys.exit("\n".join(found))
    else: print("original.tsv names all that the original checks")
