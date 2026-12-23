#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""rattle-store: runs one step of the compiler, or takes its result from a store if nothing that it reads has changed.

    RATTLE_REAL=/path/to/rattle RATTLE_STORE=/path/to/store RATTLE=.../rattle-store.py script-that-runs-$RATTLE

It takes the compiler's own arguments. `rattle-store.py why CRATE STEP`, or `why KEY KEY`, says what differs between two
results. See README.md for what a result's key covers, and when not to use it."""
import fcntl, glob, hashlib, json, os, re, resource, shutil, signal, sqlite3, stat, subprocess, sys, tempfile, time

VERSION = "4"
STEPS = {"logic", "interface", "codegen-interface", "contracts", "theorem"}
FILES = {"--interface", "--codegen-interface", "--contracts", "--checked-logic", "--records", "--logic-hashes"}
NAMED = {"--antt", "--logic"}
PLAIN = {"--target", "--max-type-depth", "--library-crates", "--crate-name", "--only", "--feature", "--no-debug-assertions", "--edition", "--env",
         "--axiom", "--processor", "--unproved-module"}
ALONE = {"--untracked", "--trial", "--no-callees", "--sliced"}
IGNORED = {"--threads"}  # changes the time only
OUTPUTS = {"--output", "--codegen-output"}
WAIT = float(os.environ.get("RATTLE_STORE_WAIT", "30"))  # seconds, for another run that has a lock, as it may be paused
LIMIT = float(os.environ.get("RATTLE_STORE_GB", "80")) * 1e9


class Unknown(Exception):
    """Something whose inputs we can't name, so the step runs without the store."""


class Held(Exception):
    """Another run has had the lock for too long."""


class Hashes:
    """Contents of files, remembered by what changes whenever a file does."""
    def __init__(self, store):
        # SQLite doesn't wait when several runs make the file at once, so they take turns.
        with open(store + "/lock", "a") as lock:
            end = time.monotonic() + WAIT
            while True:
                try: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB); break
                except BlockingIOError:
                    if time.monotonic() > end: raise Held(f"another run has had {store}/lock for {WAIT:g} s")
                    time.sleep(0.05)
            self.db = sqlite3.connect(store + "/files.db", timeout=WAIT, isolation_level=None, check_same_thread=False)
            self.db.execute("pragma journal_mode = wal")
            self.db.execute("pragma synchronous = normal")
            self.db.execute("create table if not exists files (path text primary key, stamp text, hash text)")
        self.new, self.is_held = {}, False
        self.seen = {}  # by path as given: the stamp that the file had, and the hash, so that the next look is one `stat`

    @staticmethod
    def stamp(path, s=None):
        s = s or os.stat(path)
        return s, f"{s.st_dev} {s.st_ino} {s.st_size} {s.st_mtime_ns} {s.st_ctime_ns}"

    def write(self):
        """In one short transaction, as other runs may be waiting. If it fails, the files are only read again, and it isn't
        tried again: a run that is paused in its own transaction would make each try wait."""
        if self.is_held or not self.new: return
        try:
            self.db.execute("begin immediate")
            self.db.executemany("insert or replace into files values (?, ?, ?)", [(p, *it) for p, it in self.new.items()])
            self.db.execute("commit")
        except sqlite3.OperationalError:
            self.is_held = True
            if self.db.in_transaction: self.db.execute("rollback")
        self.new = {}

    def file(self, path, s=None):
        """`s` is what `os.stat` has just said of it. That is about the file itself, also if the path has links."""
        given = path
        s, stamp = self.stamp(path, s)
        row = self.seen.get(given)
        if row and row[0] == stamp: return row[1]
        path = os.path.realpath(path)
        row = self.new.get(path) or self.db.execute("select stamp, hash from files where path = ?", (path,)).fetchone()
        if row and row[0] == stamp:
            self.seen[given] = row
            return row[1]
        with open(path, "rb") as f: found = hashlib.file_digest(f, "sha256").hexdigest()
        # A file written within the last two seconds could still change under the same stamp.
        if time.time_ns() - s.st_mtime_ns > 2_000_000_000:
            self.new[path] = self.seen[given] = (stamp, found)
        return found

    def copied(self, source, to):
        """Notes the hashes of a copy, so that it isn't read. The source has just been hashed, or checked against its hash."""
        for at, _, names in os.walk(source) if os.path.isdir(source) else [(os.path.dirname(source), [], [os.path.basename(source)])]:
            for name in names:
                own = os.path.join(at, name)
                path = os.path.realpath(to if own == source else os.path.join(to, os.path.relpath(own, source)))
                s, stamp = self.stamp(path)
                if s.st_size != os.path.getsize(own): raise Unknown(f"a bad copy {path}")
                self.new[path] = (stamp, self.file(own))
        self.write()

    def folder(self, path, skip=()):
        all = hashlib.sha256()
        def look(at, shown):
            """The files here in order, and then the folders. Links are followed."""
            folders = []
            for name in sorted(os.listdir(at)):
                p = f"{at}/{name}"
                try: s = os.stat(p)
                except FileNotFoundError: raise Unknown(f"a dangling link {p}")
                if stat.S_ISDIR(s.st_mode): folders.append(name); continue
                if name in skip: continue
                if not stat.S_ISREG(s.st_mode): raise Unknown(f"no plain file {p}")
                all.update(f"{shown}{name}\0{self.file(p, s)}\n".encode())
            for name in folders: look(f"{at}/{name}", f"{shown}{name}/")
        look(path, "")
        return all.hexdigest()

    def beside(self, path): return beside(path)

    def remembered(self, name, make):
        """What `make` gives, which may depend only on contents that `name` has the hash of."""
        row = self.new.get(name) or self.db.execute("select stamp, hash from files where path = ?", (name,)).fetchone()
        if not row: row = self.new[name] = ("", make())
        return row[1]

    def text(self, path, own):
        with open(path, "rb") as f: text = f.read()
        if hashlib.sha256(text).hexdigest() != own: raise Unknown(f"{path} is changing")
        return text

    def strays(self, path):
        """Whether a source may read a file outside its folder. It is remembered by the source's hash."""
        own = self.file(path)
        return self.remembered("strays " + own, lambda: "yes" if re.search(
            r'(include\w*!\s*\(|#\s*!?\[\s*path\s*=)[^;\]]*\.\./', self.text(path, own).decode(errors="replace")) else "no") == "yes"

    def proof(self, path):
        """The hash of an AnTT file without the lines that are blank or only a comment. It is remembered by the file's hash."""
        own = self.file(path)
        return self.remembered("proof " + own, lambda: hashlib.sha256(without_comments(self.text(path, own))).hexdigest())

    def any(self, path):
        found = self.folder(path) if os.path.isdir(path) else self.file(path)
        self.write()
        return found


def without_comments(text):
    """Leaves out each line that is blank, or only `--` and a space with what follows them. By AnTT's rule (token.rs) a quoted text ends on
    its line, so such a line is what it seems, unless it is in a block comment or in text of another language."""
    if b"{-" in text or b"syntax" in text or b"\r" in text: return text
    return b"\n".join(l for l in text.split(b"\n") if not re.fullmatch(rb" *(--( .*)?)?", l))


def beside(path):
    """What a step writes next to its output, but for the prover's own cache, which only saves time."""
    at, name = os.path.split(os.path.abspath(path))
    return [n for n in sorted(os.listdir(at)) if n.startswith(name + ".") and not n.endswith(".cache")]


def read(words):
    """The step's inputs as (flag, name, path or None), its outputs, and its root."""
    step, inputs, outputs, root, i = words[0], [], {}, None, 1
    while i < len(words):
        w = words[i]
        if w in ALONE: inputs.append((w, "", None)); i += 1; continue
        if not w.startswith("-"):
            if root: raise Unknown(f"a second root {w}")
            root = w; i += 1; continue
        if i + 1 == len(words): raise Unknown(w)
        value = words[i + 1]; i += 2
        if w in IGNORED: continue
        if w in OUTPUTS: outputs[w] = value
        elif w in PLAIN: inputs.append((w, value, None))
        elif w in FILES: inputs.append((w, os.path.basename(value), value))
        elif w in NAMED: inputs.append((w, value.split("=", 1)[0], value.split("=", 1)[1]))
        else: raise Unknown(w)
    if "--output" not in outputs: raise Unknown("no --output")
    if (root is None) != (step == "logic"): raise Unknown("the root")
    return inputs, outputs, root


def started_from(words, outputs, hashes):
    """What the step finds in its output's place. The logic step trusts the checked files there, so they are an input."""
    to = outputs["--output"]
    if words[0] == "logic" and os.path.isdir(to) and os.listdir(to): return "started from " + hashes.folder(to)
    return "started from nothing"


def is_warm(outputs):
    """Whether the prover has a cache from before. A step that trusts one may use the store, but adds nothing to it."""
    cache = outputs["--output"] + ".cache"
    return os.path.isdir(cache) and bool(os.listdir(cache))


def fits(kept, lines):
    """A step's messages name lines, so a result that has some is only for the very same text."""
    return not any(kept["said"]) or kept["key"][-1] == lines[-1]


def key_of(real, words, hashes, started=None):
    """The key, the lines that it is the hash of, and one line more: the hash of what the key leaves out, the comments."""
    inputs, outputs, root = read(words)
    lines = [f"rattle-store {VERSION}", f"compiler {hashes.file(real)}", f"step {words[0]}"]
    lines += [f"env {k}={v}" for k, v in sorted(os.environ.items())
              if k.startswith(("RATTLE_", "ANTT_")) and k not in ("RATTLE_REAL", "RATTLE_STORE", "RATTLE_STORE_GB", "RATTLE_STORE_WAIT", "RATTLE_STORE_COMPARE")]
    lines += [f"output {flag} {os.path.basename(to)}" for flag, to in sorted(outputs.items())]
    lines.append(started or started_from(words, outputs, hashes))
    exact = []
    for flag, name, path in inputs:
        if path is None: lines.append(f"{flag} {name}"); continue
        # Errors and records may name a file, so a relative path counts. An absolute one is where a run keeps its outputs.
        shown = os.path.basename(path) if os.path.isabs(path) else path
        # The compiler reads the text of specs and proofs itself, and without --untracked it records the hash of each file.
        if flag == "--antt" and name.startswith("Lemmas/") and ("--untracked", "", None) in inputs: exact.append(hashes.file(path)); lines.append(f"{flag} {name} {shown} {hashes.proof(path)}"); continue
        lines.append(f"{flag} {name} {shown} {hashes.any(path)}")
        if flag == "--contracts": lines += [f"  beside {n} {hashes.any(os.path.dirname(os.path.abspath(path)) + '/' + n)}" for n in hashes.beside(path)]
    if root and words[0] == "typing":
        # Its root is a theorem. Only quick.py asks for this, whose theorems are all --untracked: `typing` reads the sources of any other.
        lines.append(f"root {os.path.basename(root)} {hashes.any(root)}")
        lines += [f"  beside {n} {hashes.any(os.path.dirname(os.path.abspath(root)) + '/' + n)}" for n in hashes.beside(root)]
    elif root:
        source = os.path.dirname(root)
        if os.path.isabs(root) or os.path.basename(source) != "src": raise Unknown(f"the root {root}")
        for at, _, names in os.walk(source, followlinks=True):
            for n in names:
                if n.endswith((".rt", ".rs")):
                    if hashes.strays(os.path.join(at, n)): raise Unknown(f"{n} may read outside its crate")
        # Upstream's build gives a step no more of a crate than src/ and the files that --antt names.
        lines.append(f"root {root} {hashes.any(source)}")
    hashes.write()
    key = hashlib.sha256("\n".join(lines).encode()).hexdigest()
    return key, lines + ["with comments " + hashlib.sha256("\n".join(exact).encode()).hexdigest()], outputs


def clone(source, to):
    """A copy that shares its blocks where the disk can (APFS), and can be changed without changing the original."""
    if subprocess.run(["/bin/cp", "-cR", source, to], capture_output=True).returncode:
        shutil.rmtree(to, ignore_errors=True)
        subprocess.run(["/bin/cp", "-R", source, to], check=True)


def remove(path):
    if os.path.isdir(path) and not os.path.islink(path): shutil.rmtree(path)
    elif os.path.lexists(path): os.remove(path)


def results(outputs):
    """The files that the step has written: each output, and what stands beside it."""
    found = {}
    for flag, to in outputs.items():
        if not os.path.exists(to): raise Unknown(f"no output {to}")
        found[flag] = to
        if flag == "--output":
            for n in beside(to): found[flag + n[len(os.path.basename(to)):]] = os.path.dirname(os.path.abspath(to)) + "/" + n
    return found


def take(entry, outputs, lines, hashes):
    """Puts a stored result in place, if each of its files still has its hash."""
    try: kept = json.load(open(entry + "/entry.json"))
    except (OSError, ValueError): return None
    if not fits(kept, lines): return None
    for name, sum in kept["files"].items():
        if not os.path.exists(f"{entry}/{name}") or hashes.any(f"{entry}/{name}") != sum: return None
    for flag, to in outputs.items():
        remove(to)
        for n in beside(to): remove(os.path.dirname(os.path.abspath(to)) + "/" + n)
        remove(to + ".cache")
    for name in kept["files"]:
        flag = "--codegen-output" if name.startswith("--codegen-output") else "--output"
        clone(f"{entry}/{name}", outputs[flag] + name[len(flag):])
        hashes.copied(f"{entry}/{name}", outputs[flag] + name[len(flag):])
    os.utime(entry + "/entry.json")
    return kept


def keep(store, entry, outputs, said, lines, seconds, hashes):
    work = tempfile.mkdtemp(prefix="new-", dir=store)
    try:
        sums = {}
        for name, path in results(outputs).items():
            sums[name] = hashes.any(path)
            clone(path, f"{work}/{name}")
        json.dump({"files": sums, "said": said, "seconds": seconds, "key": lines}, open(work + "/entry.json", "w"), indent=1)
        os.makedirs(os.path.dirname(entry), exist_ok=True)
        try: os.rename(work, entry)
        except OSError:  # another run was first, or a damaged entry is in the way
            old = tempfile.mkdtemp(prefix="old-", dir=store)
            os.rename(entry, old + "/entry"); os.rename(work, entry); shutil.rmtree(old)
        for name, path in results(outputs).items(): hashes.copied(path, f"{entry}/{name}")
    finally: shutil.rmtree(work, ignore_errors=True)


def compare(real, words, entry, outputs, hashes):
    """Runs a step although it is in the store, over nothing, and says how the two results differ."""
    kept = json.load(open(entry + "/entry.json"))
    for to in outputs.values():
        for n in beside(to): remove(os.path.dirname(os.path.abspath(to)) + "/" + n)
        remove(to); remove(to + ".cache")
    code, out, err = through(real, words, capture=True)
    sys.stdout.buffer.write(out); sys.stderr.buffer.write(err); sys.stdout.flush(); sys.stderr.flush()
    if code: return code, "DIFFERS: refused now"
    now = {name: hashes.any(path) for name, path in results(outputs).items()}
    wrong = sorted(n for n in now.keys() | kept["files"].keys() if now.get(n) != kept["files"].get(n))
    return 0, "DIFFERS: " + " ".join(wrong) if wrong else f"same, {len(now)} outputs"


def size_of(folder): return sum(os.path.getsize(os.path.join(at, n)) for at, _, ns in os.walk(folder) for n in ns)


def prune(store):
    """Drops what was used longest ago, over the limit. Shared blocks count in full, so it errs towards less."""
    entries = []
    for two in os.listdir(store + "/entries"):
        for e in os.listdir(f"{store}/entries/{two}"):
            p = f"{store}/entries/{two}/{e}"
            try: entries.append((os.path.getmtime(p + "/entry.json"), size_of(p), p))
            except OSError: pass
    total = sum(s for _, s, _ in entries)
    for _, size, path in sorted(entries):
        if total <= LIMIT: break
        shutil.rmtree(path, ignore_errors=True); total -= size


def through(real, words, capture=False):
    pipe = subprocess.PIPE if capture else None
    child = subprocess.Popen([real, *words], stdout=pipe, stderr=pipe)
    for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP): signal.signal(s, lambda n, _: child.send_signal(n))
    out, err = child.communicate()
    return child.returncode, out, err


def leave(code):
    if code < 0:  # died from a signal, and so do we
        signal.signal(-code, signal.SIG_DFL); os.kill(os.getpid(), -code)
    sys.exit(code)


def why(store, one, two):
    """Prints the lines that differ between the keys of two results. They are named by the start of their keys, as in
    the log, or as the newest two of a crate and a step."""
    found, by_key = [], all(re.fullmatch("[0-9a-f]{8,64}", w) for w in (one, two))
    for path in glob.glob(f"{store}/entries/*/*/entry.json"):
        key = path.split("/")[-2]
        try:
            lines = json.load(open(path))["key"]
            at = os.path.getmtime(path)
        except (OSError, ValueError): continue  # just dropped by another run
        if key.startswith((one, two)) if by_key else {f"--crate-name {one}", f"step {two}"} <= set(lines): found.append((at, key, lines))
    found.sort(reverse=True)
    if len(found) < 2: sys.exit(f"the store has {len(found)} results for {one} {two}, and it takes two. A refused step has none")
    (_, _, new), (_, _, old) = found[:2]
    for sign, (at, key, _) in (("-", found[1]), ("+", found[0])):
        print(f"{sign} {key[:16]}, last used {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(at))}")
    for sign, lines, others in (("-", old, set(new)), ("+", new, set(old))):
        for line in lines:
            if line not in others: print(sign, re.sub(r"\b([0-9a-f]{12})[0-9a-f]{52}\b", r"\1", line))
    if sorted(old) == sorted(new): print("the same lines in another order")


def main():
    if len(sys.argv) == 4 and sys.argv[1] == "why": why(os.environ["RATTLE_STORE"], *sys.argv[2:]); return
    real, store, words = os.path.realpath(os.environ["RATTLE_REAL"]), os.environ.get("RATTLE_STORE", ""), sys.argv[1:]
    if not store or not words or words[0] not in STEPS or os.path.realpath(__file__) == real: leave(through(real, words)[0])
    os.makedirs(store + "/entries", exist_ok=True)
    start = time.time()
    def note(what, key="", more=""):
        name = words[words.index("--crate-name") + 1] if "--crate-name" in words[:-1] else ""
        with open(store + "/log.tsv", "a") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}\t{what}\t{name}\t{words[0]}\t{time.time() - start:.1f}\t{key[:16]}\t{more}\t{os.getcwd()}\n")
    try: hashes = Hashes(store)
    except (Held, OSError, sqlite3.Error) as e:
        note("no-lock" if isinstance(e, Held) else "no-store", more=f"{e}; ran without the store"); leave(through(real, words)[0])
    try: key, lines, outputs = key_of(real, words, hashes)
    except (Unknown, OSError, sqlite3.Error) as e:
        note("no-key", more=str(e)); leave(through(real, words)[0])
    entry = f"{store}/entries/{key[:2]}/{key}"
    started = next(l for l in lines if l.startswith("started from "))
    if os.environ.get("RATTLE_STORE_COMPARE") and started == "started from nothing" and os.path.exists(entry + "/entry.json"):
        code, found = compare(real, words, entry, outputs, hashes)
        note("compared", key, found); leave(code)
    try: kept = take(entry, outputs, lines, hashes)
    except (Unknown, OSError, subprocess.CalledProcessError, sqlite3.Error) as e:
        # Another run may have dropped the entry meanwhile. Nothing half placed may stay, as a step could trust it.
        for to in outputs.values():
            remove(to)
            for n in beside(to): remove(os.path.dirname(os.path.abspath(to)) + "/" + n)
        note("not-taken", key, str(e)); leave(through(real, words)[0])
    if kept:
        sys.stdout.write(kept["said"][0]); sys.stderr.write(kept["said"][1])
        note("hit", key, f"saved {kept['seconds']:.0f}"); return
    warm = is_warm(outputs)
    ran = time.time()
    code, out, err = through(real, words, capture=True)
    seconds = time.time() - ran
    used = resource.getrusage(resource.RUSAGE_CHILDREN)
    used = f"ran {seconds:.1f}, processor {used.ru_utime + used.ru_stime:.1f}"
    sys.stdout.buffer.write(out); sys.stderr.buffer.write(err); sys.stdout.flush(); sys.stderr.flush()
    if code: note("refused", key, used); leave(code)
    if warm: note("warm", key, used); return
    try:
        # What it read may have changed while it ran.
        if key_of(real, words, hashes, started)[1] != lines: note("changed", key); return
        keep(store, entry, outputs, [out.decode(errors="replace"), err.decode(errors="replace")], lines, seconds, hashes)
        note("stored", key, used)
        if int(key[:2], 16) % 16 == 0: prune(store)
    except (Unknown, OSError, subprocess.CalledProcessError, sqlite3.Error) as e: note("not-stored", key, str(e))


if __name__ == "__main__": main()
