#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""trusted.py: what the rule trusted_test of bazel/trusted.bzl checks, without Bazel.

It keeps the logic's trusted definitions apart from its lemmas: it fails if a trusted library depends on a library of lemmas, if a file of one names a module
of Proofs/ and isn't listed for that, if a listed one no longer does, or if a file exports one. The lists are those of the build file, and the
way to read a file is the rule's own text, which runs in sh. It needs GNU's sed and grep."""
import ast, os, re, subprocess, sys
sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.realpath(__file__))
RATTLE = os.path.realpath(HERE + "/../..")


def rules(folder):
    """Each rule of the folder's build file with its arguments, but for those that aren't plain texts and lists."""
    with open(f"{RATTLE}/{folder}/BUILD.bazel") as f: tree = ast.parse(f.read())
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name):
            words = {}
            for k in n.keywords:
                try: words[k.arg] = ast.literal_eval(k.value)
                except ValueError: pass
            yield n.func.id, words


def below(folder, name, found):
    """The library and all below it, by folder. AnTT's own have their folder in antt/."""
    # The model's table of calls is built by a repository rule, which gives it this folder and no dependency
    # (`call_table.bzl`). What is here is an alias of it.
    if ("alias", {"name": name, "actual": "@call_table//:table"}) in ((rule, {k: words.get(k) for k in ("name", "actual")}) for rule, words in rules(folder)):
        found[folder] = "antt_library"
        return
    its = next(((rule, words) for rule, words in rules(folder) if rule in ("antt_library", "antt_own_library") and words.get("name") == name), None)
    # The call table is made from the model of x86, which isn't in this repository (model.lock pins it). Bazel's rule reads
    # its files; this can only count its folder.
    if its is None and any(rule == "alias" and words.get("name") == name and words.get("actual", "").startswith("@call_table//") for rule, words in rules(folder)):
        found[folder] = "alias"
        return
    if its is None: raise SystemExit(f"{folder}:{name} is no library that this can read")
    at = f"{folder}/{its[1]['folder']}" if its[0] == "antt_own_library" else its[1].get("folder", folder)
    if at in found: return
    found[at] = its[0]
    for dep in its[1].get("deps", []):
        where, _, its_name = dep.removeprefix("//").partition(":")
        below(where if dep.startswith("//") else folder, its_name or where.split("/")[-1], found)


def check(folder, words):
    """What is wrong, a line for each, and how many files were read."""
    found = {}
    below(folder, words["library"].removeprefix(":"), found)
    wrong = [f"{f} is below a trusted library" for f in found
             if f.endswith("/tests") or not (f in words["folders"] or any((f + "/").startswith(b + "/") for b in words["below"]))]
    with open(RATTLE + "/bazel/trusted.bzl") as f: code = ast.literal_eval(re.search(r'^_CODE = ("""(?s:.*?)""")', f.read(), re.M)[1])
    read = [f for lib in words["folders"] if lib in found for f in subprocess.run(["git", "-C", RATTLE, "ls-files", lib + "/src/*.antt"], capture_output=True, text=True, check=True).stdout.split()
            if "/src/Proofs" not in f]
    said = subprocess.run(["bash", "-c", code + '''
for f; do
    code "$f" | grep -qE "$name" && echo "names $f"
    code "$f" | grep -E 'pub[[:blank:]]+(use|from)[[:blank:]]' | grep -qE "$name" && echo "exports $f"
done; echo done''', "sh", *read], cwd=RATTLE, capture_output=True, text=True)
    lines = said.stdout.split("\n")
    if said.stderr or lines[-2:] != ["done", ""]: raise SystemExit("the files couldn't be read: " + said.stderr[:500])
    names = {l.split()[1] for l in lines if l.startswith("names ")}
    listed = set(words["with_proofs"])
    wrong += [f"{f} imports Proofs/" for f in sorted(names - listed)] + [f"{f} no longer imports Proofs/" for f in sorted(listed - names)]
    return wrong + [l.split()[1] + " exports Proofs/" for l in lines if l.startswith("exports ")], len(read)


if __name__ == "__main__":
    files = subprocess.run(["git", "-C", RATTLE, "grep", "-l", "^trusted_test(", "--", "*BUILD.bazel"], capture_output=True, text=True, check=True).stdout.split()
    if not files: sys.exit("no build file has a trusted_test")
    bad = False
    for f in files:
        for rule, words in rules(os.path.dirname(f)):
            if rule != "trusted_test": continue
            wrong, count = check(os.path.dirname(f), words)
            print("\n".join(wrong + [f"{os.path.dirname(f)}:{words['name']}: {count} files read, {len(wrong)} faults"]))
            bad |= bool(wrong) or not count
    sys.exit(bad)
