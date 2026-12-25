#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""lemmas.py [all] [arm64]: compiler/lemmas_test.sh, as it is, on the compiler for x86-64 and on the one for ARM64.

That test fails if a clause or a spec names a module of a crate's lemmas/, which a reader of the specs may skip. It finds the crates by their
build files, so it needs a tree with each crate once. For x86-64 that is the original's folders, without ours. For ARM64 it is those with the files of
over/ in their place, and with our crates. The test passes over a crate whose build file has no name, without a word. So such a crate of ours gets the name
that our scripts have for it, a name that differs from theirs is a fault, and so is any folder with src/ and lemmas/ that has no name in the end.
It stops at the first thing that it refuses. With `all`, a copy of it goes on and prints the rest too. With `arm64`, only the compiler for ARM64 is tested. It needs bash 4.4 or newer, and GNU's sed, find and grep."""
import os, re, shutil, subprocess, sys, tempfile
sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.realpath(__file__))
RATTLE = os.path.realpath(HERE + "/../..")
OURS = "compiler/backend/arm64/"
NOT_CRATES = ("tools/arm64-port/", "tools/arm64-ladder/", "tools/x86-oracle/", "tools/ci-proofs/")


class Fault(Exception): pass


def names():
    """The name of each crate of ours, by its folder, from the three scripts."""
    import ci_proofs
    its = ci_proofs.load_script("quick").prove.CRATES  # it loads the baseline's and O3's too
    return {it[0].rstrip("/"): name for name, it in its.items() if it[0].startswith(OURS)}


def name_in(build):
    """As the test reads it."""
    if not os.path.exists(build): return None
    with open(build) as f: found = re.search(r'^    name = "(\w+)",', f.read(), re.M)
    return found and found[1]


def lay_out(tree, arm64):
    """The compiler and the tools as links to the files, each at its own path."""
    said = subprocess.run(["git", "-C", RATTLE, "ls-files", "-z", "compiler", "tools"], capture_output=True, text=True, check=True).stdout
    files = [f for f in said.split("\0")[:-1] if not f.startswith(NOT_CRATES)]
    at = {f: f for f in files if not f.startswith(OURS)}
    if arm64:
        over = OURS + "over/"
        with open(f"{RATTLE}/{over}absent") as f: absent = f.read().split()
        for f in absent: del at[f]
        at |= {f: f for f in files if f.startswith(OURS) and not f.startswith(over)}
        at |= {f.removeprefix(over): f for f in files if f.startswith(over + "compiler/")}
    for to, f in at.items():
        os.makedirs(os.path.dirname(f"{tree}/{to}"), exist_ok=True)
        os.symlink(f"{RATTLE}/{f}", f"{tree}/{to}")
    for folder, name in names().items() if arm64 else ():
        build = f"{tree}/{folder}/BUILD.bazel"
        if (its := name_in(build)) == name: continue
        if its: raise Fault(f"{folder}/BUILD.bazel says {its}, and our scripts say {name}")
        if os.path.lexists(build): os.remove(build)
        os.makedirs(os.path.dirname(build), exist_ok=True)
        with open(build, "w") as f: f.write(f'    name = "{name}",\n')
    unseen = [os.path.relpath(at, tree) for at, folders, _ in os.walk(tree) if {"src", "lemmas"} <= set(folders) and not name_in(at + "/BUILD.bazel")]
    if unseen: raise Fault("the test would pass over these, as their build files have no name: " + ", ".join(sorted(unseen)))


def check(arm64, whole=False):
    """The exit code of the test, and what it printed."""
    with tempfile.TemporaryDirectory() as tree:
        try: lay_out(tree, arm64)
        except Fault as e: return 1, f"{e}\n"
        test = f"{RATTLE}/compiler/lemmas_test.sh"
        if whole:
            with open(test) as f: text = f.read().replace("exit 1; }", "bad=1; }") + '[ -z "${bad:-}" ]\n'
            test = tree + "/lemmas_test.sh"
            with open(test, "w") as f: f.write(text)
        its = subprocess.run(["bash", test], cwd=tree, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        return its.returncode, its.stdout


if __name__ == "__main__":
    words = sys.argv[1:]
    if set(words) - {"all", "arm64"}: sys.exit(__doc__)
    bad = 0
    for arm64 in (True,) if "arm64" in words else (False, True):
        code, said = check(arm64, "all" in words)
        print(f"== lemmas_test on {'arm64' if arm64 else 'x86-64'}: exit {code}\n{said}", end="")
        bad |= code != 0
    sys.exit(bad)
