#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""merge_check.py BASE BRANCH...: which branches can be merged as they are, what has to be checked again, and
where someone has to choose. See "Merging several branches" in README.md.

Each branch is a transaction over items (functions, types, constants, ...), which regions.py cuts a file into.
Its write set is the items that it changed, each with the promise that it changed, if any. Its read set is every
promise that its changed items use. Two sides are free of each other if neither's writes meet the other's writes
or reads. An item that neither changed is a standing reader: it is checked again if it reads a changed promise
of both. What can't be named exactly falls back to the whole crate.

The branches form a queue: each is checked against BASE with the branches before it, so N branches cost N checks.
--pairs checks each pair instead.

It changes no branch and writes no object into the repository. This helps with merging and proves nothing: the
merged tree still needs its full check."""

import argparse
import array
import functools
import hashlib
import json
import marshal
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zlib

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import regions  # noqa: E402

CLEAN, COLLISION, USAGE, AGAIN, CONTRACTS = 0, 1, 2, 3, 4
CODE = (".rt", ".rs")
SPLIT = CODE + (".antt",)
OVER = "rattle/compiler/backend/arm64/over/"
LIBRARY = "core,os,access,heap,global,alloc,std"
# Methods that find an impl of a trait by the type that they give, so a new impl can make them ambiguous
FINDERS = {"From": ("into",), "TryFrom": ("try_into",), "FromStr": ("parse",), "FromIterator": ("collect",),
           "Sum": ("sum",), "Product": ("product",), "Into": ("into",), "Borrow": ("get", "borrow")}
MOST_NAMES, MOST_FILES = 100, 3000
MOST_ROWS = 50  # unknown items listed for a crate, which has to be checked whole then


@functools.lru_cache(maxsize=1 << 20)
def plain(word):
    return re.match(r"\w+$", word) is not None


@functools.lru_cache(maxsize=1 << 20)
def pieces(token):
    """The words in a token, such as an AnTT name."""
    return (token,) if plain(token) else tuple(re.findall(r"\w+", token))


@functools.lru_cache(maxsize=1 << 20)
def parts(name):
    """What an item has to have to name this: the word itself, or each part of an AnTT name or operator."""
    return (name,) if plain(name) else tuple(p for p in re.split(r"[◌\-:]+", name) if p) or (name,)


@functools.lru_cache(maxsize=1 << 20)
def key_of(name):
    return max(parts(name), key=len)


def word_hash(word):
    return zlib.crc32(word.encode("utf-8", "surrogateescape"))


class Git:
    """Reads the repository. New trees go to a folder of our own."""

    def __init__(self, repo, work, index_file=None):
        self.repo, self.index_file, self.words = repo, index_file, None
        own = os.path.join(work, "objects")
        os.makedirs(own, exist_ok=True)
        real = subprocess.run(["git", "-C", repo, "rev-parse", "--path-format=absolute", "--git-path", "objects"],
                              capture_output=True, text=True, check=True).stdout.strip()
        self.env = dict(os.environ, GIT_OBJECT_DIRECTORY=own, GIT_ALTERNATE_OBJECT_DIRECTORIES=real, GIT_OPTIONAL_LOCKS="0")
        self.cat, self.held, self.holders = None, set(), {}  # holders: {word: the blobs that have it}
        self.texts, self.split, self.lists, self.by_word = {}, {}, {}, {}

    def run(self, *args, ok=(0,), data=None):
        p = subprocess.run(["git", "-C", self.repo, *args], capture_output=True, env=self.env, input=data)
        if ok is not None and p.returncode not in ok:
            raise SystemExit("error: git %s: %s" % (" ".join(args[:4]), p.stderr.decode("utf-8", "replace").strip()[:600]))
        return p.returncode, p.stdout

    def line(self, *args):
        return self.run(*args)[1].decode().strip()

    def tree(self, rev):
        return self.line("rev-parse", "--verify", rev + "^{tree}")

    def files(self, tree):
        if tree not in self.lists:
            out = {}
            for row in self.run("ls-tree", "-r", "-z", tree)[1].decode("utf-8", "surrogateescape").split("\0"):
                if row:
                    meta, path = row.split("\t", 1)
                    mode, _, oid = meta.split()
                    out[path] = (mode, oid)
            self.lists[tree] = out
        return self.lists[tree]

    def raw(self, oid):
        if self.cat is None:
            self.cat = subprocess.Popen(["git", "-C", self.repo, "cat-file", "--batch"], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, env=self.env)
        self.cat.stdin.write(oid.encode() + b"\n")
        self.cat.stdin.flush()
        head = self.cat.stdout.readline().split()
        if len(head) != 3:
            raise SystemExit("error: git has no object %s" % oid)
        data = self.cat.stdout.read(int(head[2]))
        self.cat.stdout.read(1)
        return data

    def text(self, oid):
        if oid not in self.texts:
            self.texts[oid] = self.raw(oid).decode("utf-8", "surrogateescape")
        return self.texts[oid]

    def items(self, path, oid):
        key = (oid, os.path.splitext(path)[1])
        if key not in self.split:
            self.split[key] = regions.split_items(path, self.text(oid))
        return self.split[key]

    def index(self, oids):
        """Fills self.words: {oid: hashes of its words}. A blob never changes, so the file that keeps them never
        gets old."""
        if self.words is None:
            self.words = {}
            if self.index_file and os.path.exists(self.index_file):
                try:
                    with open(self.index_file, "rb") as f:
                        self.words = marshal.load(f)
                except (ValueError, EOFError, TypeError):
                    pass
            self.words = {k: memoryview(v).cast("I") for k, v in self.words.items()}
        new = [o for o in set(oids) if o not in self.words]
        if len(new) > 5000:
            print("reading the words of %d files; the next run finds them in %s" % (len(new), self.index_file), file=sys.stderr, flush=True)
        for o in new:
            words = set(re.findall(r"\w+", self.raw(o).decode("utf-8", "surrogateescape")))
            self.words[o] = memoryview(array.array("I", {word_hash(w) for w in words}).tobytes()).cast("I")
        if new and self.index_file:
            os.makedirs(os.path.dirname(os.path.abspath(self.index_file)), exist_ok=True)
            to = "%s.%d" % (self.index_file, os.getpid())
            with open(to, "wb") as f:
                marshal.dump({k: v.tobytes() for k, v in self.words.items()}, f)
            os.replace(to, self.index_file)
        for o in oids:
            if o not in self.held:
                self.held.add(o)
                for h in self.words[o]:
                    self.holders.setdefault(h, []).append(o)

    def store(self, text):
        return self.run("hash-object", "-w", "--stdin", data=text.encode("utf-8", "surrogateescape"))[1].decode().strip()

    def with_files(self, tree, changed):
        """The tree with these files: {path: (mode, oid) or None}."""
        if not changed:
            return tree
        index = tempfile.mktemp(prefix="index-", dir=self.env["GIT_OBJECT_DIRECTORY"])
        env, self.env = self.env, dict(self.env, GIT_INDEX_FILE=index)
        try:
            self.run("read-tree", tree)
            rows = "".join("%s %s\t%s\0" % (*(v or ("0", "0" * 40)), p) for p, v in changed.items())
            self.run("update-index", "-z", "--index-info", data=rows.encode("utf-8", "surrogateescape"))
            return self.line("write-tree")
        finally:
            self.env = env
            if os.path.exists(index):
                os.remove(index)


# ---------------------------------------------------------------------------------------------
# Crates


class Crates:
    """Each folder with a BUILD.bazel is a crate, or several that we take as one."""

    def __init__(self, git, tree):
        self.name, self.deps, self.builds, self.below_, self.attributes = {}, {}, {}, {}, {}
        for path, (_, oid) in git.files(tree).items():
            if path.startswith("rattle/") and path.endswith("/BUILD.bazel"):
                text = re.sub(r"#.*", "", git.text(oid))
                text = re.sub(r"\w*visibility = \[[^\]]*\]|\bload\([^)]*\)", "", text)  # who may use it, which isn't what it uses
                at = path[:-len("/BUILD.bazel")]
                named = lambda t: {"rattle/" + d.split(":")[0].rstrip("/") for d in re.findall(r'"//([^"]*)"', t)} - {at, "rattle/"}
                self.deps[at], self.builds[at] = named(text), named(" ".join(re.findall(r"\bdeps = \[[^\]]*\]", text)))  # a build needs only these
                self.name[at] = (re.findall(r'\brattle_(?:library|binary)\(\s*name = "([^"]+)"', text) or [os.path.basename(at)])[0]
                self.attributes[at] = set(re.findall(r"^ {4}(\w+) = ", text, re.M))
        self.near = {}

    def of(self, path):
        path = logical(path)
        at = os.path.dirname(path)
        if at not in self.near:
            up = at
            while up and up not in self.deps:
                up = os.path.dirname(up)
            self.near[at] = up or None
        return self.near[at]

    def below(self, crate):
        if crate not in self.below_:
            seen, todo = {crate}, [crate]
            while todo:
                for d in self.deps.get(todo.pop(), ()):
                    if d not in seen:
                        seen.add(d)
                        todo.append(d)
            self.below_[crate] = seen
        return self.below_[crate]

    def reaches(self, reader, writer, reader_path="", writer_path=""):
        """Whether code of one can see the other. Every crate sees core, with no line for it. AnTT in no crate
        is a library that any proof may import. Other files in no crate are Rust, for Rust in the same top folder and
        in rattle/, or a program that only files near it can use. Nothing outside rattle/ reads code in there."""
        if writer is None and writer_path.endswith(".antt"):
            return not reader_path.endswith(".rs")
        if writer is None and writer_path.endswith(".rs") and not writer_path.startswith("rattle/"):
            return reader_path.endswith(".rs") and (reader_path.startswith("rattle/") or reader_path.split("/")[0] == writer_path.split("/")[0])
        if writer is None:
            return reader is None and reader_path.split("/")[:3] == writer_path.split("/")[:3]
        return reader is None and (not reader_path or reader_path.startswith("rattle/")) or writer == "rattle/library/core" or writer in self.below(reader)

    def order(self, crate):
        out, open_ = [], set()

        def visit(c):
            if c in out or c in open_:  # a crate's tests may use one above it
                return
            open_.add(c)
            for d in sorted(self.builds.get(c, ())) + (["rattle/library/core"] if c != "rattle/library/core" else []):
                if d in self.deps and d != c:
                    visit(d)
            if c not in out:
                out.append(c)
        visit(crate)
        return out


def logical(path):
    """A file in over/ stands for the compiler's own file of that name."""
    return "rattle/" + path[len(OVER):] if path.startswith(OVER) and "/" in path[len(OVER):] else path


# ---------------------------------------------------------------------------------------------
# What a side wrote


class Promise:
    """A changed promise. names: who names one reads it. hidden: types whose values may be used without a name.
    scope: only this file reads it. added: it is new, so it matters only where the name could mean something
    else. pair: the (trait, type) of an impl. wild: why its readers can't be named. proofs: only clauses, ghost
    code and AnTT files read it."""

    def __init__(self, change, what, names=(), owner=None, hidden=(), scope=None, added=False, pair=None, wild=None,
                 proofs=False, crate_only=False):
        self.change, self.what, self.names, self.owner, self.hidden = change, what, set(names) - {None, "_"}, owner, set(hidden) - {None}
        self.scope, self.added, self.pair, self.wild, self.proofs, self.crate_only = scope, added, pair, wild, proofs, crate_only
        self.spread_ = self.keys = None
        self.calls = {}  # {(crate, file if in no crate): why}: macro calls there may write anything from it


class Change:
    """One item, by its name in one file. old and new are lists, since a file may have several of one name."""

    def __init__(self, path, key, old, new, crate):
        self.path, self.key, self.old, self.new, self.crate = path, key, old, new, crate
        self.item = (new or old)[0]

    @property
    def place(self):
        return "%s: %s" % (self.path, short(self.key))


def short(key):
    return key if len(key) < 110 else key[:107] + "..."


def table(items):
    out = {}
    for it in items:
        if it.kind in ("use", "impl", "import") and it.key in out:
            continue  # written twice, it says no more
        out.setdefault(it.key, []).append(it)
    return out


def same(a, b):
    return [x.tokens for x in a] == [x.tokens for x in b]


class Side:
    def __init__(self, label, tree):
        self.label, self.tree = label, tree
        self.changes, self.files, self.old_name, self.promises = {}, {}, {}, []


def side_of(git, base, tree, label, crates):
    s = Side(label, tree)
    rows = git.run("diff-tree", "-r", "-M", "-l0", "-z", "--raw", base, tree)[1].decode("utf-8", "surrogateescape").split("\0")
    i = 0
    while i + 1 < len(rows):
        mode0, mode1, oid0, oid1, status = rows[i].lstrip(":").split(" ")
        old = new = rows[i + 1]
        i += 2
        if status[0] in "RC":
            new = rows[i]
            i += 1
        if status[0] == "C":
            oid0, old, status = "0" * 40, new, "A"
        a = None if set(oid0) == {"0"} or status == "A" else (mode0, oid0)
        b = None if set(oid1) == {"0"} or status == "D" else (mode1, oid1)
        s.files[old] = (new, a, b)
        if new != old:
            s.old_name[new] = old
        if not old.endswith(SPLIT) or "120000" in (mode0, mode1):
            continue
        ia, ib = (table(git.items(old, x[1])) if x else {} for x in (a, b))
        crate = crates.of(new if b else old)
        for key in list(ia) + [k for k in ib if k not in ia]:
            p, q = ia.get(key, []), ib.get(key, [])
            if not same(p, q):
                s.changes[(old, key)] = Change(old, key, p, q, crate)
    for c in s.changes.values():
        s.promises.extend(promises_of(c, s))
    for old, (new, a, b) in s.files.items():
        c = Change(old, "the file", [], [regions.Item(key="", kind="file", head=())], crates.of(old))
        if old.endswith("BUILD.bazel") and a:
            s.promises.append(Promise(c, "build", wild="its BUILD.bazel changed", crate_only=True))
        elif new != old and old.endswith(CODE):
            s.promises.append(Promise(c, "moved file", names=[os.path.splitext(os.path.basename(old))[0]]))
    return s


def head_text(it):
    return " ".join(it.head)


def members(it):
    """The fields or variants of a type, as token tuples."""
    t, depth, out, now = it.tokens, 0, [], []
    for x in t:
        if x in ")]}":
            depth -= 1
        if depth >= 1 and not (depth == 1 and x == ","):
            now.append(x)
        elif now:
            out.append(tuple(now))
            now = []
        if x in "([{":
            depth += 1
    return out + ([tuple(now)] if now else [])


def member_names(it, only=None):
    out = set()
    for m in members(it):
        if only is not None and m not in only:
            continue
        k = 0
        while k < len(m) and m[k] == "#":
            depth = 0
            while k < len(m):
                depth += (m[k] == "[") - (m[k] == "]")
                k += 1
                if m[k - 1] == "]" and depth == 0:
                    break
        words = [w for w in m[k:] if re.match(r"[A-Za-z_]\w*$", w) and w not in ("pub", "crate", "super", "in", "ghost")]
        out |= set(words[:1])
    return out


def generic_owner(head):
    """Whether an impl is for every type: its type is one of its own parameters, or has no name."""
    trait, owner = regions._subject(head)
    i = head.index("impl")
    if owner is None:
        return True
    if i + 1 >= len(head) or head[i + 1] != "<":
        return False
    depth, params = 0, set()
    for k in range(i + 1, len(head)):
        depth += (head[k] == "<") - (head[k] == ">")
        if depth == 0:
            break
        if depth == 1 and head[k - 1] in ("<", ",") or head[k - 1] == "const":
            params.add(head[k])
    return owner in params


def signature(it):
    """An AnTT declaration up to its equations, and whether its body is seen from outside its file."""
    t = it.tokens
    try:
        at = t.index(it.name)
        end = t.index(it.name, at + 1)
    except ValueError:
        return t, True
    return t[:end], bool(set(t[:at]) & {"abbrev", "unfoldable", "data", "record", "axiom", "instance"}) or ":" not in t[:end]


def promises_of(c, side):
    """The promises that one changed item changed."""
    out, it = [], c.item
    old, new = c.old[0] if c.old else None, c.new[0] if c.new else None
    added, kind = not c.old, it.kind
    word = "added" if added else "deleted" if not c.new else "changed"
    in_new_impl = any((c.path, k) in side.changes and not side.changes[(c.path, k)].old for k in it.inside[-1:])

    def add(what, **k):
        out.append(Promise(c, what, **k))
    if kind == "fn":
        if old and new and len(c.old) == len(c.new) == 1:
            (s0, c0), (s1, c1) = regions.split_header(head_text(old)), regions.split_header(head_text(new))
            if s0 != s1:
                add("signature", names=[it.name], owner=it.owner, hidden=[it.owner] if it.trait else [])
            if c0 != c1:
                add("contract", names=[it.name], owner=it.owner, proofs=True, hidden=[it.owner] if it.trait else [])
            if old.body != new.body:
                before = s1.split(" fn ")[0].split() + s1.split()[:1]
                if "const" in before:
                    add("body of a const fn", names=[it.name], owner=it.owner, hidden=[it.name])
                elif "async" in before or re.search(r"- > .*\bimpl\b", s1):
                    add("body behind a hidden type", names=[it.name], owner=it.owner)
                elif "# [ inline" in s1:
                    add("inline body", names=[it.name], owner=it.owner)
        else:
            add("signature (%s)" % word, names=[it.name], owner=it.owner, added=added, hidden=[it.owner] if it.trait and not in_new_impl else [])
    elif kind == "type":
        names = {it.name}
        if old and new:
            a, b = set(members(old)), set(members(new))
            names |= member_names(old, a - b) | member_names(new, b - a)
            if "enum" in it.head:
                names |= member_names(old) | member_names(new)
        add("type (%s)" % word, names=names, hidden=[] if added and not it.owner else [it.name, it.owner], added=added)
    elif kind == "const":
        add("constant (%s)" % word, names=[it.name], hidden=[it.owner] if it.owner else [] if added else [it.name], added=added)
    elif kind == "trait":
        add("trait (%s)" % word, names=[it.name], hidden=[] if added else [it.name], added=added)
    elif kind == "impl" and it.trait:
        if generic_owner(it.head):
            add("impl of %s for many types (%s)" % (it.trait, word), names=[it.trait], pair=(it.trait, None),
                wild="an impl for many types changed")
        else:
            own = side.changes.get((c.path, "type " + str(it.owner)))
            i = it.head.index("for") if "for" in it.head else 0
            names = [it.trait, *FINDERS.get(it.trait, ())] if "<" in it.head[it.head.index("impl"):i] else []
            add("impl of %s for %s (%s)" % (it.trait, it.owner, word), names=names, pair=(it.trait, it.owner),
                hidden=[] if own and not own.old else [it.owner])
    elif kind == "impl" and old and new:
        add("impl header", hidden=[it.owner])
    elif kind == "use":
        public = it.head[0] == "pub"
        if it.glob:
            add("glob import (%s)" % word, wild="a glob import changes what any name may mean", scope=None if public else c.path)
        else:
            add("import (%s)" % word, names=[it.name], scope=None if public else c.path, added=added and public)
    elif kind == "macro":
        add("macro (%s)" % word, names=[it.name])
    elif kind == "mod":
        add("module (%s)" % word, names=[it.name], added=added, proofs=c.path.endswith(".antt"))
    elif kind == "ghost":
        words = [w for w in it.head if plain(w)]
        if it.owner:
            add("ghost code", names=[it.owner], hidden=[it.owner], proofs=True)
        else:
            add("ghost code", names=[it.name] if it.name else words[words.index("use") + 1:] if "use" in words else words,
                scope=c.path, proofs=True)
    elif kind == "antt":
        if old and new and len(c.old) == len(c.new) == 1:
            (s0, open0), (s1, open1) = signature(old), signature(new)
            add("AnTT definition" if s0 != s1 or open0 or open1 else "AnTT proof", names=[it.name], proofs=True,
                scope=None if s0 != s1 or open0 or open1 else c.path)
        else:
            add("AnTT definition (%s)" % word, names=[it.name], proofs=True, added=added)
    elif kind == "import":
        public = "pub" in it.head[:1]
        if it.glob:
            add("AnTT import", wild="an import of all names", scope=None if public else c.path, proofs=True)
        else:
            add("AnTT import", names=[w for w in it.names[1:] if re.search(r"\w", w)] or it.names, scope=None if public else c.path,
                proofs=True, added=added and public)
    elif kind == "other" and it.key.split(" / ")[-1].startswith("extern"):
        pass  # the head of a block of foreign functions, each of which is an item
    elif kind in ("attr", "call", "other"):
        add({"attr": "attribute of the whole file", "call": "macro call that writes items"}.get(kind, "unknown item"),
            wild={"attr": "an attribute of a whole file changed", "call": "a macro writes items here"}.get(kind, "an item that we can't read"),
            crate_only=kind == "attr", proofs=c.path.endswith(".antt"))
    if kind in ("attr", "impl", "trait") and it.inside == () and "macro_use" in it.head:
        add("macros", wild="#[macro_use]")
    return out


# ---------------------------------------------------------------------------------------------
# What an item reads


WORDS = {}


def words_of(it):
    """{word: [indexes]} of an item's tokens, with the words inside AnTT names."""
    if id(it) not in WORDS:
        if len(WORDS) > 60000:
            WORDS.clear()
        where = {}
        for i, x in enumerate(it.tokens):
            where.setdefault(x, []).append(i)
            if not plain(x):
                for w in pieces(x):
                    where.setdefault(w, []).append(-1)
        WORDS[id(it)] = (where, it)  # keeps the item, so that no other gets its id
    return WORDS[id(it)][0]


def names_it(it, name, owner=None, owners=()):
    """Whether an item names this. For a method of a type, not where another type is written before it."""
    where = words_of(it)
    if name not in where:
        if plain(name):
            return False
        return all(p in where for p in parts(name))
    if owner is None or it.kind in ("macro", "call", "antt", "ghost", "use", "import") or -1 in where[name]:
        return True
    t = it.tokens
    for i in where[name]:
        if i >= 3 and t[i - 1] == t[i - 2] == ":" and re.match(r"[A-Z]\w*$", t[i - 3]):
            other = it.owner if t[i - 3] == "Self" else t[i - 3]
            if other is not None and len(other) > 1 and other != owner and other not in owners:
                continue
        elif i >= 1 and t[i - 1] == "fn" and it.owner and it.owner != owner:
            continue
        return True
    return False


class Reads:
    """Finds readers in one merged tree."""

    def __init__(self, git, tree, crates, more):
        self.git, self.tree, self.crates = git, tree, crates
        self.more = more  # {path: [oid]}: both sides' versions of the files that git couldn't merge
        self.grepped, self.index_, self.proved, self.lookups, self.near, self.sets, self.links, self.passing, self.stems, self.stepped = {}, None, None, {}, {}, {}, {}, {}, {}, {}
        self.brings, self.import_words = {}, {}

    def files_with(self, names, antt=True):
        names = sorted(n for n in names if n)
        if not names:
            return []
        key = (tuple(names), antt)
        if key not in self.grepped:
            # An operator's name is looked for by its longest word, and one without a word in all AnTT files
            hard = [max(re.findall(r"\w+", n), key=len, default=None) for n in names]
            paths, found = self.index(), {p for p in self.more if p.endswith(SPLIT)}
            for w in hard:
                for oid in self.git.holders.get(word_hash(w), ()) if w else ():
                    found.update(paths.get(oid, ()))
            if None in hard:
                found.update(p for ps in paths.values() for p in ps if p.endswith(".antt"))
            self.grepped[key] = sorted(p for p in found if antt or not p.endswith(".antt"))
        return self.grepped[key]

    def index(self):
        """{blob: paths} of the files that items are read from."""
        if self.index_ is None:
            self.index_ = {}
            for p, (mode, oid) in self.git.files(self.tree).items():
                if p.endswith(SPLIT) and mode != "120000" and not p.startswith("antt/mathlib/"):
                    self.index_.setdefault(oid, []).append(p)
            self.git.index(self.index_)
        return self.index_

    def items(self, path):
        files = self.git.files(self.tree)
        if path not in self.more and files[path][0] == "120000":
            return
        for oid in self.more.get(path) or [files[path][1]]:
            yield from self.git.items(path, oid)

    def naming(self, path, names, keys=None):
        """The items of a file that have one of these words."""
        names = keys or {key_of(n) for n in names}
        files, seen = self.git.files(self.tree), set()
        for oid in self.more.get(path) or [files[path][1]] if path in self.more or files[path][0] != "120000" else ():
            key = (oid, os.path.splitext(path)[1])
            if key not in self.git.by_word:
                self.git.by_word[key] = [(it, frozenset({w for x in set(it.tokens) for w in (x, *pieces(x))} | {it.owner})) for it in self.git.items(path, oid)]
            for it, words in self.git.by_word[key]:
                if id(it) not in seen and not names.isdisjoint(words):
                    seen.add(id(it))
                    yield it

    def in_scope(self, it, path, name, origin):
        """Whether this item can mean by `name` what the file `origin` calls so, outside of any type. Without an
        import, a glob, a path or a dot, it can't. The library's names may come from the prelude."""
        if path == origin:
            return True
        where, t = words_of(it).get(name, (-1,)), it.tokens
        from_antt, to_antt = origin.endswith(".antt"), path.endswith(".antt")
        near = self.imports(path)
        if not from_antt and not to_antt:
            if it.kind in ("macro", "use") or "use" in t or (self.crates.of(origin) or "").startswith("rattle/library/"):
                return True
            if any(i == -1 or i >= 2 and t[i - 1] == t[i - 2] == ":" for i in where):
                return True
            return any((x.glob or name == x.name or name in x.names) and x.inside == it.inside[:len(x.inside)] for x in near if x.kind == "use")
        if not from_antt:  # AnTT names a crate's functions by the crate, or as an import does
            home = self.crates.of(origin)
            if home is None or home == self.crates.of(path) or self.has_word(path, self.crates.name[home]):
                return True
        if from_antt:
            if path.endswith(".rs") or not to_antt and it.kind != "ghost" and not GHOST & set(it.tokens):
                return False
            if self.linked(origin) is not None and path not in self.linked(origin):
                return False
        need = parts(name)
        if from_antt and self.linked(origin) is not None:
            named, ways = self.brought(path, name, origin)
            return named or any("." in x and need[-1] in x and not ways.isdisjoint(re.findall(r"\w+", x)) for x in t) or any(
                i >= 2 and t[i - 1] == "." and t[i - 2] in ways for i in where)
        for x in near:
            if x.kind in ("import", "ghost") and (x.glob or "*" in x.head and "use" in x.head or all(w in self.words_in_import(x) for w in need)):
                return True
        return any("." in x and need[-1] in x for x in t) or any(i >= 1 and t[i - 1] == "." for i in where if i >= 0)

    def brought(self, path, name, origin):
        """Whether an import of the file brings this name from that AnTT file, or from one that passes it on, and
        the words that may stand before a dot for these."""
        key = (path, name, origin)
        if key not in self.brings:
            named, ways, need = False, set(self.stems[origin]), parts(name)
            for x in self.imports(path):
                words = self.words_in_import(x)
                if x.kind not in ("import", "ghost") or ways.isdisjoint(words):
                    continue
                named = named or x.glob or "*" in x.head and "use" in x.head or all(w in words for w in need)
                ways |= {x.name} if x.name else set()
                ways |= {x.tokens[i + 1] for i, w in enumerate(x.tokens[:-1]) if w == "as"}
            self.brings[key] = named, ways
        return self.brings[key]

    def words_in_import(self, x):
        if id(x) not in self.import_words:
            self.import_words[id(x)] = frozenset(w for t in x.tokens for w in (t, *pieces(t)))
        return self.import_words[id(x)]

    def linked(self, origin):
        """The files that may reach a name of this one, or None for all. Each has the module's name in it, or
        that of a module that passes the name on. A library's root is named by the library, so we can't tell."""
        if origin not in self.links:
            seen, todo, out, stems = {origin}, [origin], {origin}, set()
            while todo and out is not None:
                at = todo.pop()
                stem = os.path.splitext(os.path.basename(at))[0]
                if stem == "Lib" or len(out) > MOST_FILES:
                    out = None
                    break
                stems.add(max(re.findall(r"\w+", stem), key=len, default=stem))
                for path in self.files_with({stem}, antt=True):
                    if not path.endswith(".rs"):
                        out.add(path)
                        if path.endswith(".antt") and path not in seen and set(re.findall(r"\w+", stem)) <= self.passed_on(path):
                            seen.add(path)
                            todo.append(path)
            self.links[origin], self.stems[origin] = out, stems
        return self.links[origin]

    def passed_on(self, path):
        """The words of the lines with which an AnTT file passes on names that it doesn't make."""
        oid = self.git.files(self.tree)[path][1]
        if oid not in self.passing:
            lines = re.findall(r"^[ \t]*pub[ \t]+(?:from\b.*|(?:use|open|mod)\b.*(?:\bas\b|\*).*)", self.git.text(oid), re.M)
            self.passing[oid] = set(re.findall(r"\w+", " ".join(lines)))
        return self.passing[oid]

    def source(self, path):
        return "\n".join(self.git.text(oid) for oid in self.more.get(path) or [self.git.files(self.tree)[path][1]])

    def imports(self, path):
        if path not in self.near:
            self.near[path] = [x for x in self.items_at(path) if x.kind in ("use", "import") or x.kind == "ghost" and x.owner is None]
        return self.near[path]

    def has_word(self, path, word):
        return any(word_hash(word) in self.words_in(oid) for oid in self.more.get(path) or [self.git.files(self.tree)[path][1]])

    def words_in(self, oid):
        if oid not in self.sets:
            if oid not in self.git.words:
                self.git.index([oid])
            self.sets[oid] = frozenset(self.git.words[oid])
        return self.sets[oid]

    def sees(self, it, path, name, owner, origin, owners=()):
        return names_it(it, name, owner, owners) and (owner is not None or origin is None or self.in_scope(it, path, name, origin))

    def spread(self, p):
        """Names through which an item may read the promise without naming it: {name: {(owner, file)}}, and why
        that can't be said, or None. A macro, an alias or a constant passes a function on. A type is passed on by
        each signature, field, alias and constant that names it. The file is where a name of no type is from."""
        if p.spread_ is not None:
            return p.spread_
        home, imported = self.home(p), p.change.item.kind == "import"
        types, values = {}, {}
        for n in p.hidden:
            types.setdefault(n, set()).add((None, home if n == p.change.item.name else None))
        if not p.scope and not p.added:
            for n in p.names:
                values.setdefault(n, set()).add((p.owner, home if (n == p.change.item.name or imported) and not p.owner else None))
        found = {n: set(v) for n, v in types.items()}
        fresh = [(True, n, o) for n, v in types.items() for o in v] + [(False, n, o) for n, v in values.items() for o in v]
        seen, rounds, wild, may = set(fresh), 0, None, {}
        while fresh and not wild:
            rounds += 1
            now, fresh = fresh, []
            for is_type, n, o in now:
                steps, calls = self.steps(is_type, n, o, p.proofs)
                if len(found) > MOST_NAMES or steps is None or rounds > 12:
                    wild = "too much may use it to name each"
                    break
                for path, it, to_type, name, to, goes_on in steps:
                    if path not in may:
                        may[path] = self.crates.reaches(self.crates.of(path), p.change.crate, path, p.change.path)
                    if not may[path] or it is p.change.item:
                        continue
                    found.setdefault(name, set()).add(to)
                    if goes_on and (to_type, name, to) not in seen:
                        seen.add((to_type, name, to))
                        fresh.append((to_type, name, to))
                for path, reason in calls:
                    c = self.crates.of(path)
                    if self.crates.reaches(c, p.change.crate, path, p.change.path):
                        p.calls.setdefault((c, None if c else path), reason)
        p.spread_ = (found, wild)
        return p.spread_

    def steps(self, is_type, n, o, proofs):
        """What passes on one name, the same for each promise: [(file, item, whether as a type, name, (owner, file),
        whether to go on from there)] and [(file, why) of macro calls], or None if too many files have the word."""
        key = (is_type, n, o, proofs)
        if key in self.stepped:
            return self.stepped[key]
        out, calls = [], []
        self.stepped[key] = out, calls
        paths = self.files_with({n}, antt=proofs)
        if o[1] and o[1].endswith(".antt") and self.linked(o[1]) is not None:
            paths = [x for x in paths if x in self.linked(o[1])]
        if len(paths) > MOST_FILES:
            self.stepped[key] = None, calls
            return self.stepped[key]
        dot = re.compile(r"\.\s*[^\s.]*" + re.escape(parts(n)[-1]))
        for path in paths:
            if o[0] is None and o[1] and o[1].endswith(".antt") and path != o[1] and self.linked(o[1]) is not None:
                if path.endswith(".rs") or not self.brought(path, n, o[1])[0] and not dot.search(self.source(path)):
                    continue
            for it in self.naming(path, {n}):
                if not self.sees(it, path, n, *o) and not (is_type and it.owner == n and "Self" in it.head):
                    continue
                here = None if it.owner else path

                def give(name, *to):
                    if name:
                        out.append((path, it, is_type, name, to, True))
                if it.kind == "macro" or it.kind == "use" and it.names and it.name != it.names[-1]:
                    give(it.name, None, None if it.kind == "macro" else path)
                elif it.kind == "const":
                    give(it.name, None, here)
                elif it.kind == "call":
                    calls.append((path, "%s has a macro that writes items from it" % path))
                elif it.kind == "antt" and proofs:
                    sig, is_open = signature(it)
                    if is_open or key_of(n) in sig or n in sig:
                        give(it.name, None, path)
                elif it.kind == "ghost" and proofs and it.owner:
                    give(it.owner, None, None)
                elif is_type and it.kind == "fn" and (n in it.head or "Self" in it.head):
                    out.append((path, it, False, it.name, (it.owner, here), True))
                elif is_type and it.kind in ("type", "trait"):
                    give(it.name, None, here)
                    give(it.owner, None, None)
                    for m in members(it):
                        if n in m:
                            for x in member_names(it, {m}):
                                out.append((path, it, True, x, (None, None), False))
        return self.stepped[key]

    def home(self, p):
        """The file that a changed item's name is from, if it is no type's member."""
        it, path = p.change.item, p.change.path
        if it.kind == "mod" and it.owner is None:
            if not path.endswith(".antt"):
                return path
            up, stem = os.path.dirname(path), os.path.splitext(os.path.basename(path))[0]
            return "/".join(x for x in (up, "" if stem == "Lib" else stem, it.name + ".antt") if x)
        return path if it.owner is None and it.kind in ("fn", "type", "const", "trait", "antt", "import") else None

    def why(self, it, path, crate, p, old_path=None):
        """(level, reason) if the item reads the promise: "named", or "unknown" if it only may."""
        c = p.change
        paths = {path, old_path or path}
        if p.scope and p.scope not in paths:
            up = os.path.splitext(p.scope)[0] + "/"
            if not (path.startswith(up) and (path.endswith(".antt") or any(x.glob and "super" in x.names for x in self.imports(path)))):
                return None
        if not self.crates.reaches(crate, c.crate, path, c.path) or p.crate_only and crate != c.crate:
            return None
        if c.item.kind == "antt" and not path.endswith(".antt") and not (it.kind == "ghost" or GHOST & set(it.tokens)):
            return None  # only clauses, ghost code and AnTT files can name it
        if c.path in paths and (c.key in it.inside):
            return "named", "is inside it"
        if p.pair and it.kind == "impl" and it.trait == p.pair[0] and (p.pair[1] in (None, it.owner) or generic_owner(it.head)):
            return "named", "is an impl of the same trait for the same type"
        if it.owner and it.owner in p.names | p.hidden and it.kind != "impl":
            return "named", "is a member of %s" % it.owner
        home = self.home(p)
        if home in paths:
            home = path  # a renamed file is still the same one
        aliases = {n for n, v in (p.spread_ or ({}, None))[0].items() if any(o is None for o, _ in v)} if p.owner else ()
        for n in sorted(p.names):
            if self.sees(it, path, n, p.owner, home if n == c.item.name or c.item.kind == "import" else None, aliases):
                return "named", "names %s" % n
        if p.wild:
            return "unknown", p.wild
        if p.hidden or p.names:
            found, wild = self.spread(p)
            if p.keys is None:
                p.keys = {}
                for n in found:
                    p.keys.setdefault(key_of(n), []).append(n)
            for n in sorted(n for w in p.keys.keys() & words_of(it).keys() for n in p.keys[w]):
                if any(self.sees(it, path, n, *o) for o in found[n]):
                    return ("named", "names %s" % n) if n in p.hidden else ("unknown", "may use %s through %s" % ("/".join(sorted(p.hidden or p.names)), n))
            if wild:
                return "unknown", wild
            for (c, only), reason in p.calls.items():
                if path == only or c and crate and self.crates.reaches(crate, c, path):
                    return "unknown", reason
        return None

    def items_at(self, path):
        return list(self.items(path)) if path in self.git.files(self.tree) or path in self.more else []

    def has_proofs(self, crate):
        if self.proved is None:
            self.proved = {self.crates.of(os.path.dirname(p) + "/x") for p in self.git.files(self.tree) if p.endswith(".antt")}
        return crate is not None and crate in self.proved

    def lookup(self, side):
        """Which promises of a side an item may read, before why() looks closer: ({word: promises}, the rest)."""
        if side not in self.lookups:
            by, rest = {}, []
            for p in side.promises:
                found, wild = self.spread(p) if p.names or p.hidden else ({}, None)
                names = p.names | p.hidden | set(found) | ({p.pair[0]} if p.pair else set())
                if p.wild or wild or p.calls:
                    rest.append(p)
                else:
                    for n in names:
                        by.setdefault(key_of(n), []).append(p)
            self.lookups[side] = by, rest
        return self.lookups[side]

    def candidates(self, it, path, side):
        by, rest = self.lookup(side)
        out, seen = list(rest), {id(p) for p in rest}
        for w in {*words_of(it), it.owner, it.trait}:
            for p in by.get(w, ()):
                if id(p) not in seen:
                    seen.add(id(p))
                    out.append(p)
        if it.inside:
            out += [p for p in side.promises if id(p) not in seen and p.change.key in it.inside]
        return out


# ---------------------------------------------------------------------------------------------
# One merge


class Result:
    def __init__(self, a, b):
        self.a, self.b = a, b
        self.collisions, self.equal, self.disputed, self.again, self.notes, self.checked = [], [], [], [], [], []
        self.tree, self.rows, self.whole, self.known = None, {}, set(), {}

    def put(self, row):
        """Adds an item to check again. Of a crate that has to be checked whole, for all that is needed, the first
        ones are enough."""
        crate, needs = row["crate"], tuple(sorted(row["needs"]))
        if crate and row["level"] == "unknown":
            n = self.rows[crate, needs] = self.rows.get((crate, needs), 0) + 1
            if n > MOST_ROWS:
                self.whole.add(crate)
                self.known.setdefault(crate, set()).update(needs)
                return
        if crate and row["level"] == "named" and set(needs) <= self.known.get(crate, set()):
            return
        self.again.append(row)

    def is_done(self, crate):
        return len(self.known.get(crate, ())) == 2

    def add(self, level, reader, place, crate, promise, side, reason, needs, full=None):
        self.put({"level": level, "who": reader, "item": place, "full": full or place, "crate": crate, "reason": reason, "promise": promise.what,
                           "of": promise.change.place, "by": side.label, "needs": needs})

    def status(self):
        if self.collisions or self.disputed:
            return "COLLISION"
        if any(r["level"] == "unknown" for r in self.again):
            return "UNKNOWN, CHECK THE WHOLE CRATE"
        return "CHECK AGAIN" if self.again else "MERGES"


def merge(git, base, a_tree, a_label, b_tree, b_label):
    """Checks two trees against their base."""
    code, out = git.run("merge-tree", "--write-tree", "--name-only", "-z", "--no-messages", "--merge-base=" + base, a_tree, b_tree, ok=(0, 1))
    rows = out.decode("utf-8", "surrogateescape").split("\0")
    tree, conflicted = rows[0], sorted({r for r in rows[1:] if r})
    crates = Crates(git, tree)
    A, B = side_of(git, base, a_tree, a_label, crates), side_of(git, base, b_tree, b_label, crates)
    r = Result(A, B)
    r.git_conflicts, r.crates = conflicted, crates

    # 1 and 2: did both write the same item, and is it the same anyway?
    keep_a = set()
    for key in sorted(set(A.changes) & set(B.changes)):
        x, y = A.changes[key], B.changes[key]
        if same(x.new, y.new):
            r.equal.append({"item": x.place, "by": "tokens"})
            continue
        row = {"item": x.place, "a": where(git, A, x), "b": where(git, B, y), "why": "both changed it"}
        if not x.new or not y.new:
            row["why"] = "%s deleted it and %s changed it" % ((A if not x.new else B).label, (B if not x.new else A).label)
        elif mir_can_tell(x, y):
            row.update(key=key, crate=x.crate)
            r.disputed.append(row)
            keep_a.add(key)
            continue
        r.collisions.append(row)
        keep_a.add(key)

    # The text: git's, or if git can't, ours by items
    changed, more = {}, {}
    both = sorted(set(A.files) & set(B.files))
    for old in both:
        (na, _, fa), (nb, _, fb) = A.files[old], B.files[old]
        if na != nb and old not in (na, nb):
            r.collisions.append({"item": old, "a": na, "b": nb, "why": "both renamed the file, to different names"})
            continue
        new = nb if na == old else na
        if fa is None or fb is None or fa == fb:
            continue
        if old.endswith(SPLIT) and "120000" not in (fa[0], fb[0]):
            want = expected(git, base, old, fa, fb, keep_a)
            have = git.files(tree).get(new)
            if new not in conflicted and have and holds(git, new, have[1], want):
                continue
            text = weave(git, base, old, fa, fb, keep_a)
            if text is not None:
                oid = git.store(text)
                if holds(git, new, oid, want):
                    changed[new] = (fa[0], oid)
                    if new in conflicted:
                        r.notes.append("%s: git calls this a conflict; put together by items" % new)
                    else:
                        r.notes.append("%s: git merges this without a word, but would lose or double an item; put together by items" % new)
                    continue
            if not any(c["item"].startswith(old + ": ") for c in r.collisions + r.disputed):
                r.collisions.append({"item": new, "a": na, "b": nb, "why": "no item was changed by both, but we can't put the texts together"})
            changed[new] = fa
            more[new] = [fa[1], fb[1]]
        elif new in conflicted:
            r.collisions.append({"item": new, "a": na, "b": nb, "why": "git can't merge this file, and it has no items that we know"})
    seen = {c["item"].split(": ")[0] for c in r.collisions + r.disputed}
    for path in conflicted:
        old = A.old_name.get(path) or B.old_name.get(path) or path
        if path not in changed and not {path, old} & seen and path not in more:
            if old in A.files and old in B.files and (A.files[old][2] is None or B.files[old][2] is None):
                gone, kept = (A, B) if A.files[old][2] is None else (B, A)
                if gone is kept or not [c for c in kept.changes if c[0] == old] and old.endswith(SPLIT):
                    changed[old] = None  # only comments or spaces changed in a file that the other deleted
                    r.notes.append("%s: deleted by %s; %s changed only comments in it" % (old, gone.label, kept.label))
                    continue
            r.collisions.append({"item": path, "a": A.label, "b": B.label, "why": "git can't merge this file"})
    r.tree = git.with_files(tree, changed)

    # 3: does one side read what the other promised?
    find = Reads(git, r.tree, crates, more)
    contested = keep_a
    for w, s in ((A, B), (B, A)):
        proved = [c for c in w.changes.values() if c.item.kind == "fn"]
        w_antt = {c.crate for c in w.changes.values() if c.path.endswith(".antt")}
        for key, c in sorted(s.changes.items()):
            if key in contested or key in w.changes:
                continue
            if not c.new:
                continue
            path = s.files[c.path][0]
            hits, tried, full = {}, 0, "%s: %s" % (path, c.key)
            for it in c.new:
                for p in find.candidates(it, path, w):
                    if p.change.item.kind in ("use", "import") and it.kind in ("use", "import") and not p.wild and p.change.path != c.path:
                        continue  # an import doesn't read a private import of another file
                    if len(hits) and tried > MOST_ROWS * 4:
                        break  # it has to be checked again, whatever the others say
                    tried += 1
                    got = find.why(it, path, c.crate, p, c.path)
                    if got and (got[0], p.what) not in hits:
                        hits[(got[0], p.what)] = (got, p)
            named = [h for h in hits.values() if h[0][0] == "named"]
            # The row that we show may be of a signature, when a contract changed as well
            all_needs = ["proofs", "types"] if tried > MOST_ROWS * 4 else sorted({n for _, p in hits.values() for n in needs(p, c, find)})
            for (level, reason), p in named or list(hits.values())[:1]:
                r.add(level, s.label, c.place, c.crate, p, w, reason, all_needs, full)
            # A proof is about a function's body, too.
            if c.path.endswith(".antt") and not named:
                link = next((f for f in proved if f.crate == c.crate and any(names_it(it, f.item.name) for it in c.new)), None)
                body = link or next((f for f in proved if f.crate == c.crate), None)
                if body:
                    p = Promise(body, "body, which proofs are about", proofs=True)
                    r.add("named" if link else "unknown", s.label, c.place, c.crate, p, w,
                          "names %s" % body.item.name if link else "is AnTT in the crate of changed code", ["proofs"])
            elif c.item.kind == "fn" and c.crate in w_antt and not named and not any(h[0][0] == "unknown" for h in hits.values()):
                spec = next(x for x in w.changes.values() if x.crate == c.crate and x.path.endswith(".antt"))
                p = Promise(spec, "AnTT files of the crate", proofs=True)
                r.add("unknown", s.label, c.place, c.crate, p, w, "its proof may use the changed AnTT", ["proofs"])
        for old in w.files:
            twin = OVER + old[len("rattle/"):] if not old.startswith(OVER) else logical(old)
            if twin != old and twin in s.files and w is A:
                p = Promise(Change(old, "the file", [], [regions.Item(key="", kind="file", head=())], crates.of(old)), "file")
                r.add("unknown", s.label, twin, crates.of(old), p, w, "a file in over/ stands in for one that the other side changed", ["types", "proofs"])
    standing(r, find)
    return r


def standing(r, find):
    """Items that neither side changed and that read a changed promise of each."""
    def reach(s):
        names, wild = {}, []
        for p in s.promises:
            found, broad = find.spread(p) if p.names or p.hidden else ((), None)
            if (p.wild or broad) and not p.scope:
                wild.append(p)
            for n in p.names | p.hidden | set(found):
                names.setdefault(n, []).append(p)
        for c in s.changes.values():  # proofs read bodies
            if c.item.kind == "fn" and find.has_proofs(c.crate):
                names.setdefault(c.item.name, []).append(Promise(c, "body, which proofs are about", names=[c.item.name], owner=c.item.owner, proofs=True))
        keys = {}
        for n in names:
            keys.setdefault(key_of(n), []).append(n)
        return names, wild, keys
    if not all(s.promises or s.changes for s in (r.a, r.b)):
        return
    few = min(r.a, r.b, key=lambda s: len(s.promises))
    first = reach(few)
    if not first[0] and not first[1]:
        return
    rest = reach(r.b if few is r.a else r.a)
    (na, wa, ka), (nb, wb, kb) = (first, rest) if few is r.a else (rest, first)
    if not (na or wa) or not (nb or wb):
        return
    fa, fb = set(find.files_with(na)), set(find.files_with(nb))
    pa, pb = (set(find.files_with([n for n, ps in names.items() if any(not p.what.startswith("body, which") for p in ps)])) for names in (na, nb))
    # What can't be named: each crate that sees it and reads a promise of the other side, once
    told, both = set(), set(ka)
    for other, side in ((pb, r.a), (pa, r.b)):
        crates = {find.crates.of(path) for path in other} - {None}
        for p in side.promises:
            for (c, _), reason in p.calls.items():
                for crate in crates - told if c else ():
                    if find.crates.reaches(crate, c):
                        told.add(crate)
                        r.put({"level": "unknown", "who": "neither branch", "item": "%s: any item" % (crate or "files in no crate"), "full": "%s: any" % crate, "crate": crate,
                                        "standing": True, "reason": reason, "promise": p.what, "of": p.change.place, "by": side.label,
                                        "needs": needs(p, None, find, crate)})
    for wild, other, side in ((wa, pb, r.a), (wb, pa, r.b)):
        for p in {(p.change.crate, p.crate_only): p for p in wild}.values():
            for crate in {find.crates.of(path) for path in other}:
                if crate not in told and find.crates.reaches(crate, p.change.crate, p.change.path, p.change.path) and not (p.crate_only and crate != p.change.crate):
                    told.add(crate)
                    r.put({"level": "unknown", "who": "neither branch", "item": "%s: any item" % (crate or "files in no crate"), "full": "%s: any" % crate, "crate": crate,
                                    "standing": True, "reason": p.wild or find.spread(p)[1], "promise": p.what, "of": p.change.place, "by": side.label,
                                    "needs": needs(p, None, find, crate)})
    for path in sorted(fa & fb):
        crate = find.crates.of(path)
        if r.is_done(crate):
            continue
        old = r.a.old_name.get(path) or r.b.old_name.get(path) or path
        antt = path.endswith(".antt")
        for it in find.naming(path, na, both):
            if (old, it.key) in r.a.changes or (old, it.key) in r.b.changes or it.kind in ("use", "import", "mod"):
                continue
            words = words_of(it)
            got, cut = [], False
            for names, keys in ((na, ka), (nb, kb)):
                best = None
                seen = set()
                near = [n for w in words for n in keys.get(w, ())]
                cut = cut or any(p.what == "contract" for n in near for p in names[n])
                for n in near:
                    for p in names[n]:
                        if id(p) in seen or p.what.startswith("body, which") and not antt:
                            continue
                        seen.add(id(p))
                        if p.what.startswith("body, which"):
                            w = ("named", "names %s" % n) if p.change.crate == crate and names_it(it, n) else None
                        else:
                            w = find.why(it, path, crate, p)
                        if w and (best is None or best[0][0] == "unknown" and w[0] == "named"):
                            best = (w, p)
                        if best and (best[0][0] == "named" or len(seen) > MOST_ROWS):
                            break  # "unknown" asks for no less than "named"
                    if best and (best[0][0] == "named" or len(seen) > MOST_ROWS):
                        cut = cut or len(seen) > MOST_ROWS
                        break
                got.append(best)
                if not best:
                    break
            if not all(got):
                continue
            if all(p.what.startswith("body, which") or p.added and not p.hidden for _, p in got):
                continue  # two bodies: each has its own proof
            (w1, p1), (w2, p2) = got
            level = "named" if w1[0] == w2[0] == "named" else "unknown"
            place = "%s: %s" % (path, short(it.key))
            r.put({"level": level, "who": "neither branch", "item": place, "full": "%s: %s" % (path, it.key), "crate": crate, "standing": True,
                            "reason": "%s; and %s" % (w1[1], w2[1]), "promise": "%s, %s" % (p1.what, p2.what),
                            "of": p1.change.place + " | " + p2.change.place, "by": "both",
                            "needs": ["proofs", "types"] if cut else sorted(set(needs(p1, None, find, crate, antt)) | set(needs(p2, None, find, crate, antt)))})


def needs(p, c, find, crate=None, antt=False):
    crate, antt = (c.crate, c.path.endswith(".antt")) if c else (crate, antt)
    if antt:
        return ["proofs"]
    if p.proofs:
        return ["types", "proofs"] if find.has_proofs(crate) or p.what == "contract" else ["types"]
    return ["types", "proofs"] if find.has_proofs(crate) else ["types"]


def where(git, side, c):
    new, _, b = side.files[c.path]
    if not c.new or not b:
        return "%s: deleted" % side.label
    return "%s: %s:%d" % (side.label, new, git.text(b[1]).count("\n", 0, c.new[0].start) + 1)


GHOST = set(regions.CLAUSE_WORDS)
BUILD_WORDS = re.compile(r"cfg|debug_assert\w*|env|option_env|include\w*|line|file|column|module_path|target\w*$")


def mir_can_tell(x, y):
    """Whether equal MIR means that two versions of a function say the same. MIR has no clauses, no ghost code and
    nothing that `cfg` left out, so those have to be equal, or absent."""
    if len(x.new) != 1 or len(y.new) != 1:
        return False
    a, b = x.new[0], y.new[0]
    if a.kind != "fn" or a.head != b.head or not a.body:
        return False
    return not any(w in GHOST or w == "#" or BUILD_WORDS.fullmatch(w) for w in a.body + b.body + a.head if w != "spec")


def expected(git, base, path, fa, fb, keep_a):
    """{key: tokens} that the merged file has to have."""
    fo = git.files(base).get(path)
    o, a, b = (table(git.items(path, f[1])) if f else {} for f in (fo, fa, fb))
    want = {}
    for key in {**o, **a, **b}:
        x, y, z = o.get(key, []), a.get(key, []), b.get(key, [])
        v = y if (path, key) in keep_a or same(x, z) else z
        if v:
            want[key] = [i.tokens for i in v]
    return want


def holds(git, path, oid, want):
    return {k: [i.tokens for i in v] for k, v in table(git.items(path, oid)).items()} == want


def weave(git, base, path, fa, fb, keep_a):
    """A's text with B's changed items put in, or None. The result is only used if holds() accepts it."""
    fo = git.files(base).get(path)
    ta, tb = git.text(fa[1]), git.text(fb[1])
    ia, ib = git.items(path, fa[1]), git.items(path, fb[1])
    o = table(git.items(path, fo[1])) if fo else {}
    a, b = table(ia), table(ib)

    def lead(items, text):
        """Where each item starts with its comments: after whatever comes before it."""
        ends = sorted({i.end for i in items} | {0} | {i.end for i in items})
        out = {}
        for i in items:
            before = max((e for e in ends if e <= i.start), default=0)
            out[id(i)] = before
        return out
    la, lb = lead(ia, ta), lead(ib, tb)
    edits, lists = [], {}

    def module(it):
        """What `from M use` lines have in common, or None for another item."""
        return it.head[:it.head.index("use") + 1] if it.kind == "import" and "from" in it.head[:2] and "use" in it.head and not it.glob else None
    lines = {}
    for i in ia:
        if module(i):
            lines.setdefault(module(i), []).append(i)
    order = [i.key for i in ib]
    for key in {**o, **b}:
        x, y, z = o.get(key, []), a.get(key, []), b.get(key, [])
        if same(x, z) or (path, key) in keep_a or same(y, z):
            continue
        if len(y) > 1 or len(z) > 1:
            return None
        kind = (z or y)[0].kind
        m = module((z or y)[0])
        if m in lines and not (y and z):  # a name more or less in a list that A has
            lists.setdefault(m, [list(lines[m]), []])
            if y:
                lists[m][0] = [i for i in lists[m][0] if i.key != key]
            else:
                lists[m][1].append(z[0])
            continue
        if y and z:
            if kind in ("impl", "trait", "mod", "use"):
                return None
            edits.append((y[0].start, y[0].end, tb[z[0].start:z[0].end]))
        elif y:
            if kind in ("impl", "trait", "mod") and "{" in y[0].head or kind == "use" and "{" in ta[y[0].start:y[0].end]:
                return None
            edits.append((la[id(y[0])], y[0].end, ""))
        elif z:
            it = z[0]
            if it.inside and it.inside[-1] not in a and it.inside[-1] in b:
                continue  # goes in with its new block
            if kind == "use":
                text = "\n" + ("    " if it.inside else "") + use_line(it)
            else:
                end = it.end
                if kind in ("impl", "trait", "mod") and "{" in it.head:
                    end = matching(tb, it)
                text = tb[lb[id(it)]:end]
            # after the nearest item before it that A has too, in the same block
            at = None
            for k in reversed(order[:order.index(key)]):
                if k in a and a[k][0].inside == it.inside and b[k][0].inside == it.inside:
                    prev = a[k][-1]
                    at = matching(ta, prev) if prev.kind in ("impl", "trait", "mod") and "{" in prev.head else prev.end
                    break
            if at is None:
                if it.inside:
                    if it.inside[-1] not in a:
                        return None
                    at = a[it.inside[-1]][0].end
                else:
                    at = la[id(ia[0])] if ia else len(ta)
                text = text if text.startswith("\n") else "\n" + text
            edits.append((at, at, text))
    for m, (kept, new) in lists.items():
        spans = sorted({(i.start, i.end) for i in lines[m]})
        for k, (start, end) in enumerate(spans):
            names = [" ".join(i.head[len(m):]) for i in kept if i.start == start] + ([" ".join(i.head[len(m):]) for i in new] if k == 0 else [])
            edits.append((start, end, "%s %s\n" % (" ".join(m), ", ".join(names)) if names else ""))
    edits.sort(key=lambda e: (e[0], e[1]))
    out, at = [], 0
    for s, e, text in edits:
        if s < at:
            return None
        out.append(ta[at:s] + text)
        at = e
    return "".join(out) + ta[at:]


def use_line(it):
    words = list(it.head)
    path = words[words.index("use") + 1]
    alias = "" if it.glob or path.split("::")[-1] == it.name else " as %s" % it.name
    return "%s %s%s;" % (" ".join(words[:words.index("use") + 1]), path if "*" in path or not it.glob else path, alias)


def matching(text, it):
    depth, at = 0, it.start
    for tok, s, e in regions.tokens_of(text[at:]):
        if tok == "{":
            depth += 1
        elif tok == "}":
            depth -= 1
            if depth == 0:
                return at + e
    return len(text)


# ---------------------------------------------------------------------------------------------
# Checks with the compiler, only for what was found


def mir_records(data):
    """{(id, name): bytes} of a file of the `mir` step, or None if it isn't laid out as we know it. An id is a hash
    of the item's path (compiler/base/src/item.rt). The layout is that of compiler/cli/src/disk.rt and
    compiler/encoding: a header line, the versions, the limits (12 bytes), then two lists, what follows
    them, and a checksum."""
    def number(i):
        return (data[i], i + 1) if data[i] < 255 else (int.from_bytes(data[i + 1:i + 5], "little"), i + 5)
    try:
        i = data.index(b"\n") + 1
        i += 8 + int.from_bytes(data[i:i + 8], "little") + 12
        out = {}
        for _ in ("functions", "declarations"):
            count, i = number(i)
            for _ in range(count):
                ident = data[i:i + 8]
                size, i = number(i + 8)
                name = data[i:i + size].decode()
                i += size
                size = int.from_bytes(data[i:i + 4], "little")
                if (ident, name) in out:
                    return None
                out[(ident, name)] = data[i + 4:i + 4 + size]
                i += 4 + size
        if i > len(data) - 8:
            return None
        out[(b"", "")] = data[i:-8]  # what follows the lists, compared as it is
        return out
    except (ValueError, IndexError, UnicodeDecodeError):
        return None


class Compiler:
    """Runs steps for crates of git's trees. An output is found again, within one --work folder, by all that it
    was made from: the compiler, the words, the crate's files and the contents of the interfaces below."""

    def __init__(self, git, rattle, work):
        self.git, self.rattle, self.work, self.count = git, rattle, work, 0
        with open(rattle, "rb") as f:
            self.own = hashlib.file_digest(f, "sha256").hexdigest()
        self.own += os.environ.get("RATTLE_REAL", "")
        os.makedirs(os.path.join(work, "made"), exist_ok=True)

    def sources(self, tree, crates, crate):
        """{path: (mode, blob)} of one crate, with what its links lead to."""
        files, seen = self.git.files(tree), {}
        todo = [p for p in files if p.startswith(crate + "/") and not p.endswith(".antt") and crates.of(p) == crate]
        while todo:
            p = todo.pop()
            if p in seen or p not in files:
                continue
            mode, oid = seen[p] = files[p]
            if mode == "120000":
                goal = os.path.normpath(os.path.join(os.path.dirname(p), self.git.text(oid)))
                todo += [goal] if goal in files else [q for q in files if q.startswith(goal + "/")]
        return seen

    def lay_out(self, at, sources):
        for p, (mode, oid) in sources.items():
            to = os.path.join(at, p)
            os.makedirs(os.path.dirname(to), exist_ok=True)
            if os.path.lexists(to):
                continue
            if mode == "120000":
                os.symlink(self.git.text(oid), to)
            else:
                with open(to, "wb") as f:
                    f.write(self.git.raw(oid))

    def step(self, step, words, ends, about, at, sources):
        """Runs one step unless its outputs are there. Returns (code, message, output paths)."""
        key = hashlib.sha256(json.dumps([self.own, step, about]).encode("utf-8", "surrogateescape")).hexdigest()[:32]
        base = os.path.join(self.work, "made", key)
        outs = [base + e for e in ends]
        if os.path.exists(base + ".refused"):
            return 1, regions.read_text(base + ".refused"), outs
        if not all(os.path.exists(o) for o in outs):
            self.count += 1
            self.lay_out(at, sources)
            to = ["--output", outs[0]] + (["--codegen-output", outs[1]] if len(outs) > 1 else [])
            p = subprocess.run(["nice", "-n", "10", self.rattle, step, *words[:-1], *to, words[-1]], capture_output=True, text=True, errors="replace")
            said = (p.stdout + p.stderr).strip()
            if p.returncode:
                for o in outs:
                    if os.path.exists(o):
                        os.remove(o)
                if p.returncode == 1:
                    with open(base + ".refused", "w") as f:
                        f.write(said)
                return p.returncode, said, outs
        return 0, "", outs

    def mir(self, tree, crates, crate, target):
        """("ok", file), ("refused", message) or ("cannot", why). It parses, types and borrow checks the crate."""
        made, files, order = {}, self.git.files(tree), crates.order(crate)
        for c in order:
            root = next((c + "/src/" + f for f in ("lib.rt", "main.rt", "lib.rs", "main.rs") if c + "/src/" + f in files), None)
            if root is None:
                if c == crate:
                    return "cannot", "%s has no source here; it may be generated" % c
                continue
            odd = crates.attributes[c] & {"crate_features", "crate_edition", "crate_env", "debug_assertions"}
            if odd:
                return "cannot", "%s is built with %s, which we don't pass on" % (c, ", ".join(sorted(odd)))
            at, sources = os.path.join(self.work, "tree-" + tree[:16]), self.sources(tree, crates, c)
            words = ["--library-crates", LIBRARY, "--target", target, "--crate-name", crates.name[c]]
            about = [words[:], sorted((p, *v) for p, v in sources.items())]
            for d in order:
                if d in made and (d in crates.builds[c] or d == "rattle/library/core"):
                    words += ["--interface", made[d][0], "--codegen-interface", made[d][1]]
                    about.append([crates.name[d], made[d][2]])
            words.append(os.path.join(at, root))
            code, said, outs = self.step("mir" if c == crate else "interface", words, [".mir"] if c == crate else [".interface", ".rtc"], about, at, sources)
            if code == 1:
                return "refused", said.replace(at + "/", "") if c == crate else "%s: %s" % (c, said.replace(at + "/", ""))
            if code:
                return "cannot", "the compiler ended with %d: %s" % (code, said[:300])
            if c == crate:
                return "ok", outs[0]
            sums = []
            for o in outs:
                with open(o, "rb") as f:
                    sums.append(hashlib.file_digest(f, "sha256").hexdigest())
            made[c] = (*outs, sums)
        return "cannot", "%s isn't a crate here" % crate


def settle(git, r, compiler, targets):
    """Rule 2 by MIR. The merged tree is made with A's version and with B's, and the crate's whole MIR has to be
    equal, with every item's name and bytes. So no id in it can stand for one item here and another there."""
    left = []
    for row in r.disputed:
        path, key = row["key"]
        verdict = None
        for target in targets:
            a = compiler.mir(r.tree, r.crates, row["crate"], target)
            new = r.a.files[path][0] if r.a.files[path][0] != path else r.b.files[path][0]
            text, y = git.text(git.files(r.tree)[new][1]), r.b.changes[(path, key)].new[0]
            mine = table(git.items(new, git.files(r.tree)[new][1])).get(key)
            other = git.text(r.b.files[path][2][1])[y.start:y.end]
            swapped = text[:mine[0].start] + other + text[mine[0].end:]
            tree = git.with_files(r.tree, {new: (git.files(r.tree)[new][0], git.store(swapped))})
            b = compiler.mir(tree, r.crates, row["crate"], target)
            if a[0] != "ok" or b[0] != "ok":
                verdict = "the MIR wasn't compared (%s): %s" % (target, next(x[1] for x in (a, b) if x[0] != "ok").strip()[:200])
                break
            ma, mb = (mir_records(open(x[1], "rb").read()) for x in (a, b))
            if ma is None or mb is None:
                verdict = "we can't read this compiler's MIR"
                break
            name = [w for w in key.split(" / ")][-1].replace("fn ", "")
            if not any(name in n.split("::") for _, n in ma):
                verdict = "the function isn't in the crate's MIR (%s)" % target
                break
            if ma != mb:
                verdict = "both changed it, and the MIR differs (%s)" % target
                break
        if verdict is None:
            r.equal.append({"item": row["item"], "by": "MIR (%s)" % ", ".join(targets), "crate": row["crate"]})
            if any(r.crates.of(p) == row["crate"] for p in git.files(r.tree) if p.endswith(".antt")):
                r.notes.append("%s: the merged tree has %s's text; a proof may name its variables" % (row["item"], r.a.label))
                r.put({"level": "named", "who": r.b.label, "item": row["item"], "full": "%s: %s" % (new, key), "crate": row["crate"], "reason": "has the other side's text now",
                                "promise": "text of a function", "of": row["item"], "by": r.a.label, "needs": ["proofs"]})
        else:
            row["why"] = verdict
            left.append(row)
    r.collisions += left
    r.disputed = []


def check_again(git, r, compiler, targets, crates_of):
    """Rule 3's checks: the `mir` step of each crate that has something to check again. A refusal is a collision
    only if both sides pass alone."""
    for crate in sorted({x["crate"] for x in r.again if "types" in x["needs"] and x["crate"]}):
        for target in targets:
            how, said = compiler.mir(r.tree, r.crates, crate, target)
            row = {"crate": crate, "kind": "types and borrows", "target": target, "result": how}
            if how == "refused":
                alone = [compiler.mir(s.tree, crates_of(s.tree), crate, target)[0] if any(p.startswith(crate + "/") for p in git.files(s.tree)) else "absent"
                         for s in (r.a, r.b)]
                if "refused" in alone or "cannot" in alone:
                    row["result"] = "cannot"
                    said = "it is refused before the merge too: " + said[:300]
                else:
                    r.collisions.append({"item": crate, "a": r.a.label, "b": r.b.label, "why": "the merged crate is refused, and each side alone is not (%s)" % target,
                                         "message": said[:1500]})
            if row["result"] != "ok":
                row["message"] = said[:1500]
            r.checked.append(row)


# Runs in the merged tree, with its own prove.py for the order, the words and the logic. Relative roots, so that a
# store of proofs finds what a branch's own check has proved.
PROVER = r"""
import importlib.util, json, sys
script, out, jobs = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
sys.argv = [script, out]
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("prove", script)
prove = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prove)
known = {folder[0]: crate for crate, folder in prove.CRATES.items()}
def say(**k): print("RESULT " + json.dumps(k), flush=True)
jobs = [(known.get(folder), folder, names) for folder, names in jobs]
for crate, folder, _ in jobs:
    if not crate: say(crate=folder, result="cannot", said="prove.py doesn't know this crate")
jobs = [j for j in jobs if j[0]]
if jobs:
    prove.lay_out(out + "/tree")
    proof = prove.Proof(out + "/tree", out + "/proved")
    proof.logic()
done, failed = set(), {}
for crate, folder, names in jobs:
    for d in prove.below(crate) + [crate]:
        if d in done or failed: continue
        proof.interface(d)
        code, said = proof.contracts(d)
        if code: failed[d] = said
        done.add(d)
    if failed:
        d = next(iter(failed))
        say(crate=folder, result="refused", said="contracts of " + d + ": " + failed[d][:3000], step="contracts")
        continue
    words = [*proof.words(crate), "--contracts", proof.out + "/" + crate + ".contracts", *proof.antt(crate, "proofs", ""), "--untracked", "--trial"]
    ran = []
    for exact, wide in names or [("", "")]:
        for name in dict.fromkeys([n.replace("::", "-") for n in (exact, wide) if n] + [""]):
            only = ["--only", name, "--no-callees"] if name else []
            code, said = proof.step(crate, "theorem", [*words, *only, proof.source(crate)], crate + ".trial")
            if code and "no function's name starts with" in said: continue
            break
        ran.append(name or "the whole crate")
        if code: break
    say(crate=folder, result="refused" if code else "ok", said=said[:3000] if code else "", step="theorem --trial", names=ran)
"""


def proof_names(place):
    """What `--only` calls a function, with `-` for `::`, first exactly and then by its module. If neither is the start
    of a name, it's the whole crate, as is ("", "")."""
    path, key = place.split(": ", 1)
    if not path.endswith(CODE) or "/src/" not in path or not key.split(" / ")[-1].startswith("fn "):
        return "", ""
    module = os.path.splitext(path.rsplit("/src/", 1)[1])[0].replace("/", "::")
    module = "" if module in ("lib", "main") else module + "::"
    parts = key.split(" / ")
    if len(parts) == 1:
        return module + parts[0][3:], module
    trait, owner = regions._subject(parts[0].split(" ")) if parts[0].startswith("impl ") else (None, None)
    if owner is None or len(parts) > 2:
        return module, module
    return module + ("impl-%s-for-%s" % (trait, owner) if trait else "impl-%s" % owner) + "::" + parts[1][3:], module


def check_proofs(git, r, args, work):
    """Rule 3's checks of contracts: the contracts of each crate concerned, and a trial of its theorem for only
    the functions that were found. AnTT files, and what we only may have found, need the whole crate."""
    jobs = {}
    for x in r.again:
        if "proofs" in x["needs"] and x["crate"]:
            names = jobs.setdefault(x["crate"], set())
            names.add(proof_names(x["full"]) if x["level"] == "named" else ("", ""))
    if not jobs:
        return
    at, out = os.path.join(work, "proof-" + r.tree[:16]), os.path.join(work, "proof-out")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out, exist_ok=True)
    if not os.path.exists(at + ".whole"):
        shutil.rmtree(at, ignore_errors=True)
        os.makedirs(at, exist_ok=True)
        write_tree(git, r.tree, at)
        open(at + ".whole", "w").close()
    script = os.path.join(at, "rattle/compiler/backend/arm64/prove.py")
    if not os.path.exists(script):
        r.checked.append({"crate": ", ".join(sorted(jobs)), "kind": "contracts", "target": "-", "result": "cannot", "message": "the merged tree has no compiler/backend/arm64/prove.py"})
        return
    todo = [(c[len("rattle/"):], [] if ("", "") in n else sorted(n)) for c, n in sorted(jobs.items())]
    p = subprocess.run(["nice", "-n", "10", sys.executable, "-c", PROVER, script, out, json.dumps(todo)], cwd=at, capture_output=True, text=True,
                       env=dict(os.environ, RATTLE=args.compiler), errors="replace")
    rows = [json.loads(l[7:]) for l in p.stdout.split("\n") if l.startswith("RESULT ")]
    for row in rows:
        r.checked.append({"crate": "rattle/" + row["crate"], "kind": "contracts, by %s" % row.get("step", "nothing"), "target": ", ".join(row.get("names", [])) or "-",
                          "result": row["result"], "message": row["said"]})
        if row["result"] == "refused":
            r.collisions.append({"item": "rattle/" + row["crate"], "a": r.a.label, "b": r.b.label, "message": row["said"][:1500],
                                 "why": "a proof of the merged tree is refused; we didn't try each side alone"})
    if p.returncode or len(rows) < len(todo):
        r.checked.append({"crate": "?", "kind": "contracts", "target": "-", "result": "cannot", "message": (p.stderr or p.stdout)[-1500:]})


def write_tree(git, tree, at):
    p = subprocess.Popen(["git", "-C", git.repo, "archive", tree], stdout=subprocess.PIPE, env=git.env)
    code = subprocess.run(["tar", "-x", "-C", at], stdin=p.stdout).returncode
    if p.wait() or code:
        raise SystemExit("error: can't write the tree")


def outcome(r):
    """(exit code, words)."""
    if r.collisions or r.disputed:
        return COLLISION, "COLLISION: someone has to choose"
    if not r.again:
        return CLEAN, "MERGES"
    def passed(kind):
        rows = [c for c in r.checked if c["kind"].startswith(kind)]
        return {c["crate"] for c in rows if c["result"] == "ok"} - {c["crate"] for c in rows if c["result"] != "ok"}
    done, tried = passed("types"), passed("contracts")
    open_types = sorted({x["crate"] or "files in no crate" for x in r.again if "types" in x["needs"]} - done)
    wanted = {x["crate"] or "files in no crate" for x in r.again if "proofs" in x["needs"]}
    proofs = sorted(wanted - tried)
    if open_types:
        known = "UNKNOWN" if any(x["level"] == "unknown" and "types" in x["needs"] for x in r.again) else "CHECK AGAIN"
        return AGAIN, "%s: check %s%s" % (known, ", ".join(open_types), ("; and the contracts of " + ", ".join(proofs)) if proofs else "")
    if proofs:
        return CONTRACTS, "CONTRACT NOT CHECKED: prove %s again%s" % (", ".join(proofs), "; types and borrows fit" if done else "")
    return CLEAN, "MERGES: types and borrows were checked again%s" % (
        ", and contracts by a trial, which isn't the full proof" if wanted else ", and no contract is concerned")


def report(r, most):
    code, words = outcome(r)
    print("== %s + %s: %s" % (r.a.label, r.b.label, words))
    print("   wrote: %d and %d items, %d and %d promises; git: %s" % (
        len(r.a.changes), len(r.b.changes), len(r.a.promises), len(r.b.promises),
        "conflicts in %d files" % len(r.git_conflicts) if r.git_conflicts else "no conflict"))
    for c in r.collisions + r.disputed:
        print("   collision   %s\n               %s\n               %s | %s" % (c["item"], c["why"] + (
            "" if c in r.collisions else "; --compiler can compare the MIR"), c["a"], c["b"]))
        for l in c.get("message", "").split("\n")[:8]:
            if l:
                print("               > " + l)
    for e in r.equal[:most]:
        print("   same        %s (by %s)" % (e["item"], e["by"]))
    for level, title in (("named", "check again"), ("unknown", "unknown")):
        rows = [x for x in r.again if x["level"] == level]
        for x in rows[:most]:
            print("   %-11s %s [%s]\n               %s; %s of %s, by %s; needs: %s" % (
                title, x["item"], x["who"], x["reason"], x["promise"], x["of"], x["by"], ", ".join(x["needs"])))
        if len(rows) > most:
            print("   %-11s ... and %d more, in %s" % (title, len(rows) - most, ", ".join(sorted({x["crate"] or "files in no crate" for x in rows[most:]})[:12])))
    if r.whole:
        print("   unknown     and more in %s, which are to be checked whole" % ", ".join(sorted(r.whole)[:most]) + (" and %d more" % (len(r.whole) - most) if len(r.whole) > most else ""))
    for c in r.checked:
        print("   checked     %s, %s, %s: %s" % (c["crate"], c["kind"], c["target"], c["result"]))
        for l in c.get("message", "").split("\n")[:6] if c["result"] == "cannot" else ():
            print("               > " + l)
    for n in r.notes[:most]:
        print("   note        " + n)
    return code


def as_json(r):
    code, words = outcome(r)
    return {"a": r.a.label, "b": r.b.label, "exit": code, "result": words, "git_conflicts": r.git_conflicts, "collisions": [
        {k: v for k, v in c.items() if k != "key"} for c in r.collisions + r.disputed], "same": r.equal, "again": r.again, "whole": sorted(r.whole),
        "checked": r.checked, "notes": r.notes, "tree": r.tree}


def fork_tree(git, x, y):
    """The tree to compare two branches with, and how many merge bases they have. As git does, several bases are
    merged first. One of them alone won't do: what it lacks would look new, and a deletion of it would be lost.
    Where the bases collide, git's marks stay in the file, so both sides differ from it there and have to agree."""
    found = git.line("merge-base", "--all", x, y).split()
    if not found:
        raise SystemExit("error: %s and %s have no commit in common" % (x, y))
    tree, above = git.tree(found[0]), found[0]
    for b in found[1:]:
        base = git.tree(git.line("merge-base", above, b))
        tree = git.run("merge-tree", "--write-tree", "--no-messages", "--merge-base=" + base, tree, git.tree(b), ok=(0, 1))[1].decode().split("\n")[0].strip()
    return tree, len(found)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], epilog="exit status: 0 everything merges; 1 a collision; "
                                 "2 a usage error; 3 something has to be checked again; 4 only contracts are left to check. The highest "
                                 "of 1, 3 and 4 in the order 1, 3, 4 counts.")
    ap.add_argument("base")
    ap.add_argument("branch", nargs="+")
    ap.add_argument("--repo", default=regions.TOP)
    ap.add_argument("--pairs", action="store_true", help="check each pair of branches, and not the queue")
    ap.add_argument("--work", help="a folder for trees and outputs (default: a temporary one, removed at the end)")
    ap.add_argument("--out", help="write the merged tree to this new folder: all branches that didn't collide")
    ap.add_argument("--compiler", default=os.environ.get("RATTLE"), help="for --check, and to compare MIR (default: $RATTLE; it may be rattle-store.py)")
    ap.add_argument("--check", action="store_true", help="run the checks that rule 3 asks for, and only those")
    ap.add_argument("--prove", action="store_true", help="with --check, also try the contracts that rule 3 asks for, in the crates that "
                    "arm64/prove.py knows. It needs $ANTT, and a store of proofs, or it takes long")
    ap.add_argument("--target", action="append", help="for --check (default: aarch64-macos)")
    ap.add_argument("--no-mir", action="store_true", help="don't compare by MIR even if there is a compiler")
    ap.add_argument("--index", default=os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "rattle-merge-check.words"),
                    help="a file that keeps which words each file has, for the next run (default: %(default)s)")
    ap.add_argument("--json", help="also write the results here")
    ap.add_argument("--most", type=int, default=12, help="how many lines of each kind to print")
    args = ap.parse_args(argv)
    if args.check and not args.compiler:
        ap.error("--check needs --compiler or $RATTLE")
    if args.prove and not (args.check and os.environ.get("ANTT")):
        ap.error("--prove needs --check and $ANTT")
    if args.out and (args.pairs or os.path.exists(args.out)):
        ap.error("--out takes a folder that doesn't exist, and no --pairs")
    work = args.work or tempfile.mkdtemp(prefix="merge-check-")
    os.makedirs(work, exist_ok=True)
    try:
        git = Git(args.repo, work, args.index)
        compiler = Compiler(git, args.compiler, work) if args.compiler else None

        def one(base, a, la, b, lb):
            r = merge(git, base, a, la, b, lb)
            if compiler and not args.no_mir and r.disputed:
                settle(git, r, compiler, ("aarch64-macos", "x86_64-linux"))
            if args.check and not r.collisions and not r.disputed:
                check_again(git, r, compiler, args.target or ["aarch64-macos"], lambda t: Crates(git, t))
                if args.prove and not r.collisions:
                    check_proofs(git, r, args, work)
            results.append(r)
            return report(r, args.most)

        def fork(x, y):
            tree, count = fork_tree(git, x, y)
            if count > 1:
                print("note: %s and %s have %d merge bases, which we merge first" % (x, y, count))
            return tree
        results, codes = [], []
        if args.pairs:
            for i, x in enumerate(args.branch):
                for y in args.branch[i + 1:]:
                    codes.append(one(fork(x, y), git.tree(x), x, git.tree(y), y))
        else:
            now, label = git.tree(args.base), args.base
            for b in args.branch:
                base = fork(args.base, b)
                if base == now:
                    now, label = git.tree(b), b if label == args.base else label + "+" + b
                    print("== %s: the first in the queue, and %s hasn't moved since its base" % (b, args.base))
                    codes.append(CLEAN)
                    continue
                codes.append(one(base, now, label, git.tree(b), b))
                if codes[-1] != COLLISION:
                    now, label = results[-1].tree, label + "+" + b
                else:
                    print("   %s is left out of the queue" % b)
            if args.out:
                os.makedirs(args.out)
                write_tree(git, now, args.out)
                print("wrote %s to %s" % (label, args.out))
        if args.json:
            with open(args.json, "w") as f:
                json.dump([as_json(r) for r in results], f, indent=1)
        return next((c for c in (COLLISION, AGAIN, CONTRACTS) if c in codes), CLEAN)
    finally:
        if not args.work:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit as e:
        if isinstance(e.code, str):
            print(e.code, file=sys.stderr)
            sys.exit(USAGE)
        raise
