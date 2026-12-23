#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Tests rattle-store.py with a stand-in for the compiler that counts its runs. Each change to an input must run it again."""
import fcntl, glob, os, shutil, sqlite3, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.realpath(__file__))
FAKE = '''#!/usr/bin/env python3
import os, sys
open(os.environ["COUNT"], "a").write("x")
a = sys.argv[1:]
out = a[a.index("--output") + 1]
if os.environ.get("SLOW"):
    import time; open(os.environ["SLOW"], "a").write(" "); 
if os.environ.get("CHANGE"):
    how, path = os.environ["CHANGE"].split(" ", 1); was = os.stat(path)
    if how == "in-place": f = open(path, "r+"); f.write("Z"); f.close()
    if how == "another-file": open(path + ".new", "w").write("Z" * was.st_size); os.rename(path + ".new", path)
    if how == "another-link": os.symlink(os.path.realpath(path) + ".b", path + ".new"); os.rename(path + ".new", path)
    if how == "one-more": open(os.path.dirname(path) + "/more.antt", "w").write("more")
    if how == "gone": os.remove(path)
    if how in ("in-place", "another-file"): os.utime(path, ns=(was.st_atime_ns, was.st_mtime_ns))
if not os.environ.get("QUIET"): print("said", a[0]); print("warned", file=sys.stderr)
if os.environ.get("REFUSE"): sys.exit(3)
if a[0] == "logic": os.makedirs(out, exist_ok=True); open(out + "/made", "a").write("made"); sys.exit(0)
open(out, "w").write(repr([w for w in a if not w.startswith("/")]))
if os.environ.get("OTHER"): open(out, "a").write("other")
open(out + ".below", "w").write("below")
os.makedirs(out + ".cache", exist_ok=True); open(out + ".cache/m", "w").write("cache")
'''


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w").write(text)
    os.utime(path, (time.time() - 100 - len(text), time.time() - 100))


def lay(root):
    write(root + "/lib/a/src/lib.rt", "mod m;\n"); write(root + "/lib/a/src/m.rt", "fn f() {}\n")
    write(root + "/lib/a/specs/Lib.antt", "pub mod specs\n"); write(root + "/logic/X/src/A.antt", "a\n")
    write(root + "/logic/X/src/B.antt", "b\n")
    write(root + "/out/hashes", "h\n"); write(root + "/out/logic/A.oantt", "o\n"); write(root + "/out/core.interface", "i\n")
    write(root + "/out/core.contracts", "c\n"); write(root + "/out/core.contracts.below", "b\n")
    write(root + "/out/core.contracts.cache/x", "only saves time\n")


def main():
    work = os.path.realpath(tempfile.mkdtemp()); fails = []
    real, count, store = work + "/rattle", work + "/count", work + "/store"
    write(real, FAKE); os.chmod(real, 0o755); open(count, "w")
    env = {**os.environ, "RATTLE_REAL": real, "RATTLE_STORE": store, "COUNT": count}

    def words(root, step="contracts", **more):
        o = root + "/out/"
        w = [step, "--target", more.get("target", "x86_64-linux"), "--library-crates", "core", "--crate-name", more.get("name", "a"),
             "--output", o + "a.contracts", "--threads", more.get("threads", "1"), "--checked-logic", o + "logic",
             "--logic-hashes", o + "hashes", "--logic", "X=logic/X/src", "--interface", o + "core.interface",
             "--contracts", o + "core.contracts", "--antt", "Lib.antt=lib/a/specs/Lib.antt", "--untracked"]
        return w + more.get("extra", []) + [more.get("root", "lib/a/src/lib.rt")]

    def runs(root, more_env={}, **more):
        before = os.path.getsize(count)
        r = subprocess.run([sys.executable, HERE + "/rattle-store.py", *words(root, **more)], cwd=root,
                           env={**env, **more_env}, capture_output=True, text=True)
        return os.path.getsize(count) - before, r

    def expect(what, got, wanted):
        print(("ok    " if got == wanted else "WRONG ") + what)
        if got != wanted: print("      got", got); fails.append(what)

    one, two = work + "/one", work + "/two"
    lay(one); lay(two)
    n, r = runs(one); expect("the first time it runs", (n, r.returncode), (1, 0))
    made = open(one + "/out/a.contracts").read()
    for f in glob.glob(one + "/out/a.contracts*"): shutil.rmtree(f) if os.path.isdir(f) else os.remove(f)
    n, r = runs(one)
    expect("the second time it doesn't", (n, r.returncode, r.stdout, r.stderr), (0, 0, "said contracts\n", "warned\n"))
    expect("and the outputs are the same", (open(one + "/out/a.contracts").read(), os.path.exists(one + "/out/a.contracts.below"),
                                            os.path.exists(one + "/out/a.contracts.cache")), (made, True, False))
    expect("another folder with the same contents doesn't", runs(two)[0], 0)
    expect("another number of threads doesn't", runs(two, threads="4")[0], 0)
    write(two + "/out/core.contracts.cache/x", "changed"); expect("the prover's own cache doesn't", runs(two)[0], 0)

    # Each of these has to run the compiler, and with the old contents back it must not.
    for what, file, text in [
        ("the root", "lib/a/src/lib.rt", "mod m; \n"), ("a module of the crate", "lib/a/src/m.rt", "fn g() {}\n"),
        ("another file beside the sources", "lib/a/src/data.txt", "new\n"), ("a specification", "lib/a/specs/Lib.antt", "pub mod other\n"),
        ("a file of the logic", "logic/X/src/A.antt", "c\n"), ("a new file of the logic", "logic/X/src/C.antt", "c\n"),
        ("the checked logic", "out/logic/A.oantt", "p\n"), ("the list of hashes", "out/hashes", "g\n"),
        ("an interface", "out/core.interface", "j\n"), ("contracts below", "out/core.contracts", "d\n"),
        ("what is beside those contracts", "out/core.contracts.below", "d\n"),
        ("something new beside them", "out/core.contracts.records", "r\n"),
    ]:
        path = f"{two}/{file}"
        old = open(path).read() if os.path.exists(path) else None
        write(path, text); expect("runs again after a change to " + what, runs(two)[0], 1)
        write(path, old) if old is not None else os.remove(path)
        expect("  and not once it's back", runs(two)[0], 0)
    os.remove(two + "/logic/X/src/B.antt"); expect("runs again without a file of the logic", runs(two)[0], 1); write(two + "/logic/X/src/B.antt", "b\n")
    expect("runs again for another step", runs(two, step="theorem")[0], 1)
    expect("runs again for another target", runs(two, target="aarch64-macos")[0], 1)
    expect("runs again for another crate name", runs(two, name="b")[0], 1)
    expect("runs again with --trial", runs(two, extra=["--trial"])[0], 1)
    expect("runs again for an axiom", runs(two, extra=["--axiom", "M.x"])[0], 1)
    expect("runs again for a variable of the compiler", runs(two, {"RATTLE_X": "1"})[0], 1)
    write(real, FAKE + "# another compiler\n"); os.chmod(real, 0o755)
    expect("runs again for another compiler", runs(two)[0], 1)
    write(real, FAKE); os.chmod(real, 0o755)

    # What it can't be sure of isn't stored.
    for i in range(2): expect(f"an unknown option always runs ({i})", runs(two, extra=["--strange"])[0], 1)
    write(two + "/lib/a/src/m.rt", 'const X: &str = include_str!("../../b/x");\n')
    for i in range(2): expect(f"a crate that reads outside itself always runs ({i})", runs(two)[0], 1)
    write(two + "/lib/a/src/m.rt", "fn f() {}\n")
    for i in range(2):
        n, r = runs(two, {"REFUSE": "1"}, name="c")
        expect(f"a refusal is never stored ({i})", (n, r.returncode, r.stdout), (1, 3, "said contracts\n"))
    for i in range(2):
        expect(f"nor a result whose input changed as it ran ({i})", runs(two, {"SLOW": two + "/lib/a/src/m.rt"}, name="d")[0], 1)
    write(two + "/lib/a/src/m.rt", "fn f() {}\n")

    # Each kind of input, changed as the step runs. The time and the size stay what they were.
    three = work + "/three"
    def changes(how, path, count=1):
        shutil.rmtree(three, ignore_errors=True); lay(three)
        os.remove(three + "/logic/X/src/B.antt"); write(work + "/B.b", "b\n"); write(work + "/B", "a\n"); os.symlink(work + "/B", three + "/logic/X/src/B.antt")
        n = runs(three, {"CHANGE": f"{how} {path}"}, name="z")[0]
        kind = open(store + "/log.tsv").read().split("\n")[-2].split("\t")[1]
        expect(f"{how}: {os.path.relpath(path, work)}", (n, kind), (1, "changed"))
    changed = ["lib/a/src/m.rt", "lib/a/specs/Lib.antt", "logic/X/src/A.antt", "out/hashes", "out/logic/A.oantt", "out/core.interface", "out/core.contracts",
               "out/core.contracts.below"]
    for f in changed:
        for how in ("in-place", "another-file"): changes(how, f"{three}/{f}")
    for f in ("lib/a/src/m.rt", "logic/X/src/A.antt", "out/logic/A.oantt"): changes("one-more", f"{three}/{f}"); changes("gone", f"{three}/{f}")
    changes("in-place", work + "/B"); changes("another-link", three + "/logic/X/src/B.antt")
    shutil.rmtree(three); lay(three); os.remove(three + "/logic/X/src/B.antt"); os.symlink(work + "/B", three + "/logic/X/src/B.antt")

    # What was there before a step.
    def logic(before):
        shutil.rmtree(two + "/out/new", ignore_errors=True)
        if before is not None: write(two + "/out/new/below", before)
        was = os.path.getsize(count)
        subprocess.run([sys.executable, HERE + "/rattle-store.py", "logic", "--crate-name", "x", "--output", two + "/out/new",
                        "--logic-hashes", two + "/out/hashes", "--logic", "X=logic/X/src"], cwd=two, env=env, capture_output=True)
        return os.path.getsize(count) - was
    for what, before in [("an empty folder", None), ("a lower layer", "one"), ("another lower layer", "two")]:
        expect("the logic runs over " + what, logic(before), 1); expect("  and not again", logic(before), 0)
    expect("  and the lower layer is in the result", sorted(os.listdir(two + "/out/new")), ["below", "made"])
    for i in range(2):
        write(two + "/out/a.contracts.cache/x", "from before")
        expect(f"a step over an old cache of the prover isn't stored ({i})", runs(two, name="e")[0], 1)
    shutil.rmtree(two + "/out/a.contracts.cache")
    expect("  so it runs without one too", runs(two, name="e")[0], 1); expect("  and that is stored", runs(two, name="e")[0], 0)

    # Another run has a lock and doesn't give it back.
    runs(two); short = {"RATTLE_STORE_WAIT": "0.5"}
    def held(**more):
        start = time.time(); n, r = runs(two, {**short, **more})
        return n, r.returncode, open(two + "/out/a.contracts").read() == made, time.time() - start < 20
    said = lambda: open(store + "/log.tsv").read().split("\n")[-2].split("\t")
    with open(store + "/lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        expect("a held lock: the step runs without the store", held(), (1, 0, True, True))
        expect("  and the log says so", (said()[1], said()[6].endswith("ran without the store")), ("no-lock", True))
        expect("  and a refusal stays one", held(REFUSE="1")[:2], (1, 3))
    expect("  the setting isn't in the key", held(), (0, 0, True, True))
    other = sqlite3.connect(store + "/files.db", isolation_level=None); other.execute("begin immediate")
    time.sleep(2.1); os.utime(two + "/lib/a/src/m.rt")  # so there is a hash to write
    expect("a held database: the result is still found", held(), (0, 0, True, True))
    other.execute("rollback"); other.close()

    # A step that is run although it's in the store.
    def compared(**more):
        n = runs(two, {"RATTLE_STORE_COMPARE": "1", **more})[0]
        return n, open(store + "/log.tsv").read().split("\n")[-2].split("\t")[1::5]
    expect("a comparison runs it, and finds the same", compared(), (1, ["compared", "same, 2 outputs"]))
    expect("  and tells of a refusal", compared(REFUSE="1"), (1, ["compared", "DIFFERS: refused now"]))
    expect("  and of another output", compared(OTHER="1"), (1, ["compared", "DIFFERS: --output"]))
    expect("  and the store keeps what it had", (runs(two)[0], open(two + "/out/a.contracts").read()), (0, made))

    # Comments in lemmas, which no output depends on. A step that said something named lines, so it runs again.
    def proof(text, quiet="1", name="Lemmas/M.antt"):
        write(two + "/lib/a/lemmas/M.antt", text); shutil.rmtree(two + "/out/a.contracts.cache", ignore_errors=True)
        return runs(two, {"QUIET": quiet}, name="q", extra=["--antt", name + "=lib/a/lemmas/M.antt"])[0]
    def exact(text):
        write(two + "/lib/a/lemmas/M.antt", text); shutil.rmtree(two + "/out/a.contracts.cache", ignore_errors=True)
        before = os.path.getsize(count)
        w = [x for x in words(two, name="q", extra=["--antt", "Lemmas/M.antt=lib/a/lemmas/M.antt"]) if x != "--untracked"]
        subprocess.run([sys.executable, HERE + "/rattle-store.py", *w], cwd=two, env={**env, "QUIET": "1"}, capture_output=True)
        return os.path.getsize(count) - before
    expect("a file of lemmas", proof("pub a : b\n  c = d -- e\n"), 1)
    for what, text in [("a comment line more", "-- one\n\npub a : b\n  -- two\n  c = d -- e\n"), ("  or a blank one", "\npub a : b\n\n  c = d -- e\n")]:
        expect(what + " doesn't run it", proof(text), 0)
    for what, text in [("a change beside a comment", "pub a : b\n  c = d -- f\n"), ("another indent", "pub a : b\n   c = d -- e\n"),
                       ("a line turned into a comment", "pub a : b\n  -- c = d -- e\n"), ("two lines made one", "pub a : b  c = d -- e\n"),
                       ("a line in a block comment", "{-\n-- one -}\npub a : b\n  c = d -- e\n"), ("  and that line gone", "{-\npub a : b\n  c = d -- e\n")]:
        expect(what + " does", proof(text), 1)
    expect("a step that says something", proof("pub b : c\n", ""), 1); expect("  is taken for the same text", proof("pub b : c\n", ""), 0)
    expect("  and not with another comment", proof("-- one\npub b : c\n", ""), 1)
    for name in ("M.antt", "../proofs/Impls.antt"):
        expect("a file that is no lemma", proof("pub c : d\n", name=name), 1); expect("  has its comments in the key", proof("-- one\npub c : d\n", name=name), 1)
    for text in ("pub c : d\n--@ one\n", "pub c : d\n--one\n", "pub c : d\n\t-- one\n"): expect("a line that isn't surely a comment counts", proof(text), 1)
    proof("pub d : e\n"); expect("without --untracked", exact("pub d : e\n"), 1); expect("  a comment counts", exact("-- one\npub d : e\n"), 1)
    shutil.rmtree(two + "/out/a.contracts.cache", ignore_errors=True)

    # What differs between two results.
    def why(*names):
        r = subprocess.run([sys.executable, HERE + "/rattle-store.py", "why", *names], env={**os.environ, "RATTLE_STORE": store}, capture_output=True, text=True)
        return [l for l in r.stdout.split("\n")[2:] if l]
    def with_depth(n): runs(two, name="w", extra=["--max-type-depth", n]); shutil.rmtree(two + "/out/a.contracts.cache", ignore_errors=True)
    with_depth("5"); with_depth("6")
    differ = sorted(why("w", "contracts"))
    expect("why names the option that differs", differ, ["+ --max-type-depth 6", "- --max-type-depth 5"])
    keys = [l.split("\t")[5] for l in open(store + "/log.tsv").read().split("\n")[-3:-1]]
    expect("  and takes keys from the log", sorted(why(*keys)), differ)
    was = open(two + "/lib/a/src/m.rt").read(); write(two + "/lib/a/src/m.rt", "fn why() {}\n"); with_depth("6")
    expect("  or the source", [l.split()[:3] for l in why("w", "contracts")], [[s, "root", "lib/a/src/lib.rt"] for s in "-+"])
    write(two + "/lib/a/src/m.rt", was); expect("  and nothing for a step with no results", why("nobody", "contracts"), [])

    # Damage in the store.
    entry = [e for e in glob.glob(store + "/entries/*/*") if '"--trial' not in open(e + "/entry.json").read()]
    for e in entry:
        if os.path.isfile(e + "/--output"): open(e + "/--output", "a").write("damaged")
    expect("a damaged entry isn't used", runs(two)[0], 1)
    expect("  and is replaced", (runs(two)[0], open(two + "/out/a.contracts").read()), (0, made))
    open(two + "/out/a.contracts", "a").write("changed by someone")
    expect("a change to an output doesn't reach the store", (runs(two)[0], open(two + "/out/a.contracts").read()), (0, made))
    before = os.path.getsize(count)
    subprocess.run([sys.executable, HERE + "/rattle-store.py", *words(two)], cwd=two, env={**env, "RATTLE_STORE": ""}, capture_output=True)
    expect("without RATTLE_STORE it always runs", os.path.getsize(count) - before, 1)

    # Many runs at once, over a store that isn't there yet, and while its entries are taken away. Each has its own tree.
    trees = [f"{work}/many/{i}" for i in range(12)]
    for tree in trees: lay(tree)
    many = work + "/many-store"
    def at_once():
        all = [subprocess.Popen([sys.executable, HERE + "/rattle-store.py", *words(tree)], cwd=tree, env={**env, "RATTLE_STORE": many},
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for tree in trees]
        for _ in range(20):
            if dropping:
                for e in glob.glob(many + "/entries/*/*"): shutil.rmtree(e, ignore_errors=True)
            time.sleep(0.02)
        good = [p.wait() for p in all] == [0] * len(all)
        return good and all_same([open(tree + "/out/a.contracts").read() for tree in trees])
    all_same = lambda found: len(set(found)) == 1
    for dropping in (False, False, True, True, True):
        expect("twelve runs at once" + (" as entries are dropped" if dropping else ""), at_once(), True)
    open(work + "/many-store/files.db", "w").write("no database" * 100)
    for f in glob.glob(many + "/files.db-*"): os.remove(f)
    expect("a damaged file of hashes doesn't stop a step", at_once(), True)
    shutil.rmtree(work)
    print(f"{len(fails)} failed"); sys.exit(bool(fails))


main()
