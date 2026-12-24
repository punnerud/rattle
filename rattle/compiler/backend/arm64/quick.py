#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""quick.py OUT [NAME...]: proves again only what an edit reaches, for daily work. It is no full check.

A NAME is a crate or a theorem in prove.py, and without one it takes all theorems. It takes prove.py's settings, and
RATTLE_STORE, which is OUT/store unless set. It works out the key of every step before it puts a file in place, so a
step that isn't run costs no copies. It shares its store with rattle-store.

It leaves out the wrong variants and the comparison with this Mac, and it trusts the store. So it ends with 10 where
all that it asked for is accepted, and never with 0. A refusal gives 1, and a fault of the store 2."""
import importlib.util, os, re, shutil, subprocess, sys, threading, time
sys.dont_write_bytecode = True
if len(sys.argv) < 2 or sys.argv[1].startswith("-"): sys.exit("usage: quick.py OUT [CRATE or THEOREM...]")
names = sys.argv[2:]; del sys.argv[2:]
os.environ.setdefault("THREADS", "2")  # the outputs have the same bytes with any number
import layers, prove
# With rattle-store.py in RATTLE the keys would have the sum of that file, and not of the compiler that it runs.
if os.path.basename(prove.RATTLE) == "rattle-store.py": prove.RATTLE = os.path.realpath(os.environ["RATTLE_REAL"])
spec = importlib.util.spec_from_file_location("rattle_store", prove.REPO + "/rattle/tools/rattle-store/rattle-store.py")
store = importlib.util.module_from_spec(spec); spec.loader.exec_module(store)
ACCEPTED = 10


class Known(store.Hashes):
    """Hashes of files, and of outputs that are known from the store but may not be in place."""
    def __init__(self, at):
        super().__init__(at)
        self.outputs = {}  # by path: the hash, and the file or folder in the store that has it
        self.folders = {}  # those already hashed, until a step has run

    def any(self, path):
        found = self.outputs.get(os.path.abspath(path))
        if found: return found[0]
        if not os.path.isdir(path): return self.file(path)
        if path not in self.folders: self.folders[path] = super().any(path)
        return self.folders[path]

    def beside(self, path):
        start = os.path.abspath(path) + "."
        if start[:-1] not in self.outputs: return super().beside(path)
        return sorted(os.path.basename(p) for p in self.outputs if p.startswith(start))

    def is_whole(self, path):
        """Whether an output that was put in place is still what it was."""
        path = os.path.abspath(path)
        return path not in self.outputs or os.path.exists(path) and super().any(path) == self.outputs[path][0]

    def put(self, path):
        """Puts an output in place, unless it's there with the right hash."""
        path = os.path.abspath(path)
        if path not in self.outputs: return
        sum, kept = self.outputs[path]
        if os.path.exists(path) and super().any(path) == sum: return
        if not os.path.exists(kept) or super().any(kept) != sum:
            shutil.rmtree(os.path.dirname(kept), ignore_errors=True)
            raise prove.Surprise(f"the store's {os.path.basename(path)} was damaged, and is gone now. Run this again")
        store.remove(path); store.clone(kept, path); self.copied(kept, path)


class Quick(prove.Proof):
    """prove.py's steps, each only if the store has no result for its key."""
    def __init__(self, tree, out, at):
        super().__init__(tree, out)
        os.makedirs(at + "/entries", exist_ok=True)
        self.at, self.known, self.lock = at, Known(at), threading.Lock()
        self.ran, self.found = [], 0
        os.chdir(self.src)  # a step names its files from here

    def logic(self, check=None):
        """prove.py's, but it reads a library only if one of its files has changed since the list's hash was made."""
        lines = []
        for name, folder in prove.libraries()[0]:
            its = sorted(prove.files(f"{self.src}/{folder}", ".antt"), key=str.encode)
            at = [(f"{self.src}/{folder}/{f}", self.known.file(f"{self.src}/{folder}/{f}")) for f in its]
            def make():
                text = b"".join(self.known.text(*it) + b"\0" for it in at)
                return prove.hashlib.sha256(prove.struct.pack("<Q", len(text)) + text).hexdigest()
            of = prove.hashlib.sha256(" ".join(own for _, own in at).encode()).hexdigest()
            lines.append(f"{name} {self.known.remembered('library ' + of, make)} {' '.join(its)}\n")
        self.known.write()
        layers.check(self.out, *prove.libraries(), lines, check or self.layer)

    def find(self, words, started=None):
        """The step's key, and its result if the store has one."""
        key, lines, outputs = store.key_of(prove.RATTLE, words, self.known, started)
        entry = f"{self.at}/entries/{key[:2]}/{key}"
        try: kept = store.json.load(open(entry + "/entry.json"))
        except (OSError, ValueError): return key, lines, outputs, entry, False
        if not store.fits(kept, lines): return key, lines, outputs, entry, False
        os.utime(entry + "/entry.json")
        self.note(outputs, entry, kept["files"])
        self.found += 1
        return key, lines, outputs, entry, True

    def note(self, outputs, entry, sums):
        for name, sum in sums.items():
            flag = "--codegen-output" if name.startswith("--codegen-output") else "--output"
            self.known.outputs[os.path.abspath(outputs[flag] + name[len(flag):])] = (sum, f"{entry}/{name}")

    def step(self, crate, step, words, end, below=None):
        """`below` is the checked layer that the logic step starts from a copy of."""
        words = prove.words_of(self.out, crate, step, words, end)
        with self.lock:
            key, lines, outputs, entry, is_kept = self.find(words, "started from nothing")
            if below and not is_kept:
                started = "started from " + self.known.any(below)
                key, lines, outputs, entry, is_kept = self.find(words, started)
            if is_kept: return 0, ""
            placed = []
            inputs, _, root = store.read(words)
            for path in [path for _, _, path in inputs if path] + [root] * (step == "typing"):
                placed += [path, *(os.path.dirname(os.path.abspath(path)) + "/" + n for n in self.known.beside(path))]
            for path in placed: self.known.put(path)
            # What this step wrote before is forgotten, or its hash would stand for what it writes now, and a wrong
            # version run after the right one would look accepted.
            for to in map(os.path.abspath, outputs.values()):
                for path in [p for p in self.known.outputs if p == to or p.startswith(to + ".")]: del self.known.outputs[path]
            for to in outputs.values():
                for n in store.beside(to): store.remove(os.path.dirname(to) + "/" + n)
                store.remove(to); store.remove(to + ".cache")
            if below: self.known.put(below); store.clone(below, outputs["--output"])
        start = time.time()
        code, said = prove.run([prove.RATTLE, *words], self.src)
        seconds = time.time() - start
        print(f"  {crate} {step}: {seconds:.1f} s{', refused' if code else ''}", flush=True)
        with self.lock:
            self.ran.append(f"{crate} {step}")
            if code: return code, said
            self.known.folders = {}  # they may have changed as it ran
            started = next(l for l in lines if l.startswith("started from "))
            if store.key_of(prove.RATTLE, words, self.known, started)[1] != lines or not all(map(self.known.is_whole, placed)):
                raise prove.Surprise(f"a file changed while {crate} {step} ran. Run this again")
            store.keep(self.at, entry, outputs, ["", said], lines, seconds, self.known)
            self.note(outputs, entry, store.json.load(open(entry + "/entry.json"))["files"])
        return 0, said

    def layer(self, layer, words, end):
        """Copies the layer below, as upstream's build does. The full check doesn't."""
        at = layers.LAYERS.index(layer)
        below = layers.folder(self.out, layers.LAYERS[at - 1]) if at else None
        code, said = self.step(layer, "logic", ["--threads", prove.THREADS, *words], end, below)
        if code: raise prove.Surprise(f"the logic ({layer}) was refused:\n{said[:6000]}")


def not_run(found, crates):
    """What an acceptance says nothing about: crates that this script knows and didn't check, those with only their
    contracts checked, and O3's and Quick's, which have scripts of their own."""
    theirs = {}
    for name, script in (("O3", "performs/prove.py"), ("Quick", "quick/prove.py")):
        lines = re.search(r'for line in f"""\n(.*?)"""', open(f"{prove.HERE}/{script}").read(), re.S)[1].split("\n")
        theirs[script] = name, [line.split()[0] for line in lines if line and line.split()[0] not in prove.CRATES]
    left = [c for c in prove.CRATES if c not in found]
    below = [c for c in found if c not in crates]
    return "NOT RUN: " + "; ".join([
        f"of this script's own crates {', '.join(left) or 'none'}",
        f"only the contracts of {', '.join(below) or 'none'}",
        *(f"{name}'s {len(names)} crates, which {script} proves: {', '.join(names)}" for script, (name, names) in theirs.items())]) + "."


def main():
    start = time.time()
    crates = []
    for name in names:
        of = [name] if name in prove.CRATES else [c for c, all in prove.THEOREMS.items() if name in all]
        if not of: sys.exit(f"no crate or theorem {name}. The crates are {', '.join(prove.CRATES)}, and the theorems "
                            f"{', '.join(n for all in prove.THEOREMS.values() for n in all)}")
        crates += [c for c in of if c not in crates]
    os.makedirs(prove.OUT, exist_ok=True)
    tree = prove.OUT + "/quick-tree"
    prove.lay_out(tree)
    proof = Quick(tree, prove.OUT + "/quick", os.path.realpath(os.environ.get("RATTLE_STORE") or prove.OUT + "/store"))
    try:
        proof.logic(proof.layer)
        found = prove.prove(proof, crates)
    finally:
        print(f"{len(proof.ran)} steps run, {proof.found} taken from the store, {time.time() - start:.1f} s", flush=True)
    in_part = [f"{c} ({count - len(gone)} of {count} modules)" for c, (count, gone) in found.items() if gone]
    if in_part: print(f"ACCEPTED IN PART: {', '.join(in_part)}. The modules left out are listed above.")
    print(f"ACCEPTED, BUT THIS IS NO FULL CHECK: {', '.join(crates or prove.THEOREMS)}. Results came from a store, and no wrong "
          "variant was tried. Run check.sh in a new folder before a push to main or a release.")
    print(not_run(found, crates or list(prove.THEOREMS)))
    sys.exit(ACCEPTED)


if __name__ == "__main__":
    try: main()
    except prove.Surprise as e: sys.exit(f"FAILED: {e}")
    except (store.Held, store.Unknown, OSError, store.sqlite3.Error, subprocess.CalledProcessError) as e:
        print(f"NO ANSWER: {type(e).__name__}: {e}. Run this again, or check.sh", file=sys.stderr); sys.exit(2)
