#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""check.py: checks this crate's files with $ANTT alone, sees wrong variants refused, and runs litmus.c on this Mac.

../../prove.py proves the crate. This shows that its rules are needed: each variant breaks one rule or one statement,
and has to be refused in the declaration that is named beside it."""
import json, os, re, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.realpath(__file__))
CRATE, CACHE = os.path.dirname(HERE), os.path.realpath(HERE + "/../../../abi/tables/cache")
ORDER, FIXED, GRAPH, SHARED, TABLES, SEQUENCE, EXAMPLE = "Order", "Fixed", "Graph", "Shared", "Tables", "Sequence", "Example"

WRONG = [  # what breaks, the file, the old text, the new, and who has to refuse it
    ("a load after a swap isn't ordered after its store", GRAPH, "after_swap : {r w y : ℕ} → Pair r w → Before w y → Accesses y → Ob w y",
     "after_swap : {r w y : ℕ} → Pair r w → Before w y → Accesses y → Ob r y", "reads_after"),
    ("a swap may read its own store", GRAPH, "g.slot r ≤ g.slot w → ⊥", "g.slot r < g.slot w → ⊥", "reads_after"),
    ("a missed store of another thread says nothing", GRAPH, "missed : {r w : ℕ} → Misses r w → Apart r w → Ob r w",
     "missed : {r w : ℕ} → Misses r w → Apart r w → Ob w r", "misses_before"),
    ("a store may land inside a swap", GRAPH, "Overwrites own w → Apart r own) → ⊥", "Overwrites own w → Apart r own) → Ob r v", "acts_at_once"),
    ("a thread may miss its own store", GRAPH, "not_missed : (w r : ℕ) → Before w r → Misses r w → ⊥",
     "not_missed : (w r : ℕ) → Before w r → Misses r w → Ob w r", "misses_before"),
    ("a plain store may write the word", ORDER, "⊎ (g.kind w ≡ swap_store)\n", "⊎ Stores g w\n", "stores_in_order"),
    ("the word needn't be fixed", FIXED, "          → cache.is_fixed (states.tables (suc (at.place known))) address ≡ true\n", "          → true ≡ true\n", "sees_fixed"),
    ("the load is only later in its thread", FIXED, "          → Ob g known q\n", "          → (g.thread known ≡ g.thread q) × g.slot known < g.slot q\n", "sees_fixed"),
    ("a swap that stores sees its own store", FIXED, "(states.tables (at.place w)) address\n      swaps_state r w", "(states.tables (suc (at.place w))) address\n      swaps_state r w", "swaps_state"),
    ("a swap may change other words", SEQUENCE, "        → cache.bytes after address ≡ cache.bytes before address\n", "        → cache.bytes after address ≡ cache.bytes after address\n", "with_swap"),
    ("an exchange stores another value", TABLES, "≡ cond (eqb other (g.location store)) (g.value store)", "≡ cond (eqb other (g.location store)) (g.version store)", "changes_by_exchange"),
    ("the good run's LDAR may be an LDR", EXAMPLE, "shares acquire_load 0", "shares plain_load 0", "never_stale"),
    ("a run without LDAR can't go wrong because its loads are in order", EXAMPLE, "early = row 0 1 3 4 5 6 7 2", "early = row 0 1 2 3 4 5 6 7", "stale_without_order"),
]


def project(root):
    """The crate's files under the names that the compiler gives them, with the logic that they use."""
    config = json.load(open(CACHE + "/antt-project.json"))
    mounts = {k: os.path.realpath(f"{CACHE}/{v}") for k, v in config["mounts"].items()}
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
            refused = [n for l in errors for n in re.findall(r"in `(\w+)`", l)]
            if any(": Scope: " in l or ": Parse: " in l for l in errors): sys.exit(f"this variant doesn't even read: {what}\n{said[:1500]}")
            if not code or where not in refused: sys.exit(f"NOT REFUSED in {where}: {what}\nrefused in {refused}\n{said[:2000]}")
            print(f"refused in {where}: {what}")
        if sys.platform == "darwin":
            subprocess.run(["clang", "-O2", "-march=armv8.1-a", "-o", root + "/litmus", HERE + "/litmus.c"], check=True)
            if subprocess.run([root + "/litmus"], timeout=300).returncode: sys.exit("the litmus tests found a surprise")


main()
