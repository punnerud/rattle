# SPDX-License-Identifier: Apache-2.0
"""What each session's edits write and read, and whether they meet, at each edit.

The rule and the merge are those of tools/arm64-port/graph/merge_check.py. That program reads git's trees and starts git
for each comparison. Here the trees are dictionaries in memory, and a file is parsed once for each text that it has had.
"""
import difflib
import hashlib
import os
from pathlib import Path
import sys
import time

import build

GRAPH = Path(os.environ.get("RATTLE_MERGE_CHECK") or build.HERE.parent / "arm64-port/graph")
try:
    if not (GRAPH / "merge_check.py").is_file():
        raise ImportError(f"there is no merge_check.py in {GRAPH}")
    sys.path.append(str(GRAPH))
    import merge_check
    import regions
    MISSING = None
except ImportError as why:
    merge_check, MISSING = None, str(why)

NONE = "0" * 40
PAIRS = {")": "(", "]": "[", "}": "{"}


class Memory(merge_check.Git if merge_check else object):
    """merge_check.py's view of a repository, with nothing on the disk and no process."""

    def __init__(self):
        self.index_file, self.words, self.held, self.holders = None, None, set(), {}
        self.texts, self.split, self.lists, self.by_word = {}, {}, {}, {}

    def store(self, text):
        name = hashlib.sha1(text.encode("utf-8", "surrogateescape")).hexdigest()
        self.texts.setdefault(name, text)
        return name

    def raw(self, oid):
        return self.texts[oid].encode("utf-8", "surrogateescape")

    def text(self, oid):
        return self.texts[oid]

    def tree_of(self, files):
        """A tree of {path: (mode, blob)}."""
        name = hashlib.sha1("".join(f"{p}\0{o}\0" for p, (_, o) in sorted(files.items())).encode()).hexdigest()
        self.lists.setdefault(name, files)
        return name

    def files(self, tree):
        return self.lists[tree]

    def with_files(self, tree, changed):
        files = dict(self.lists[tree])
        for path, value in changed.items():
            files.pop(path, None)
            if value:
                files[path] = value
        return self.tree_of(files)

    def run(self, command, *words, ok=(0,), data=None):
        """The two of git's commands that a comparison asks for."""
        if command == "diff-tree":
            a, b = (self.lists[t] for t in words[-2:])
            rows = []
            for path in sorted({**a, **b}):
                x, y = a.get(path), b.get(path)
                if x != y:
                    letter = "A" if not x else "D" if not y else "M"
                    rows += [":%s %s %s %s %s" % ((x or ("000000", NONE))[0], (y or ("000000", NONE))[0], (x or ("", NONE))[1], (y or ("", NONE))[1], letter), path]
            return 0, "\0".join([*rows, ""]).encode()
        if command == "merge-tree":
            base = next(w for w in words if w.startswith("--merge-base=")).split("=")[1]
            o, a, b = (self.lists[t] for t in (base, *words[-2:]))
            files, open_ = {}, []
            for path in {**a, **b}:
                x, y, z = o.get(path), a.get(path), b.get(path)
                value = y if x == z or y == z else z
                if not (x == z or y == z or x == y):
                    text = merged(*(self.text(v[1]) for v in (x, y, z))) if x and y and z else None
                    if text is None:
                        open_.append(path)  # merge_check puts it together by items, if it can
                        value = y or z
                    else:
                        value = (y[0], self.store(text))
                if value:
                    files[path] = value
            return int(bool(open_)), "\0".join([self.tree_of(files), *open_, ""]).encode()
        raise NotImplementedError(command)

    def forget(self, trees):
        """Keeps only what these trees have."""
        files = {t: self.lists[t] for t in trees}
        kept = {oid for f in files.values() for _, oid in f.values()}
        self.lists, self.by_word, self.holders, self.held = files, {}, {}, set()
        self.texts = {k: v for k, v in self.texts.items() if k in kept}
        self.split = {k: v for k, v in self.split.items() if k[0] in kept}
        self.words = {k: v for k, v in (self.words or {}).items() if k in kept}


def merged(base, a, b):
    """The lines of three texts put together, or None where both sides changed the same lines.

    Git also stops at changes that touch. Here those go in one after the other, since merge_check.py compares the items
    of the result with those that it has to have.
    """
    base, a, b = (t.splitlines(keepends=True) for t in (base, a, b))
    changes = []
    for side in (a, b):
        matcher = difflib.SequenceMatcher(None, base, side, autojunk=False)
        changes += [(i, j, side[k:m], side is b) for kind, i, j, k, m in matcher.get_opcodes() if kind != "equal"]
    out, at = [], 0
    last = None
    for start, end, lines, who in sorted(changes, key=lambda c: (c[0], c[1], c[3])):
        if last and last[3] != who and (start < last[1] or (start, end) == last[:2] and start < end):
            if last[:3] == (start, end, lines):
                continue
            return None
        out += base[at:start] + lines
        at, last = end, (start, end, lines, who)
    return "".join(out + base[at:])


def fault(text):
    """Why a text can't be cut into items yet, or None. The compiler finds the rest."""
    open_ = []
    for token, start, _ in regions.tokens_of(text):
        line = text.count("\n", 0, start) + 1
        if token in ("(", "[", "{"):
            open_.append((token, line))
        elif token in PAIRS:
            if not open_ or open_.pop()[0] != PAIRS[token]:
                return f"`{token}` in line {line} closes nothing"
    return f"`{open_[-1][0]}` in line {open_[-1][1]} isn't closed" if open_ else None


def shown(place):
    """`rattle/shop/src/main.rs: fn total` without the first folder."""
    return place.removeprefix("rattle/")


class Edits:
    """The sessions' copies, each against the version that all of them are measured from."""

    def __init__(self):
        self.memory, self.base, self.copies = Memory(), None, {}
        self.held = lambda: ()  # other trees that are still needed
        self.wrote = {}  # {(session, path, item): when its text last changed}

    def read(self, folder):
        """The tree of a source folder, with the build files that merge_check.py wants."""
        files, folder = {}, Path(folder)
        for path in build.files(folder):
            files[f"rattle/{path.relative_to(folder)}"] = ("100644", self.memory.store(path.read_text()))
        for name, _, deps in build.crates(folder / "program.crates"):
            needs = ", ".join(f'"//{d}"' for d in deps if d not in build.LIBRARY)
            text = f'rattle_library(\n    name = "{name}",\n    deps = [{needs}],\n)\n'
            files[f"rattle/{name}/BUILD.bazel"] = ("100644", self.memory.store(text))
        return self.memory.tree_of(files)

    def write(self, before, tree, folder):
        """Brings a folder from one tree to another. A file that isn't as `before` has it is left, and named."""
        left, old, new = [], self.memory.files(before), self.memory.files(tree)
        for name in sorted({**old, **new}):
            if old.get(name) == new.get(name) or name.endswith("/BUILD.bazel"):
                continue
            path = Path(folder) / name.removeprefix("rattle/")
            if (path.read_text() if path.exists() else None) != (self.memory.text(old[name][1]) if name in old else None):
                left.append(name.removeprefix("rattle/"))
            elif name in new:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(self.memory.text(new[name][1]))
            else:
                path.unlink()
        return left

    def lay_out(self, tree, folder):
        """Writes a whole tree to an empty folder."""
        for name, (_, text) in self.memory.files(tree).items():
            if not name.endswith("/BUILD.bazel"):
                path = Path(folder) / name.removeprefix("rattle/")
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(self.memory.text(text))

    def touches(self, tree, crate):
        """Whether a tree changes a file of a crate."""
        old, new = self.memory.files(self.base), self.memory.files(tree)
        return any(old.get(n) != new.get(n) for n in {**old, **new} if n.startswith(f"rattle/{crate}/"))

    def start_from(self, folder):
        self.base = self.read(folder)

    def begin(self, session):
        self.copies[session] = self.base

    def end(self, session):
        self.copies.pop(session, None)
        self.wrote = {k: v for k, v in self.wrote.items() if k[0] != session}

    def edit(self, session, path, text):
        """Takes one file's new text. Gives why it can't be read yet, or None. Then the copy stays as it was here."""
        why = fault(text) if text is not None and path.endswith(merge_check.SPLIT) else None
        if why:
            return why
        path, before = f"rattle/{path}", self.copies[session]
        old = self.memory.files(before).get(path)
        new = None if text is None else ("100644", self.memory.store(text))
        self.copies[session] = self.memory.with_files(before, {path: new})
        if path.endswith(merge_check.SPLIT):
            a, b = (merge_check.table(self.memory.items(path, v[1])) if v else {} for v in (old, new))
            for key in {**a, **b}:
                if not merge_check.same(a.get(key, []), b.get(key, [])):
                    self.wrote[(session, path, key)] = time.time()
        if len(self.memory.texts) > 2000:
            self.memory.forget({self.base, *self.copies.values(), *self.held()})
        return None

    def written(self, session):
        return [shown(c.place) for c in self.side(session).changes.values()]

    def side(self, session):
        tree = self.copies[session]
        return merge_check.side_of(self.memory, self.base, tree, session, merge_check.Crates(self.memory, tree))

    def meet(self, session):
        """{other session: what of its edits meets this one's}. `same` is a collision. The others are only to look at."""
        return {other: found for other in self.copies if other != session for found in [self.pair(session, other)] if found}

    def pair(self, session, other):
        mine, theirs = self.copies[session], self.copies[other]
        if self.base in (mine, theirs):
            return None
        r = merge_check.merge(self.memory, self.base, mine, session, theirs, other)
        out = {"same": [{"item": shown(c["item"]), "why": c["why"]} for c in r.collisions + r.disputed], "reads": [], "bodies": []}
        for row in r.again:
            if row["by"] in (session, other) and row["who"] in (session, other):
                out["reads"].append({"who": row["who"], "item": shown(row["item"]), "reads": shown(row["of"]), "changed_by": row["by"],
                                     "what": row["promise"], "sure": row["level"] == "named"})
            else:
                out["reads"].append({"who": None, "item": shown(row["item"]), "reads": shown(row["of"]), "changed_by": None,
                                     "what": row["promise"], "sure": row["level"] == "named"})
        for writer, reader in ((r.a, r.b), (r.b, r.a)):
            for c in writer.changes.values():
                if c.item.kind != "fn" or not c.old or not c.new or c.old[0].body == c.new[0].body:
                    continue
                for d in reader.changes.values():
                    if d.new and (d.path, d.key) != (c.path, c.key) and any(merge_check.names_it(i, c.item.name, c.item.owner) for i in d.new):
                        out["bodies"].append({"who": reader.label, "item": shown(d.place), "calls": shown(c.place), "changed_by": writer.label,
                                              "at": self.wrote.get((writer.label, c.path, c.key))})
        return out if any(out.values()) else None

    def follow(self, session, new):
        """This copy's edits on a new base, and where both changed the same. There the copy's own text stays."""
        r = merge_check.merge(self.memory, self.base, self.copies[session], session, new, "the running version")
        return r.tree, r.collisions + r.disputed
