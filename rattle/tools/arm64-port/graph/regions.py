# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""The region model: parts of the code as sub-problems with a boundary. claims.py (agents working at
once) and a build scheduler both import it.

A region is a function, a gap (the lines between two functions, where types, impl headers and `use`
lines live), a file or a crate. Its boundary is what other regions see of it: a function's header and
contract, the items of a gap, a crate's interface and codegen interface. An edit that leaves the
boundary as it was stays inside the region.

The API is plain functions over graph.json. An Index (load()) holds the graph and the caches of one
run; there is no other state.

  idx = regions.load()                                  # graph.json
  r = regions.resolve(idx, "fn:compiler/...::emit_pair", "signature")
  regions.region_nodes(idx, r)                          # graph nodes inside it
  regions.boundary(idx, r)                              # its boundary and who depends on it
  t = regions.task_from_worktree()                      # or task_from_commit/_patch/_versions, derive_file
  regions.invalidated(idx, t["claims"])                 # crate build steps to rerun, with early cutoff
  regions.conflicts(idx, task_a, task_b)                # (score, reasons)
  regions.independent_lanes(idx, tasks)                 # lanes that need no coordination

Reads graph.json, the work tree and git (read-only). Writes nothing but temporary folders that it
removes.
"""

import difflib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True  # keep the folder clean
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from graphlib import GRAPH, REPO, TOP, Graph, clean_rt, git, line_of, line_starts, match_brace, read_text, sha  # noqa: E402
import extract  # noqa: E402  (its function parser, so the ids are the graph's)

KINDS = ("body", "add", "contract", "signature", "build", "file")
ALIAS = {"interface": "signature", "sig": "signature", "spec": "contract", "new": "add"}
RANK = {"add": 0, "body": 1, "contract": 2, "signature": 3, "file": 3, "build": 3}
BOUNDARY = {"signature", "contract", "build", "file"}
SURE_HOW = {"local", "path", "method-self", "assoc", "assoc-self", "fn-value"}
MODULE_EDGES = {"uses", "path-ref", "calls", "calls-exact", "imports", "refs"}
CLAUSE_WORDS = ("requires", "ensures", "decreases", "invariant", "reads", "writes", "panics", "terminates",
                "total_if", "panics_only_if", "canceled", "always", "spec", "ghost")
CLAUSE_RE = re.compile(r"\b(%s)\b" % "|".join(CLAUSE_WORDS))
WORD = r"(?<![\w]){}(?![\w])"
# likely scores: the measured precision of the edge, or a guess (README.md)
P_METHOD_NAME = 0.46
P_METHOD_NAME_MIR = 0.05  # the caller has MIR and MIR shows no such call: only a trait call is left
P_ASSOC_NAME = 0.6
P_MENTION = 0.3
P_CONTRACT_CALLER = 0.3
P_MACRO = 0.3
P_IMPORT = 0.3
P_BUILD_CRATE = 0.1


def strip(path):
    return path[len("rattle/"):] if path.startswith("rattle/") else path


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


# ---------------------------------------------------------------------------------------------
# Parsing one version of a file: functions with header, contract and body; the gaps between them


class Parsed:
    def __init__(self, path, src):
        self.path, self.src = path, src
        self.lines = src.split("\n")
        self.fns = []
        if path.endswith(".rt"):
            self._parse()
        self.fns.sort(key=lambda f: f["line"])
        self.by_fid = {f["fid"]: f for f in self.fns}

    def _parse(self):
        out = extract.Out()
        m = extract.Module("mod:" + self.path, "?", self.path, ["?"])
        src = self.src
        m.src = src
        code, blank = clean_rt(src)
        ghost_blank = blank
        for gm in re.finditer(r"\bghost\s*\{", blank):
            e = match_brace(blank, gm.end() - 1)
            ghost_blank = ghost_blank[:gm.start()] + re.sub(r"[^\n]", " ", blank[gm.start():e]) + ghost_blank[e:]
        m.text_code, m.text_blank, m.starts = code, ghost_blank, line_starts(src)
        m._lines = code.split("\n")
        for im in re.finditer(r"\bmod\s+([A-Za-z_]\w*)\s*\{", ghost_blank):
            m.inline_spans.append((im.end() - 1, match_brace(ghost_blank, im.end() - 1), im.group(1)))
        out.node(m.id, milestone="?")
        extract.parse_functions(out, m, {"package": ""})
        for fid, n in out.nodes.items():
            if n.get("level") != "function":
                continue
            start, bo, be = n["_span"]
            qs = qualifier_start(code, start)
            sig, contract = split_header(code[qs:bo])
            self.fns.append({"fid": fid, "name": n["name"], "selftype": n.get("selftype"),
                             "trait": (n.get("trait") or "").replace("!trait", "") or None,
                             "line": line_of(m.starts, qs), "end_line": n["end_line"],
                             "sig": sig, "contract": contract, "body": sha(src[bo:be]),
                             "params": count_params(code[start:bo]),
                             "text": src[qs:be]})

    def keys(self):
        """The key of each line (index 0 is line 1): fn:<fid> inside a function (nested ones are the
        outer one's), else gap:<path>@<before>|<after>, named by the functions around it."""
        if getattr(self, "_keys", None) is None:
            n = len(self.lines)
            ks = [None] * (n + 2)
            for f in self.fns:
                for ln in range(f["line"], min(f["end_line"], n) + 1):
                    if ks[ln] is None:
                        ks[ln] = "fn:" + f["fid"][3:]
            before, k = None, 0
            starts = sorted(self.fns, key=lambda f: f["line"])
            for ln in range(1, n + 2):
                while k < len(starts) and starts[k]["end_line"] < ln:
                    before = starts[k] if (before is None or starts[k]["end_line"] >= before["end_line"]) else before
                    k += 1
                if ks[ln] is None:
                    after = next((f for f in starts[k:] if f["line"] > ln), None)
                    ks[ln] = gap_key(self.path, before, after)
            self._keys = ks
        return self._keys

    def at(self, line):
        ks = self.keys()
        return ks[min(max(line, 1), len(ks) - 1)]

    def gap_text(self, key):
        """The lines of a gap, as text."""
        ks = self.keys()
        return "\n".join(l for i, l in enumerate(self.lines, 1) if ks[i] == key)


def gap_key(path, before, after):
    def short(f):
        return f["fid"].split("::", 1)[1] if f else None
    return "gap:%s@%s|%s" % (path, short(before) or "^", short(after) or "$")


QUALS = {"pub", "const", "unsafe", "async", "extern", "default", "crate", "super", "self", "in"}


def qualifier_start(code, start):
    """Back from `fn` over pub(..), const, unsafe, extern "C" and #[..] attributes."""
    k = start
    while True:
        j = k
        while j > 0 and code[j - 1] in " \t\r\n":
            j -= 1
        if j == 0:
            return k
        c = code[j - 1]
        if c == "]":
            depth, i = 0, j - 1
            while i >= 0:
                depth += (code[i] == "]") - (code[i] == "[")
                if depth == 0:
                    break
                i -= 1
            if i > 0 and code[i - 1] == "#":
                k = i - 1
                continue
            return k
        if c == ")":
            i = code.rfind("(", 0, j)
            w = re.search(r"([A-Za-z_]\w*)\s*$", code[:i]) if i > 0 else None
            if w and w.group(1) == "pub":
                k = w.start(1)
                continue
            return k
        if c == '"':
            i = code.rfind('"', 0, j - 1)
            if i >= 0 and re.search(r"\bextern\s*$", code[:i]):
                k = i
                continue
            return k
        w = re.search(r"([A-Za-z_]\w*)\s*$", code[:j])
        if w and w.group(1) in QUALS:
            k = w.start(1)
            continue
        return k


def norm(text):
    return re.sub(r"\s+", " ", text).strip()


def split_header(header):
    """(signature, contract): the contract is the clauses after the parameters; #[total] counts there."""
    po = header.find("(", header.find("fn "))
    end = extract.balanced_rt(header, po, "(", ")") if po >= 0 else 0
    sig, contract = header, ""
    m = CLAUSE_RE.search(header, end)
    if m:
        sig, contract = header[:m.start()], header[m.start():]
        w = re.search(r"\bwhere\b", contract)
        if w:  # a where clause after the contract is still the signature's
            sig, contract = sig + " " + contract[w.start():], contract[:w.start()]
    attrs = re.findall(r"#\[\s*(?:total|partial|never_panics|unconfined)\b[^\]]*\]", sig)
    for a in attrs:
        sig = sig.replace(a, " ")
    return norm(sig), norm(contract + " " + " ".join(attrs))


def count_params(header):
    po = header.find("(")
    if po < 0:
        return None
    inner = header[po + 1:extract.balanced_rt(header, po, "(", ")") - 1]
    depth, n, seen = 0, 0, False
    for ch in inner:
        if ch in "([{<":
            depth += 1
        elif ch in ")]}>":
            depth -= 1
        elif ch == "," and depth == 0:
            n += seen
            seen = False
            continue
        if not ch.isspace():
            seen = True
    n += seen
    has_self = bool(re.match(r"\s*(&\s*('\w+\s+)?)?(mut\s+)?self\b", inner))
    return {"all": n, "self": has_self}


# ---------------------------------------------------------------------------------------------
# Items: a file cut into its items, for merge_check.py. A gap may hold several types, and its name changes
# when a function is added beside it, so two versions of a file are compared by items and not by gaps. Every
# token of a file is in exactly one item, so no change can fall between two.


TOKEN = re.compile(r"""(?P<skip>\s+|//[^\n]*)|(?P<block>/\*)|(?P<raw>b?c?r(?P<h>\#*)".*?"(?P=h))|(?P<str>[bc]?"(?:\\.|[^"\\])*")"""
                   r"""|(?P<chr>b?'(?:\\u\{[0-9a-fA-F_]+\}|\\x[0-9a-fA-F]{2}|\\.|[^\\'\n])')|(?P<life>'[A-Za-z_]\w*)"""
                   r"""|(?P<word>(?:r\#)?\w+)|(?P<punct>.)""", re.S)
OPEN, CLOSE = {"(": ")", "[": "]", "{": "}"}, {")", "]", "}"}


def tokens_of(src):
    """[(text, start, end)] without comments and spaces."""
    if "/*" not in src:
        return [(sys.intern(m.group(0)), m.start(), m.end()) for m in TOKEN.finditer(src) if m.lastgroup != "skip"]
    out, i, n = [], 0, len(src)
    while i < n:
        m = TOKEN.match(src, i)
        if m.lastgroup == "block":
            depth, i = 1, i + 2
            while i < n and depth:
                if src.startswith("/*", i):
                    depth, i = depth + 1, i + 2
                elif src.startswith("*/", i):
                    depth, i = depth - 1, i + 2
                else:
                    i += 1
            continue
        if m.group("skip") is None:
            out.append((sys.intern(m.group(0)), i, m.end()))
        i = m.end()
    return out


class Item:
    """One item of a file. key: its name in the file. name: what others call it. kind: fn, type, trait, impl,
    const, macro, use, mod, ghost, attr, call (a macro that writes items), antt, import or other. head and body:
    its tokens before and in its braces, for a fn (for the rest, all is head). owner: the type or trait whose
    impl it is in. trait: that impl's trait. inside: the keys of the headers that it is in."""
    __slots__ = ("key", "name", "kind", "head", "body", "start", "end", "owner", "trait", "inside", "names", "glob")

    def __init__(self, **k):
        self.body, self.owner, self.trait, self.inside, self.names, self.glob = (), None, None, (), (), False
        self.name, self.start, self.end = None, 0, 0
        for a, b in k.items():
            setattr(self, a, b)

    @property
    def tokens(self):
        return self.head + self.body


TYPE_WORDS = {"struct", "enum", "union", "type"}
BEFORE = {"pub", "unsafe", "async", "default", "safe", "const", "extern", "linear", "final", "asm"}


def _close(t, i):
    """The index after the bracket that closes the one at i."""
    depth = 0
    for k in range(i, len(t)):
        if t[k][0] in OPEN:
            depth += 1
        elif t[k][0] in CLOSE:
            depth -= 1
            if depth == 0:
                return k + 1
    return len(t)


def _until(t, i, end, stops):
    """The index of the first of `stops` from i on, outside brackets."""
    while i < end:
        if t[i][0] in stops:
            return i
        i = _close(t, i) if t[i][0] in OPEN else i + 1
    return end


def _is_clause(t, i, k):
    """Whether the brace at k, in the item from i, is a clause's."""
    j = k - 1
    if j > i and t[j][0] in (":", "="):
        j -= 1
    if j > i and t[j][0].startswith('"') and t[j - 1][0] == "for":
        return False
    back = [t[x][0] for x in range(j, max(i, j - 3), -1)]
    if back and back[0] in CLAUSE_WORDS or back[:1] == ["where"]:
        return True
    if back[:1] == ["*"]:
        return back[1:2] and back[1] in CLAUSE_WORDS
    if len(back) > 1 and back[1] == "*":
        return len(back) > 2 and back[2] in CLAUSE_WORDS
    return len(back) > 1 and back[1] in CLAUSE_WORDS


def _subject(head):
    """(trait, type) of an impl's header, by their last names."""
    i, depth, parts, now = head.index("impl") + 1, 0, [], []
    for x in head[i:]:
        if x == "<":
            depth += 1
        elif x == ">" and (not now or now[-1] != "-"):
            depth -= 1
        elif depth == 0 and x == "for":
            parts.append(now)
            now = []
            continue
        elif depth == 0 and x == "where":
            break
        now = now + [x] if depth == 0 else now
    parts.append(now)
    last = [next((w for w in reversed(p) if re.match(r"[A-Za-z_]\w*$", w) and w not in ("dyn", "mut")), None) for p in parts]
    return (last[0], last[1]) if len(last) > 1 else (None, last[0])


def _uses(words):
    """The leaves of a use tree: [(path, name that it binds, glob)]."""
    out, i = [], 0

    def tree(i, before):
        path = list(before)
        while i < len(words):
            w = words[i]
            if w == "{":
                i += 1
                while i < len(words) and words[i] != "}":
                    i = tree(i, path)
                    if i < len(words) and words[i] == ",":
                        i += 1
                return i + 1
            if w in (",", "}", ";"):
                break
            if w == "as":
                out.append((path, words[i + 1] if i + 1 < len(words) else "_", False))
                return i + 2
            if w == "*":
                out.append((path, None, True))
                return i + 1
            if w != ":":
                path = path + [w]
            i += 1
        if path[-1:] == ["self"] and len(path) > 1:
            path = path[:-1]
        if path:
            out.append((path, path[-1], False))
        return i
    tree(i, [])
    return out


def _items(t, i, end, inside, owner, trait, out, where):
    while i < end:
        start = i
        if t[i][0] == "#":
            inner = i + 1 < end and t[i + 1][0] == "!"
            i = _close(t, i + 1 + inner)
            if inner:
                w = tuple(x[0] for x in t[start:i])
                out.append(Item(key=where + "attr " + " ".join(w), name=None, kind="attr", head=w, start=start, end=i, inside=inside))
                continue
            while i < end and t[i][0] == "#":
                i = _close(t, i + 1)
        k = i
        while k < end:
            if t[k][0] == "extern" and ({x[0] for x in t[k + 1:min(k + 2, end)]} & {"crate", "{"} or
                                        k + 2 < end and t[k + 2][0] == "{"):
                break
            if t[k][0] not in BEFORE and not (t[k][0].startswith('"') and t[k - 1][0] == "extern"):
                break
            if t[k][0] == "const" and not (k + 1 < end and t[k + 1][0] in BEFORE | {"fn", "impl", "trait"}):
                break
            k += 1
            if t[k - 1][0] == "pub" and k < end and t[k][0] == "(":
                k = _close(t, k)
        word = t[k][0] if k < end else ""
        name = t[k + 1][0] if k + 1 < end else ""
        lead = [x[0] for x in t[start:k]]
        add = dict(start=start, inside=inside, owner=owner, trait=trait)
        words = lambda a, b: tuple(x[0] for x in t[a:b])  # noqa: E731
        blocky = word in ("impl", "trait", "mod") or word == "extern" and (name == "{" or t[min(k + 2, end - 1)][0] == "{")
        if word == "fn":
            j = k
            while True:
                j = _until(t, j, end, ("{", ";"))
                if j < end and t[j][0] == "{" and _is_clause(t, k, j):
                    j = _close(t, j)
                    continue
                break
            i = _close(t, j) if j < end and t[j][0] == "{" else min(j + 1, end)
            while i + 2 < end and "asm" in lead and t[i][0] == "for" and t[i + 2][0] == "{":
                i = _close(t, i + 2)  # an `asm fn` has a body for each processor
            out.append(Item(key=where + "fn " + name, name=name, kind="fn", head=words(start, j), body=words(j, i), end=i, **add))
        elif blocky:
            j = _until(t, k + 1, end, ("{", ";"))
            head = words(start, j)
            it = Item(key="", name=name, kind=word if word != "extern" else "other", head=head, end=min(j + 1, end), **add)
            tr, ty = trait, owner
            if word == "impl":
                tr, ty = _subject(head)
                it.name, it.owner, it.trait = None, ty, tr
                label = " ".join(head[head.index("impl"):])
            elif word == "trait":
                tr, ty, label = name, name, "trait " + name
            else:
                label = word + " " + (name if word == "mod" else "")
            it.key = where + label
            out.append(it)
            i = min(j + 1, end)
            if j < end and t[j][0] == "{":
                e = _close(t, j) - 1
                _items(t, i, e, inside + (it.key,), ty, tr, out, it.key + " / ")
                i = e + 1
                it.head = it.head + ("{", "}")
        elif word in TYPE_WORDS or word in ("const", "static", "use", "ghost") or word == "extern":
            if word in ("struct", "enum", "union"):
                j = k
                while True:
                    j = _until(t, j, end, ("{", ";"))
                    if j < end and t[j][0] == "{" and _is_clause(t, k, j):
                        j = _close(t, j)
                        continue
                    break
                i = _close(t, j) if j < end and t[j][0] == "{" else min(j + 1, end)
            else:
                i = min(_until(t, k, end, (";",)) + 1, end)
            w = words(start, i)
            if word == "use":
                seen = [x for x in lead if x not in ("{", "}")]
                for path, bound, glob in _uses(w[k - start + 1:]):
                    key = " ".join(seen + ["use", "::".join(path)] + (["::*"] if glob else ["as", bound]))
                    out.append(Item(key=where + key, name=bound, kind="use", head=tuple(key.split(" ")), end=i,
                                    names=tuple(path), glob=glob, **add))
            elif word == "ghost":
                label = " ".join(w[k - start:]) if name == "{" else "ghost " + name
                out.append(Item(key=where + label, name=None if name == "{" else name, kind="ghost", head=w, end=i, **add))
            else:
                if word == "static" and name == "mut":
                    name = t[k + 2][0]
                kind = "type" if word in TYPE_WORDS else "const" if word != "extern" else "other"
                out.append(Item(key=where + kind + " " + name, name=name, kind=kind, head=w, end=i, **add))
        elif k + 1 < end and (name == "!" or name == ":"):
            j = _until(t, k, end, ("{", "(", "["))
            i = _close(t, j) if j < end else end
            closed = j < end and t[j][0] == "{"
            if not closed and i < end and t[i][0] == ";":
                i += 1
            w = words(start, i)
            if word == "macro_rules":
                name = t[k + 2][0]
                out.append(Item(key=where + "macro " + name, name=name, kind="macro", head=w, end=i, **add))
            else:
                out.append(Item(key=where + "call " + " ".join(w[k - start:]), name=None, kind="call", head=w, end=i, **add))
        else:
            i = _until(t, k, end, (";", "{", "}"))
            i = _close(t, i) if i < end and t[i][0] == "{" else min(i + 1, end)
            w = words(start, i)
            out.append(Item(key=where + "other " + " ".join(w), name=None, kind="other", head=w, end=i, **add))


ANTT_LEAD = {"pub", "abbrev", "unfoldable", "private", "axiom", "data", "record", "mod", "infix", "infixl", "infixr", "instance"}


def _antt_items(src, out):
    """Declarations of an AnTT file: a signature with its equations. Every line that starts in the first
    column starts one, unless it goes on with the one before."""
    spans, last, declared = [], None, set()
    for m in re.finditer(r"[^\n]*\n?", src):
        line = m.group(0)
        if not line:
            continue
        code = line.split("--", 1)[0] if re.match(r"\s*--", line) else re.sub(r"(^|\s)--\s.*", "", line)
        w = tuple(re.findall(r'"(?:\\.|[^"\\])*"|[^\s(){}⦃⦄,;"]+|\S', code))
        if not w:
            continue
        if line[0].isspace() or w[0] in (")", "]", "}"):
            if spans:
                spans[-1][2].extend(w)
                spans[-1][4] = m.end()
            else:
                spans.append(["other", None, list(w), m.start(), m.end()])
            continue
        if w[0] in ("from", "use") or w[0] == "pub" and w[1:2] in (("from",), ("use",)):
            spans.append(["import", None, list(w), m.start(), m.end()])
            last = None
            continue
        k = 0
        while k < len(w) - 1 and w[k] in ANTT_LEAD:
            k += 1
        name = w[k]
        if k == 0 and last and (name == last or name not in declared and ":" not in w):
            spans[-1][2].extend(w)  # an equation of the declaration above, perhaps of an infix one
            spans[-1][4] = m.end()
            continue
        declared.add(name)
        last = name
        spans.append(["mod" if "mod" in w[:k] else "antt", name, list(w), m.start(), m.end()])
    for kind, name, w, a, b in [x for s in spans for x in _imported(*s)]:
        key = "%s %s" % (kind, name if name else " ".join(w))
        it = Item(key=key, name=name, kind=kind, head=tuple(w), start=a, end=b)
        if kind == "import":
            it.names = tuple(x for x in w if x not in ("from", "use", "pub", "as"))
            it.glob = "*" in w
        out.append(it)


def _imported(kind, name, w, a, b):
    """`from M use x, y` as one item for each name."""
    at = w.index("use") + 1 if kind == "import" and "from" in w[:2] and "use" in w else 0
    if not at or "," not in w or "*" in w:
        return [(kind, name, w, a, b)]
    out, one = [], []
    for x in w[at:] + [","]:
        if x != ",":
            one.append(x)
        elif one:
            out.append((kind, name, w[:at] + one, a, b))
            one = []
    return out


def split_items(path, src):
    """The items of a .rt, .rs or .antt file, in order. start and end are offsets in src, without the
    comments before it. Several items may have one key, as with `cfg`."""
    out = []
    if path.endswith(".antt"):
        _antt_items(src, out)
    else:
        t = tokens_of(src)
        _items(t, 0, len(t), (), None, None, out, "")
        for it in out:
            it.start, it.end = t[it.start][1] if it.start < len(t) else len(src), t[it.end - 1][2]
    return out


# ---------------------------------------------------------------------------------------------
# What a diff changed, as claims


def classify_gap_lines(lines):
    """(kind, items) for the changed lines of a gap."""
    kind, items = "body", set()
    for line in lines:
        s = line.strip()
        if not s or s.startswith(("//", "/*", "*")) or s in ("}", "{"):
            continue
        if s.startswith("ghost"):
            kind = max(kind, "contract", key=RANK.get)
            continue
        if re.match(r"use\b", s):
            continue  # a private import: only this module's names
        kind = "signature"
        for m in re.finditer(r"\b(?:struct|enum|union|type|trait|const|static|mod|fn)\s+([A-Za-z_]\w*)|"
                             r"\bmacro_rules!\s*([A-Za-z_]\w*)|\bpub\s+use\s+[^;]*?([A-Za-z_]\w*)\s*;", s):
            items.add(m.group(1) or m.group(2) or m.group(3))
    return kind, items


ITEM_HEAD = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:struct|enum|union|type|trait|const|static|impl|macro_rules!)"
                       r"(?:<[^>]*>)?\s*([A-Za-z_]\w*)(?:\s*<[^{]*?>)?(?:\s+for\s+([A-Za-z_]\w*))?")

# The start of any item, after its attributes, visibility and qualifiers: group 1 is the item's keyword.
ITEM_START = re.compile(r"^\s*(?:#!?\[[^\]]*\]\s*)*(?:pub(?:\s*\([^)]*\))?\s+)?"
                        r"(?:(?:unsafe|const|async|default|safe|extern(?:\s+\"[^\"]*\")?)\s+)*"
                        r"(struct|enum|union|type|trait|const|static|impl|mod|fn|use|extern|macro_rules!)(?![\w])")
IMPL_RE = re.compile(r"\bimpl\b\s*(?:<[^{]*?>)?\s*(.*?)\s*(?:\bwhere\b.*)?\{?\s*$")
# Where an added item goes, measured with the native stage 1 (heap, alloc; W6.3/README.md "Which
# additions change an interface"): only what other crates can name reaches a crate's interface files.
# A plain `pub` item does (also one in a private module: whether a `pub use` reaches it is not read from
# the text, so it counts as exported); so does any item of an inherent impl of an exported type, even a
# private method. Private and pub(crate) items, private macros, and private generic, `#[inline]` and
# `const fn` functions do not.


def visibility(line):
    """'pub' (plain pub: exported), 'restricted' (pub(crate), pub(super), pub(in ..)) or 'private'."""
    m = re.match(r"^\s*(?:#!?\[[^\]]*\]\s*)*pub\b(\s*\()?", line)
    return "private" if not m else ("restricted" if m.group(1) else "pub")


def indent(line):
    return len(line) - len(line.lstrip(" \t"))


def header_chain(lines, at):
    """The item headers line `at` (1-based) lies in, innermost first: [(line, text)]. The line itself
    comes first when it starts an item. Empty when no header is found (outside every item)."""
    out = []
    line = lines[at - 1]
    if ITEM_START.match(line):
        out.append((at, line))
    cur = indent(line)
    for j in range(at - 2, max(-1, at - 400), -1):
        if cur == 0:
            break
        s = lines[j]
        if not s.strip():
            continue
        li = indent(s)
        if li >= cur:
            continue
        if ITEM_START.match(s):
            out.append((j + 1, s))
            cur = li
        elif li == 0 and s.strip() in ("}", "};"):
            break  # past the end of an item: the line is in none
    return out


def is_trivia(line):
    s = line.strip()
    return not s or s.startswith(("//", "/*", "*")) or s in ("}", "{", "};")


def added_exposure(lines, at, inserted):
    """What an inserted gap line adds to its crate's interface:
      ("existing", item)  it goes into an item that was there before (a field, a variant, an item of an
                          existing trait or extern block): a change of that item, not an addition;
      ("public", why)     an exported item; ("private", why) an item no other crate can name;
      ("type", T)         an item of an inherent impl of T: exported if the crate exports T.
    lines: the new text's lines; inserted: the line numbers (1-based) that the diff adds."""
    line = lines[at - 1]
    s = line.strip()
    if s.startswith("#!["):
        return ("public", "a crate attribute")
    if s.startswith("#[") and not ITEM_START.match(line):
        # an attribute line: it belongs to the item below it
        if "#[macro_export" in s:
            return ("public", "an exported macro")
        for k in range(at, min(len(lines), at + 40)):  # lines[k] is line k + 1
            nxt = lines[k]
            if is_trivia(nxt) or nxt.strip().startswith("#["):
                continue
            if k + 1 in inserted:
                return added_exposure(lines, k + 1, inserted)
            hm = ITEM_HEAD.match(nxt)
            return ("existing", hm.group(1) if hm else nxt.strip()[:40])
        return ("public", "an attribute of no item found")
    chain = header_chain(lines, at)
    if not chain:
        return ("public", "no item header found for %r" % s[:60])
    # the innermost header that was there before: the line changes that item
    for i, (ln, h) in enumerate(chain):
        if ln in inserted:
            continue
        kw = ITEM_START.match(h).group(1)
        inner = chain[i - 1][1] if i else None
        if kw == "impl":
            if re.search(r"\bfor\b", h):
                return ("public", "an item of a trait impl")
            if inner and visibility(inner) == "pub":
                return ("public", "a pub item of an impl")
            m = IMPL_RE.search(h)
            ty = re.match(r"[&\s]*(?:mut\s+)?([A-Za-z_]\w*)", m.group(1)) if m else None
            return ("type", ty.group(1)) if ty else ("public", "an impl of an unknown type")
        if kw == "mod":
            break  # a new item in an existing inline module: as at the top level
        if kw == "extern":
            return ("public", "a foreign item")  # not measured: taken as exported
        hm = ITEM_HEAD.match(h)
        return ("existing", hm.group(1) if hm else h.strip()[:40])
    # every header is new: the outermost item decides, an inline module passes it on
    new = [h for ln, h in chain if ln in inserted]
    if not new:
        return ("public", "no new item header for %r" % s[:60])
    outer = next((h for h in reversed(new) if ITEM_START.match(h).group(1) != "mod"), new[0])
    kw = ITEM_START.match(outer).group(1)
    vis = visibility(outer)
    if kw == "impl":
        if re.search(r"\bfor\b", outer):
            return ("public", "a trait impl")
        if any(visibility(h) == "pub" for h in new if h is not outer):
            return ("public", "a pub item of an impl")
        m = IMPL_RE.search(outer)
        ty = re.match(r"[&\s]*(?:mut\s+)?([A-Za-z_]\w*)", m.group(1)) if m else None
        return ("type", ty.group(1)) if ty else ("public", "an impl of an unknown type")
    if kw == "extern":
        return ("public", "a foreign block")
    if kw == "macro_rules!":
        above = "\n".join(lines[max(0, at - 6):at])
        return ("public", "an exported macro") if "#[macro_export" in above else ("private", "a private macro")
    if vis == "pub":
        return ("public", "a pub %s" % kw)
    return ("private", "a %s %s" % ("pub(..)" if vis == "restricted" else "private", kw))


def enclosing_item(lines, at):
    """The item (struct, enum, impl, ...) a line in a gap belongs to, by looking back for its header."""
    for i in range(min(at, len(lines)) - 1, max(-1, at - 300), -1):
        m = ITEM_HEAD.match(lines[i])
        if m:
            return m.group(2) or m.group(1)
        if re.match(r"^\S", lines[i]) and i < at - 1 and lines[i].strip() == "}":
            return None
    return None


def derive_file(path, old, new):
    """Claims (dicts) for one file changed from text old to text new (None: absent)."""
    claims = []
    base = os.path.basename(path)
    if old == new:
        return claims
    if base == "BUILD.bazel":
        return [{"region": path, "kind": "build", "keys": ["file:" + path], "path": path}]
    if not path.endswith(".rt"):
        kind = "file"
        if path.endswith(".antt") and "/specs/" in path:
            kind = "contract"
        elif path.endswith(".antt") and re.search(r"/(proofs|lemmas)/", path):
            kind = "body"
        elif old is None:
            kind = "add"
        return [{"region": path, "kind": kind, "keys": ["file:" + path], "path": path,
                 "items": [dotted_spec(path)] if kind == "contract" else []}]
    po, pn = Parsed(path, old or ""), Parsed(path, new or "")
    for fid in sorted(set(po.by_fid) | set(pn.by_fid)):
        a, b = po.by_fid.get(fid), pn.by_fid.get(fid)
        key = "fn:" + fid[3:]
        if a is None:
            kind = "add"
        elif b is None:
            kind = "signature"
        elif a["sig"] != b["sig"]:
            kind = "signature"
        elif a["contract"] != b["contract"]:
            kind = "contract"
        elif a["body"] != b["body"]:
            kind = "body"
        else:
            continue
        f = b or a
        extra = {}
        if kind == "add":  # an exported function, a method (exported with its type), or a private one
            extra = {"public": True} if exported(b["sig"], b) else {"public": False}
            if not extra["public"] and b.get("selftype"):
                extra["public_if_exported"] = [b["selftype"]]
        claims.append(dict({"region": key, "kind": kind, "keys": [key], "path": path, "items": [f["name"]],
                            "removed": [f["name"]] if b is None and not re.search(r"\bfn\s+%s\b" % re.escape(f["name"]), new or "") else [],
                            "old": a and {"sig": a["sig"], "params": a["params"]},
                            "new": b and {"sig": b["sig"], "params": b["params"]}}, **extra))
    # gaps: lines outside every function on either side
    ol, nl = po.lines if old is not None else [], pn.lines if new is not None else []
    gaps = {}
    sm = difflib.SequenceMatcher(None, ol, nl, autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            continue
        for j in range(j1, j2):
            k = pn.at(j + 1)
            if k.startswith("gap:"):
                gaps.setdefault(k, {"lines": [], "old": [], "items": set(), "at": []})["lines"].append(nl[j])
                gaps[k]["at"].append(("new", j + 1))
        for i in range(i1, i2):
            k = po.at(i + 1)
            if k.startswith("gap:"):
                # a deletion: name it by the new side's gap at the same place when there is one
                k2 = pn.at(j1 + 1) if j1 < len(nl) and pn.at(j1 + 1).startswith("gap:") else k
                gaps.setdefault(k2, {"lines": [], "old": [], "items": set(), "at": []})["lines"].append(ol[i])
                gaps[k2]["old"].append(ol[i])
                gaps[k2]["at"].append(("old", i + 1))
    for k, gp in sorted(gaps.items()):
        kind, items = classify_gap_lines(gp["lines"])
        if kind == "signature" and not items:
            for side, ln in gp["at"]:
                it = enclosing_item(nl if side == "new" else ol, ln)
                if it:
                    items.add(it)
        # only new lines, or old ones that were trivia: new items, which nothing uses yet
        old_kind = classify_gap_lines(gp["old"])[0]
        extra = {}
        if old is None or (kind == "signature" and old_kind == "body" and
                           not any(enclosing_item(ol, ln) for side, ln in gp["at"] if side == "old")):
            if kind == "signature":
                # an addition, unless a line goes into an item that was there before (a field, a
                # variant): then it is a change of that item
                inserted = {ln for side, ln in gp["at"] if side == "new"}
                exp = [added_exposure(nl, ln, inserted) for ln in sorted(inserted) if not is_trivia(nl[ln - 1])]
                existing = {e[1] for e in exp if e[0] == "existing"}
                if existing:
                    items |= existing
                else:
                    kind = "add"
                    public = any(e[0] == "public" for e in exp)
                    extra = {"public": public,
                             "public_if_exported": sorted({e[1] for e in exp if e[0] == "type"}),
                             "exposure": sorted({e[1] for e in exp if e[0] == ("public" if public else "private")})[:6]}
        new_text = new or ""
        removed = sorted(i for i in classify_gap_lines(gp["old"])[1] if not re.search(WORD.format(re.escape(i)), new_text))
        macro = any("macro_rules!" in l for l in gp["lines"])
        claims.append(dict({"region": k, "kind": kind, "keys": [k], "path": path, "items": sorted(items),
                            "removed": removed, "macro": macro}, **extra))
    return claims


def dotted_spec(path):
    """compiler/x/specs/A/B.antt -> specs.A.B, the tail of its AnTT module name."""
    tail = path.split("/specs/", 1)[1][:-5]
    return "specs." + tail.replace("/", ".")


def show(rev, path):
    p = subprocess.run(["git", "-C", TOP, "show", "%s:rattle/%s" % (rev, path)], capture_output=True)
    return p.stdout.decode("utf-8", "surrogateescape") if p.returncode == 0 else None


def files_of_diff(a, b=None):
    out = git("diff", "--name-only", a, *([b] if b else []), "--", "rattle/")
    return [strip(p) for p in out.split() if p.startswith("rattle/")]


def task_from_versions(name, pairs):
    """pairs: {path: (old, new)} -> a task with its claims and the texts of its new side."""
    claims, texts = [], {}
    for path, (old, new) in sorted(pairs.items()):
        cs = derive_file(path, old, new)
        claims.extend(cs)
        if new is not None and cs:
            texts[path] = new
    lines = 0
    for path, (old, new) in pairs.items():
        ol, nl = (old or "").split("\n"), (new or "").split("\n")
        lines += sum(max(i2 - i1, j2 - j1) for op, i1, i2, j1, j2 in
                     difflib.SequenceMatcher(None, ol, nl, autojunk=False).get_opcodes() if op != "equal")
    return {"task": name, "claims": claims, "texts": texts, "changed_lines": lines, "files": sorted(pairs)}


def task_from_commit(c):
    pairs = {p: (show(c + "^", p), show(c, p)) for p in files_of_diff(c + "^", c)}
    subj = git("log", "-1", "--format=%s", c).strip()
    t = task_from_versions("%s %s" % (c[:9], subj[:50]), pairs)
    t["commit"] = c
    return t


def task_from_worktree(name="work tree", paths=None, base="HEAD"):
    pairs = {}
    for p in files_of_diff(base):
        if paths and not any(p == x or p.startswith(x.rstrip("/") + "/") for x in paths):
            continue
        full = os.path.join(REPO, p)
        pairs[p] = (show(base, p), read_text(full) if os.path.exists(full) else None)
    for l in git("status", "--short", "--untracked-files=all", "--", "rattle/").split("\n"):
        if l.startswith("?? "):
            p = strip(l[3:])
            if paths and not any(p == x or p.startswith(x.rstrip("/") + "/") for x in paths):
                continue
            if os.path.isfile(os.path.join(REPO, p)):
                pairs[p] = (None, read_text(os.path.join(REPO, p)))
    return task_from_versions(name, pairs)


def patch_files(patch_text):
    return sorted({strip(m.group(1)) for m in re.finditer(r"^\+\+\+ b/(\S+)", patch_text, re.M)} |
                  {strip(m.group(1)) for m in re.finditer(r"^--- a/(\S+)", patch_text, re.M)})


def apply_in(tmp, patch_text, reverse=False):
    """git apply in a folder outside any repository (it acts like patch there). True if it applied."""
    env = dict(os.environ, GIT_CEILING_DIRECTORIES=os.path.dirname(tmp))
    env.pop("GIT_DIR", None)
    env.pop("GIT_WORK_TREE", None)
    args = ["git", "apply", "--whitespace=nowarn"] + (["-R"] if reverse else []) + ["-"]
    p = subprocess.run(args, cwd=tmp, input=patch_text.encode("utf-8", "surrogateescape"), capture_output=True)
    return p.returncode == 0, p.stderr.decode("utf-8", "replace")


def lay_out(tmp, files, rev):
    """Writes each file's version at rev (or the work tree's, rev None) under tmp/rattle/."""
    for p in files:
        src = show(rev, p) if rev else (read_text(os.path.join(REPO, p)) if os.path.exists(os.path.join(REPO, p)) else None)
        dst = os.path.join(tmp, "rattle", p)
        if src is None:
            continue
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        with open(dst, "w", encoding="utf-8", errors="surrogateescape") as f:
            f.write(src)


def read_tree(tmp, files):
    out = {}
    for p in files:
        f = os.path.join(tmp, "rattle", p)
        out[p] = read_text(f) if os.path.exists(f) else None
    return out


def task_from_patch(name, patch_path, base="HEAD"):
    text = read_text(patch_path)
    files = patch_files(text)
    tmp = tempfile.mkdtemp(prefix="claims-")
    try:
        lay_out(tmp, files, base)
        old = read_tree(tmp, files)
        ok, err = apply_in(tmp, text)
        if not ok:
            raise SystemExit("error: %s does not apply to %s: %s" % (patch_path, base, err.strip()[:300]))
        new = read_tree(tmp, files)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    t = task_from_versions(name, {p: (old[p], new[p]) for p in files})
    t["patch"] = text
    return t


# ---------------------------------------------------------------------------------------------
# The graph side: callers, module edges, crates


def load(graph=GRAPH):
    """An Index over graph.json (a path or a loaded Graph)."""
    return Index(graph)


class Index:
    """graph.json with what the region model asks of it, and the caches of one run (parsed files,
    callers). Make one with load(); nothing is kept between Index objects."""

    def __init__(self, graph=GRAPH):
        self.g = graph if isinstance(graph, Graph) else Graph.load(graph)
        g = self.g
        self._parsed, self._texts, self._tid = {}, {}, 0
        self.crate_of_module = {}
        self.module_of_path = {}
        for nid, n in g.nodes.items():
            if n.get("level") == "module" and n.get("path"):
                self.module_of_path[n["path"]] = nid
                self.crate_of_module[nid] = n.get("crate")
        self.has_mir = {e["from"] for e in g.edges if e["kind"] == "calls-exact"}
        self.name_count = {}
        for nid, n in g.nodes.items():
            if n.get("level") == "function":
                self.name_count[n["name"]] = self.name_count.get(n["name"], 0) + 1
        self.unresolved_by_name = {}
        for nid, n in g.nodes.items():
            for u in n.get("unresolved_calls", []):
                self.unresolved_by_name.setdefault(u.lstrip("."), set()).add(nid)
        self.crate_dirs = sorted(((n["path"], nid) for nid, n in g.nodes.items()
                                  if n.get("level") == "crate" and n.get("path")), key=lambda x: -len(x[0]))
        self._below = {}
        self.owners = {}
        for e in g.edges:
            if e["kind"] == "owns":
                self.owners.setdefault(e["to"], []).append(e["from"][4:])

    def parsed(self, path, src):
        key = (path, sha(src))
        if key not in self._parsed:
            self._parsed[key] = Parsed(path, src)
        return self._parsed[key]

    def parsed_now(self, path):
        """The work tree's version."""
        try:
            src = read_text(os.path.join(REPO, path))
        except OSError:
            src = ""
        return self.parsed(path, src)

    def text_of(self, task, key):
        """The text a task's key covers: the task's own new side if it has one, else the work tree's."""
        if task and task.get("texts"):
            if "_tid" not in task:
                self._tid += 1
                task["_tid"] = self._tid
            k = (task["_tid"], key)
        else:
            k = (None, key)
        if k not in self._texts:
            path = key_path(key)
            src = task.get("texts", {}).get(path) if task else None
            p = self.parsed(path, src) if src is not None else self.parsed_now(path)
            if key.startswith("fn:"):
                f = p.by_fid.get("fn:" + key[3:])
                t = f["text"] if f else ""
            elif key.startswith("gap:"):
                t = p.gap_text(key)
            else:
                t = p.src
            self._texts[k] = t
        return self._texts[k]

    def fn_meta(self, task, key):
        path = key_path(key)
        src = task.get("texts", {}).get(path) if task else None
        p = self.parsed(path, src) if src is not None else self.parsed_now(path)
        return p.by_fid.get("fn:" + key[3:])

    def fid(self, key):
        return "fn:" + key[3:] if key.startswith("fn:") else None

    def crate_of_path(self, path):
        m = self.module_of_path.get(path)
        if m and self.crate_of_module.get(m):
            return self.crate_of_module[m]
        for d, cid in self.crate_dirs:
            if path == d or path.startswith(d.rstrip("/") + "/"):
                return cid
        return None

    def below(self, cid):
        if cid not in self._below:
            seen, stack = {cid}, [cid]
            while stack:
                x = stack.pop()
                for t in self.g.deps(x, {"depends"}):
                    if t not in seen:
                        seen.add(t)
                        stack.append(t)
            self._below[cid] = seen
        return self._below[cid]

    def reaches(self, crate_a, crate_b):
        """Can code of crate_a see crate_b?"""
        return crate_a is None or crate_b is None or crate_b in self.below(crate_a)

    def module_uses(self, path_a, path_b):
        """Does the module of path_a have an edge into the module of path_b (or is it the same)?"""
        if path_a == path_b:
            return True
        ma, mb = self.module_of_path.get(path_a), self.module_of_path.get(path_b)
        if not ma or not mb:
            return False
        return any(e["to"] == mb for e in self.g.out.get(ma, []) if e["kind"] in MODULE_EDGES)

    def callers(self, fid):
        """[(caller fid, score, why)] for a function: sure edges score 1."""
        if not hasattr(self, "_callers"):
            self._callers = {}
        if fid not in self._callers:
            self._callers[fid] = self._callers_of(fid)
        return self._callers[fid]

    def _callers_of(self, fid):
        g = self.g
        out = {}
        n = g.nodes.get(fid)
        if n is None:
            return []
        for e in g.inc.get(fid, []):
            c = e["from"]
            if e["kind"] == "calls-exact":
                out[c] = max(out.get(c, (0, ""))[0], 1.0), "calls it (MIR)"
            elif e["kind"] == "refs":
                out.setdefault(c, (1.0, "uses it as a value"))
            elif e["kind"] == "calls":
                how = e.get("how")
                if how in SURE_HOW:
                    s, why = 1.0, "calls it (%s)" % how
                elif how == "method-name":
                    s = P_METHOD_NAME_MIR if (c in self.has_mir and not n.get("trait")) else P_METHOD_NAME
                    why = "calls a method of this name"
                else:
                    s, why = P_ASSOC_NAME, "calls %s by type and name" % how
                if out.get(c, (0,))[0] < s:
                    out[c] = (s, why)
        name = n.get("name")
        for c in self.unresolved_by_name.get(name, ()):
            if c in out or c == fid or g.nodes[c].get("level") != "function":
                continue
            if self.reaches(g.nodes[c].get("crate"), n.get("crate")):
                out[c] = (min(0.5, 1.0 / max(1, self.name_count.get(name, 1))), "has an unresolved call of %s" % name)
        return [(c, s, why) for c, (s, why) in sorted(out.items())]

    def owner_of(self, path):
        m = self.module_of_path.get(path)
        return sorted(set(self.owners.get(m, [])))


# ---------------------------------------------------------------------------------------------
# Conflicts


def key_path(key):
    if key.startswith("fn:"):
        return key[3:].split("::", 1)[0]
    if key.startswith("gap:"):
        return key[4:].split("@", 1)[0]
    if key.startswith("file:"):
        return key[5:]
    if key.startswith("lines:"):
        return key[6:].rsplit(":", 1)[0]
    return None


def overlap(ka, kb):
    """The shared part of two key sets: same key, a whole file against a part, overlapping lines."""
    hits = set(ka) & set(kb)
    fa = {key_path(k) for k in ka if k.startswith("file:")}
    fb = {key_path(k) for k in kb if k.startswith("file:")}
    for k in kb:
        if key_path(k) in fa:
            hits.add(k)
    for k in ka:
        if key_path(k) in fb:
            hits.add(k)
    return hits


def reasons_one_way(w, A, ca, B, cb):
    """Why claim cb (of task B) may collide with the boundary claim ca (of task A): [(score, why, boundary)]."""
    out = []
    if ca["kind"] not in BOUNDARY:
        return out
    g = w.g
    items = [x for x in ca.get("items", []) if x]
    pa = ca.get("path") or key_path(ca["keys"][0])
    crate_a = w.crate_of_path(pa)
    for kb in cb["keys"]:
        pb = key_path(kb)
        crate_b = w.crate_of_path(pb)
        if ca["kind"] == "build":
            if cb["kind"] == "build" and crate_a and crate_b and (crate_b in w.below(crate_a) or crate_a in w.below(crate_b)):
                out.append((1.0, "both edit BUILD deps of crates on one dependency chain", ca["region"]))
            elif crate_a and crate_b == crate_a:
                out.append((P_BUILD_CRATE, "edits the crate whose BUILD deps change", ca["region"]))
            continue
        if ca["kind"] == "file":
            ma, mb = w.module_of_path.get(pa), w.module_of_path.get(pb)
            if ma and mb and any(e["to"] == ma for e in g.out.get(mb, []) if e["kind"] in MODULE_EDGES):
                out.append((P_IMPORT, "imports or uses %s, which is edited as a whole" % pa, ca["region"]))
            continue
        # a function's header or contract
        for k in ca["keys"]:
            if not k.startswith("fn:"):
                continue
            fid = "fn:" + k[3:]
            if kb.startswith("fn:"):
                for c, s, why in w.callers(fid):
                    if c == "fn:" + kb[3:]:
                        if ca["kind"] == "contract" and cb["kind"] not in ("contract", "signature"):
                            s, why = min(s, P_CONTRACT_CALLER), why + "; only its proof leans on the contract"
                        out.append((s, "%s %s" % (kb, why), k))
            name = k.rsplit("::", 1)[-1].split("#")[0]
            if not pb.endswith(".rt"):
                continue  # a name in a script, a doc or JSON is no use of the function
            if kb != k and (kb.startswith("gap:") or not any(o[2] == k for o in out)):
                txt = w.text_of(B, kb)
                if txt and re.search(WORD.format(re.escape(name)), txt) and w.reaches(crate_b, crate_a):
                    s = P_MENTION if ca["kind"] == "signature" else P_MENTION * P_CONTRACT_CALLER
                    out.append((s, "%s names %s (no call edge)" % (kb, name), k))
        # items of a gap: a type, trait, const, macro, pub use
        if any(k.startswith(("gap:", "file:")) for k in ca["keys"]) and (items or ca.get("macro")):
            if ca["kind"] == "contract":
                # a spec file or ghost lines: those who name the spec module
                txt = w.text_of(B, kb)
                for it in items:
                    if it and txt and it in txt:
                        out.append((1.0 if cb["kind"] in ("contract", "signature") else P_CONTRACT_CALLER,
                                    "%s names %s" % (kb, it), ca["region"]))
                continue
            if not pb.endswith(".rt"):
                continue
            meta = w.fn_meta(B, kb) if kb.startswith("fn:") else None
            txt = None
            for it in items:
                if meta and (meta.get("selftype") == it or meta.get("trait") == it) and crate_b == crate_a:
                    out.append((1.0, "%s is a method of %s or implements it" % (kb, it), ca["region"]))
                    continue
                txt = txt if txt is not None else w.text_of(B, kb)
                if txt and re.search(WORD.format(re.escape(it)), txt):
                    sure = w.module_uses(pb, pa) or (crate_b == crate_a and crate_a is not None)
                    if sure or w.reaches(crate_b, crate_a):
                        out.append((1.0 if sure else P_MENTION, "%s names %s" % (kb, it), ca["region"]))
            if ca.get("macro") and crate_b == crate_a:
                out.append((P_MACRO, "%s is in the crate of a changed macro" % kb, ca["region"]))
    return out


def conflicts(w, A, B):
    """(score, reasons) for two tasks; reasons: dicts with the claims, the boundary and who owns it."""
    reasons = []
    for ca in A["claims"]:
        for cb in B["claims"]:
            sh = overlap(ca["keys"], cb["keys"])
            if sh:
                reasons.append({"score": 1.0, "kind": "same region", "what": sorted(sh)[:5],
                                "claims": [ca["region"], cb["region"]], "coordinate": "both edit it: one waits or they pair"})
            for (x, cx, y, cy) in ((A, ca, B, cb), (B, cb, A, ca)):
                for s, why, boundary in reasons_one_way(w, x, cx, y, cy):
                    reasons.append({"score": s, "kind": "boundary" if s >= 1 else "likely",
                                    "boundary": boundary, "boundary_kind": cx["kind"], "changed_by": x["task"],
                                    "owner": w.owner_of(key_path(boundary) or ""), "depends": y["task"], "why": why,
                                    "coordinate": "%s lands the new %s of %s first, or hands it to %s" % (
                                        x["task"], cx["kind"], boundary, y["task"])})
    # one score per pair: certain if any reason is, else 1 - prod(1 - s) over distinct boundaries
    if any(r["score"] >= 1 for r in reasons):
        return 1.0, reasons
    p, seen = 1.0, set()
    for r in reasons:
        k = (r.get("boundary"), r.get("why"))
        if k not in seen:
            seen.add(k)
            p *= 1 - r["score"]
    return round(1 - p, 3), reasons


def lanes(tasks, edges, threshold):
    """Connected components of the conflict graph with score >= threshold: each is one lane, done in
    order; lanes need no coordination with each other. Also rounds: a greedy colouring, the tasks of a
    round can all start at once."""
    n = len(tasks)
    adj = {i: set() for i in range(n)}
    for (i, j), s in edges.items():
        if s >= threshold:
            adj[i].add(j)
            adj[j].add(i)
    comp, seen = [], set()
    for i in range(n):
        if i in seen:
            continue
        stack, c = [i], []
        seen.add(i)
        while stack:
            x = stack.pop()
            c.append(x)
            for y in adj[x]:
                if y not in seen:
                    seen.add(y)
                    stack.append(y)
        comp.append(sorted(c))
    colour = {}
    for i in sorted(range(n), key=lambda i: -len(adj[i])):
        used = {colour[j] for j in adj[i] if j in colour}
        colour[i] = next(c for c in range(n + 1) if c not in used)
    rounds = max(colour.values()) + 1 if colour else 0
    return comp, rounds, max(len(c) for c in comp) if comp else 0


def analyse(w, tasks, verbose=True):
    edges, details = {}, {}
    for i in range(len(tasks)):
        for j in range(i + 1, len(tasks)):
            s, rs = conflicts(w, tasks[i], tasks[j])
            if s > 0:
                edges[(i, j)] = s
                details[(i, j)] = rs
    # the file level that frontier.py plans at today: a shared file, or the same crate
    files = [set(t.get("files") or [key_path(k) for c in t["claims"] for k in c["keys"]]) for t in tasks]
    crates = [{w.crate_of_path(f) or f for f in fs} for fs in files]
    file_edges = {(i, j): 1.0 for i in range(len(tasks)) for j in range(i + 1, len(tasks)) if files[i] & files[j]}
    frontier_edges = {(i, j): 1.0 for i in range(len(tasks)) for j in range(i + 1, len(tasks))
                      if files[i] & files[j] or crates[i] & crates[j]}
    res = {}
    for name, e, th in (("optimistic (hard only)", edges, 1.0), ("conservative (hard and likely)", edges, 1e-9),
                        ("file level (shared file)", file_edges, 1.0), ("frontier.py (shared file or crate)", frontier_edges, 1.0)):
        comp, rounds, longest = lanes(tasks, e, th)
        res[name] = {"lanes": len(comp), "rounds": rounds, "longest_lane": longest,
                     "lane_members": [[tasks[i]["task"] for i in c] for c in comp]}
    # expected rework when the likely pairs still run at once: score times the smaller task's lines
    rework = 0.0
    for (i, j), s in edges.items():
        if s < 1:
            rework += s * min(tasks[i].get("changed_lines", 1), tasks[j].get("changed_lines", 1))
    res["expected_rework_lines_optimistic"] = round(rework, 1)
    res["pairs"] = [{"a": tasks[i]["task"], "b": tasks[j]["task"], "score": s,
                     "reasons": sorted(details[(i, j)], key=lambda r: -r["score"])[:8]}
                    for (i, j), s in sorted(edges.items(), key=lambda x: -x[1])]
    return res


def resolve_region(w, region, kind, items=None):
    """A claim's keys (and items) from what an agent wrote."""
    r = region
    if r.startswith("mod:"):
        r = r[4:]
    if r.startswith("crate:"):
        n = w.g.nodes.get(r)
        if not n:
            raise SystemExit("error: no crate %s" % r)
        paths = sorted(w.g.nodes[m]["path"] for m in w.module_of_path.values() if w.crate_of_module.get(m) == r)
        return ["file:" + p for p in paths], items or [], (paths[0] if paths else n.get("path"))
    if r.startswith("fn:") or ("::" in r and not os.path.exists(os.path.join(REPO, r))):
        fid = r if r.startswith("fn:") else "fn:" + r
        path = fid[3:].split("::", 1)[0]
        p = w.parsed_now(path)
        if fid not in p.by_fid:
            if kind == "add":
                return ["fn:" + fid[3:]], items or [fid.rsplit("::", 1)[-1]], path
            raise SystemExit("error: %s has no function %s" % (path, fid))
        return ["fn:" + fid[3:]], items or [p.by_fid[fid]["name"]], path
    m = re.match(r"^(.*?):(\d+)(?:-(\d+))?$", r)
    if m and os.path.exists(os.path.join(REPO, m.group(1))):
        path, a = m.group(1), int(m.group(2))
        b = int(m.group(3) or a)
        p = w.parsed_now(path)
        keys = sorted({p.at(x) for x in range(a, b + 1)}) if path.endswith(".rt") else ["lines:%s:%d-%d" % (path, a, b)]
        its = set(items or [])
        if kind == "signature" and not its:
            for k in keys:
                if k.startswith("fn:"):
                    its.add(k.rsplit("::", 1)[-1].split("#")[0])
                else:
                    its |= classify_gap_lines(p.gap_text(k).split("\n"))[1]
        return keys, sorted(its), path
    if os.path.exists(os.path.join(REPO, r)) or kind in ("add", "file", "build"):
        its = items or []
        if r.endswith(".antt") and "/specs/" in r and not its:
            its = [dotted_spec(r)]
        return ["file:" + r], its, r
    raise SystemExit("error: cannot read the region %s" % region)


def describe(r):
    if r["kind"] == "same region":
        return "same region %s: %s" % (", ".join(r["what"][:3]), r["coordinate"])
    return "%s of %s (by %s; owner %s) <- %s: %s" % (r["boundary_kind"], r["boundary"], r["changed_by"],
                                                       ",".join(r["owner"]) or "-", r["depends"], r["why"])


# ---------------------------------------------------------------------------------------------
# Merge-time validation


CALL_AT = r"(?<![\w]){}\s*(?:::\s*<[^;{{}}()]*?>\s*)?\("


def call_arities(text, name):
    """Argument counts at the call sites of name in text (method calls and free calls)."""
    out = []
    code, blank = clean_rt(text)
    for m in re.finditer(CALL_AT.format(re.escape(name)), blank):
        po = m.end() - 1
        e = extract.balanced_rt(blank, po, "(", ")")
        inner = blank[po + 1:e - 1]
        depth, n, seen = 0, 0, False
        for ch in inner:
            if ch in "([{":
                depth += 1
            elif ch in ")]}":
                depth -= 1
            elif ch == "," and depth == 0:
                n += seen
                seen = False
                continue
            if not ch.isspace():
                seen = True
        n += seen
        dot = blank[:m.start()].rstrip().endswith(".")
        out.append((n, dot))
    return out


def boundary_breaks(w, tasks, merged):
    """The cheap check after a merge: for each signature change of one task, the functions another task
    changed that still call the old shape (argument count) or name a removed function or item."""
    breaks = []
    for i, A in enumerate(tasks):
        for ca in A["claims"]:
            if ca["kind"] != "signature":
                continue
            for j, B in enumerate(tasks):
                if i == j:
                    continue
                for cb in B["claims"]:
                    for kb in cb["keys"]:
                        if not kb.startswith("fn:"):
                            continue
                        path = key_path(kb)
                        src = merged.get(path)
                        if src is None:
                            continue
                        f = w.parsed(path, src).by_fid.get("fn:" + kb[3:])
                        if not f:
                            continue
                        for it in ca.get("items", []):
                            if not it or not re.search(WORD.format(re.escape(it)), f["text"]):
                                continue
                            new, old = ca.get("new"), ca.get("old")
                            if it in ca.get("removed", []):
                                defined = any(re.search(r"\b(fn|struct|enum|type|trait|const|static|union)\s+%s\b" % re.escape(it),
                                                        merged.get(p) or "") for p in merged)
                                if not defined:
                                    breaks.append((B["task"], kb, "names %s, which %s removed" % (it, A["task"])))
                            elif new and old and new.get("params") and old.get("params"):
                                np_, op = new["params"], old["params"]
                                for n, dot in call_arities(f["text"], it):
                                    want = np_["all"] - (1 if dot and np_["self"] else 0)
                                    was = op["all"] - (1 if dot and op["self"] else 0)
                                    if n != want and n == was:
                                        breaks.append((B["task"], kb, "calls %s with %d argument(s); %s made it take %d" % (
                                            it, n, A["task"], want)))
    return breaks


def merge_tasks(w, tasks, base, patches):
    """Applies the patches in order on base. Returns (applied, textual failures, breaks, merged texts)."""
    files = sorted({f for p in patches for f in patch_files(p)})
    tmp = tempfile.mkdtemp(prefix="claims-merge-")
    failures = []
    try:
        lay_out(tmp, files, base)
        for t, p in zip(tasks, patches):
            ok, err = apply_in(tmp, p)
            if not ok:
                failures.append((t["task"], err.strip().split("\n")[0][:200]))
        merged = read_tree(tmp, files)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    breaks = boundary_breaks(w, [t for t in tasks if t["task"] not in {f[0] for f in failures}], merged)
    return failures, breaks, merged




# ---------------------------------------------------------------------------------------------
# The API for other tools (claims.py, a build scheduler)


def resolve(idx, region, kind="body", items=None):
    """A region as a dict: region, kind, keys, items, path, macro."""
    kind = ALIAS.get(kind, kind)
    keys, its, path = resolve_region(idx, region, kind, items)
    macro = any("macro_rules!" in idx.text_of(None, k) for k in keys if k.startswith("gap:"))
    return {"region": region, "kind": kind, "keys": keys, "items": its, "path": path, "macro": macro}


def region_nodes(idx, r):
    """The graph nodes inside a region: functions, and the module of a gap or file."""
    g, out = idx.g, []
    for k in r["keys"]:
        if k.startswith("fn:"):
            fid = "fn:" + k[3:]
            out.append(fid if fid in g.nodes else idx.module_of_path.get(key_path(k), fid))
        else:
            m = idx.module_of_path.get(key_path(k))
            if m:
                out.append(m)
                if k.startswith("file:"):
                    out.extend(t for t in g.deps(m, {"contains"}) if g.nodes.get(t, {}).get("level") == "function")
    return sorted(set(out))


def exported(sig, meta=None):
    """Whether a function header is part of its crate's interface: plain `pub`, or a trait's method."""
    return bool(re.match(r"^(#\[[^\]]*\]\s*)*pub\s", sig or "")) or bool(meta and meta.get("trait"))


def _sig(idx, r, key):
    side = r.get("new") or r.get("old")
    if side and side.get("sig") is not None:
        return side["sig"]
    m = idx.fn_meta(None, key)
    return m["sig"] if m else ""


def boundary(idx, r, task=None):
    """What other regions see of r, and who depends on it: {kind, items, exported, dependents:
    [(node, score, why)]}. A body or add region has no boundary that changes."""
    out = {"kind": r["kind"], "items": list(r.get("items", [])), "exported": False, "dependents": []}
    if r["kind"] not in BOUNDARY:
        return out
    deps = {}
    for k in r["keys"]:
        if k.startswith("fn:"):
            meta = idx.fn_meta(task, k)
            out["exported"] |= exported(_sig(idx, r, k), meta)
            for c, s, why in idx.callers("fn:" + k[3:]):
                deps[c] = max(deps.get(c, (0, ""))[0], s), why
        elif r.get("items") or r.get("macro"):
            path = key_path(k)
            m = idx.module_of_path.get(path)
            out["exported"] = True
            users = {m} if m else set()
            users |= {e["from"] for e in idx.g.inc.get(m, []) if e["kind"] in MODULE_EDGES} if m else set()
            rx = re.compile("|".join(WORD.format(re.escape(i)) for i in r.get("items", []) if i) or r"(?!x)x")
            for um in sorted(users):
                up = idx.g.nodes.get(um, {}).get("path")
                if not up:
                    continue
                for f in idx.parsed_now(up).fns:
                    if rx.search(f["text"]) or any(f.get("selftype") == i or f.get("trait") == i for i in r.get("items", [])):
                        deps[f["fid"]] = (1.0, "names %s" % ",".join(r.get("items", [])))
    out["dependents"] = [(n, s, why) for n, (s, why) in sorted(deps.items())]
    return out


def crate_order(idx):
    """Crates, dependencies first."""
    g = idx.g
    crates = [n for n, d in g.nodes.items() if d.get("level") == "crate"]
    seen, order = set(), []
    for c in sorted(crates):
        stack = [(c, iter(g.deps(c, {"depends"})))]
        if c in seen:
            continue
        seen.add(c)
        while stack:
            x, it = stack[-1]
            nxt = next((t for t in it if t not in seen), None)
            if nxt is None:
                stack.pop()
                order.append(x)
            else:
                seen.add(nxt)
                stack.append((nxt, iter(g.deps(nxt, {"depends"}))))
    return order


def invalidated(idx, changes, texts=None):
    """The crate build steps a set of changed regions makes rerun, with early cutoff.

    changes: region dicts (from derive_file, a task's "claims", or resolve). texts: {path: new text}
    for files that are not yet in the work tree. Returns {"crates": {crate: {"rerun": [steps],
    "interface_changed", "codegen_interface_changed", "object_may_change", "names", "why"}},
    "outside": [regions in no crate], "order": [crates to rerun, dependencies first]}.

    A crate reruns its steps when its own source changed or a direct dependency's interface or
    codegen interface changed. Its interface output changes when an exported header, a type, a
    `pub use` or a macro changed, when an exported item was added (add_exposed), or when its public
    items name a changed item of a dependency (the interface copies what its public names reach). Its
    codegen interface also changes when core's or std's files change, or for std when any dependency's
    do (they record those checksums). Where none of that holds, propagation stops.
    """
    task = {"texts": texts or {}}
    res, outside = {}, []

    def entry(c):
        return res.setdefault(c, {"rerun": set(), "interface_changed": False, "codegen_interface_changed": False,
                                  "object_may_change": False, "export_changed": False, "names": set(), "fns": set(), "why": []})
    for r in changes:
        path = r.get("path") or key_path(r["keys"][0])
        c = idx.crate_of_path(path)
        if c is None or not c.startswith("crate:") or c.startswith("crate:antt:"):
            outside.append(r["region"])
            continue
        e = entry(c)
        e["rerun"] |= {"interface", "codegen-interface", "object"}
        e["object_may_change"] = True
        k0 = r["keys"][0]
        kind = r["kind"]
        if kind == "build":
            e["interface_changed"] = e["codegen_interface_changed"] = True
            e["why"].append("BUILD file (what the crate copies may change; dependents are cut off unless they name it)")
            continue
        if kind == "add":
            hit, why = add_exposed(idx, c, r, task)
            if hit:
                e["interface_changed"] = e["codegen_interface_changed"] = True
                e["names"] |= set(r.get("items", []))
                e["why"].append("added %s: %s" % (",".join(r.get("items", [])) or k0, why))
            continue
        for k in r["keys"]:
            if k.startswith("fn:"):
                sig = _sig(idx, r, k)
                meta = idx.fn_meta(task, k)
                pub = exported(sig, meta)
                name = k.rsplit("::", 1)[-1].split("#")[0]
                if kind in ("signature", "contract") and pub:
                    e["interface_changed"] = e["codegen_interface_changed"] = True
                    e["fns"].add(name)
                    e["why"].append("%s of exported %s" % (kind, name))
                elif kind == "body":
                    if re.search(r"\bconst\s+(unsafe\s+)?fn\b", sig):
                        e["codegen_interface_changed"] = True
                        e["fns"].add(name)
                        e["why"].append("body of const fn %s (its MIR is in the codegen interface)" % name)
                    if "<" in sig.split("(")[0] or "#[inline" in sig or (meta and meta.get("selftype") and "impl<" in ""):
                        e["export_changed"] = True
            elif k.startswith(("gap:", "file:")) and kind in ("signature", "contract"):
                e["interface_changed"] = e["codegen_interface_changed"] = True
                e["names"] |= set(r.get("items", []))
                e["why"].append("%s of %s" % (kind, ",".join(r.get("items", [])) or k))
    g = idx.g
    order = crate_order(idx)
    dependents = {}
    for c in order:
        for d in g.users(c, {"depends"}):
            dependents.setdefault(c, set()).add(d)
    for c in order:  # dependencies first, so a crate sees all of its changed dependencies
        if c not in res:
            continue
        e = res[c]
        if not (e["interface_changed"] or e["codegen_interface_changed"]):
            continue
        for d in sorted(dependents.get(c, ())):
            de = entry(d)
            de["rerun"] |= {"interface", "codegen-interface", "object"}
            de["why"].append("%s's interface changed" % c.replace("crate:", ""))
            # every codegen interface records the checksums of its core's and std's two files, and
            # std's records those of all of its dependencies (driver/src/session.rt library_checksums)
            if c.rsplit(":", 1)[-1] in LIBRARY_CHECKSUMS or d.rsplit(":", 1)[-1] == "std":
                de["codegen_interface_changed"] = True
                de["why"].append("its codegen interface records %s's checksums" % c.rsplit(":", 1)[-1])
            # a dependent's interface copies the types its public headers name, and a function only
            # through a `pub use`; its codegen interface also what its private fields and consts reach
            names, fns = e["names"], e["fns"]
            if not names and not fns:
                continue
            rx = re.compile("|".join(WORD.format(re.escape(n)) for n in sorted(names | fns)))
            rx_items = re.compile("|".join(WORD.format(re.escape(n)) for n in sorted(names))) if names else None
            for m in idx_modules_of(idx, d):
                p = g.nodes[m]["path"]
                pm = idx.parsed(p, task["texts"][p]) if p in task["texts"] else idx.parsed_now(p)
                if not rx.search(pm.src):
                    continue
                de["object_may_change"] = True
                if rx_items:
                    for f in pm.fns:
                        if rx_items.search(f["sig"]) and exported(f["sig"], f):
                            de["interface_changed"] = de["codegen_interface_changed"] = True
                            de["fns"].add(f["name"])
                            de["names"] |= {n for n in names if re.search(WORD.format(re.escape(n)), f["sig"])}
                ks = pm.keys()
                for i, line in enumerate(pm.lines, 1):
                    if not ks[i].startswith("gap:"):
                        continue
                    s = line.strip()
                    if s.startswith(("//", "ghost")) or not rx.search(line):
                        continue
                    if re.match(r"pub\s+use\b", s):
                        de["interface_changed"] = de["codegen_interface_changed"] = True
                        de["names"] |= {n for n in names if re.search(WORD.format(re.escape(n)), line)}
                        de["fns"] |= {n for n in fns if re.search(WORD.format(re.escape(n)), line)}
                        continue
                    if s.startswith("use ") or not (rx_items and rx_items.search(line)):
                        continue
                    de["codegen_interface_changed"] = True  # a layout or a const that it reaches
                    if s.startswith("pub") or re.match(r"(impl|#\[)", s):
                        de["interface_changed"] = True
                        de["names"] |= {n for n in names if re.search(WORD.format(re.escape(n)), line)}
                        hm = ITEM_HEAD.match(line)
                        it = enclosing_item(pm.lines, i) or (hm and hm.group(1))
                        if it:
                            de["names"].add(it)
    out = {}
    for c in order:
        if c in res:
            e = res[c]
            out[c] = {"rerun": [s for s in ("interface", "codegen-interface", "object") if s in e["rerun"]],
                      "interface_changed": e["interface_changed"], "codegen_interface_changed": e["codegen_interface_changed"],
                      "object_may_change": e["object_may_change"], "export_changed": e["export_changed"],
                      "names": sorted(e["names"])[:50], "functions": sorted(e["fns"])[:50], "why": sorted(set(e["why"]))[:8]}
    return {"crates": out, "outside": outside, "order": [c for c in order if c in out]}


LIBRARY_CHECKSUMS = ("core", "std")


def type_exported(idx, cid, name, texts=None):
    """Whether crate cid declares the type or trait `name` plain `pub` (an inherent impl's items, private
    methods too, are in the interface of an exported type). Not found at all: taken as exported."""
    texts = texts or {}
    pub_rx = re.compile(r"(?m)^[ \t]*(?:#\[[^\]\n]*\][ \t]*)*pub\s+(?:unsafe\s+)?(?:struct|enum|union|type|trait)\s+%s\b"
                        % re.escape(name))
    any_rx = re.compile(r"\b(?:struct|enum|union|type|trait)\s+%s\b" % re.escape(name))
    paths = {idx.g.nodes[m]["path"] for m in idx_modules_of(idx, cid)}
    paths |= {p for p in texts if idx.crate_of_path(p) == cid}
    private = False
    for p in sorted(paths):
        src = texts[p] if p in texts else idx.parsed_now(p).src
        if pub_rx.search(src):
            return True
        private |= bool(any_rx.search(src))
    return not private


def add_exposed(idx, cid, r, task=None):
    """(bool, why): whether an `add` claim reaches its crate's interface. derive_file marks it: "public"
    (True or False) and "public_if_exported" (the types whose inherent impls it adds to). A claim without
    the mark (claims.py claim --kind add, not --private) counts as exported, unless it names a function of
    the given text that is private and not a method."""
    texts = (task or {}).get("texts", {})
    for t in r.get("public_if_exported") or []:
        if type_exported(idx, cid, t, texts):
            return True, "an item of %s, which the crate exports" % t
    pub = r.get("public")
    if pub is None:
        k = r["keys"][0]
        meta = idx.fn_meta(task, k) if k.startswith("fn:") else None
        if not meta:
            return True, "a new item, not marked private: taken as exported"
        if exported(meta["sig"], meta):
            return True, "a new exported function"
        if meta.get("selftype") and type_exported(idx, cid, meta["selftype"], texts):
            return True, "a method of %s, which the crate exports" % meta["selftype"]
        return False, "a new private function"
    if pub:
        return True, ", ".join(r.get("exposure") or []) or "a new exported item"
    return False, "private: " + (", ".join(r.get("exposure") or []) or "not exported")


def idx_modules_of(idx, cid):
    return sorted(m for m, c in idx.crate_of_module.items() if c == cid and idx.g.nodes[m].get("kind") == "rt")


def independent_lanes(idx, tasks, threshold=1.0):
    """Tasks (each {"task", "claims"}) into lanes: lanes need no coordination with each other; a lane is
    done in order. Pairs scoring below threshold (likely conflicts) do not join lanes."""
    edges = {}
    for i in range(len(tasks)):
        for j in range(i + 1, len(tasks)):
            s, _ = conflicts(idx, tasks[i], tasks[j])
            if s > 0:
                edges[(i, j)] = s
    comp, rounds, longest = lanes(tasks, edges, threshold)
    return {"lanes": [[tasks[i]["task"] for i in c] for c in comp], "rounds": rounds,
            "likely": [(tasks[i]["task"], tasks[j]["task"], s) for (i, j), s in sorted(edges.items()) if s < threshold]}
