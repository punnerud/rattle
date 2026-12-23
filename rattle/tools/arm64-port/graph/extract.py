#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""Extracts the dependency graph of the Rattle tree for the arm64 macOS port into graph.json.

Levels (see README.md for how exact each one is):
  package   work packages of PLAN.md, with their plan dependencies and the files they own
  crate     rattle_library / rattle_binary targets of the BUILD.bazel files (as bootstrap/steps.sh reads them),
            plus the AnTT projects bootstrap/backend and bootstrap/backend-a64 and a few groups of plain files
  module    .rt files of every crate (from the `mod` tree of its root), .antt files of the two AnTT backends,
            and the plain files (scripts, C, Rust) the port touches
  function  functions of the compiler's backend crates (compiler/backend/**), or with --fn-level stage1 of every
            crate of stage 1, with an approximate call graph and exact MIR calls where a WORK has them
  test      ladder rungs and feature groups, oracle families, harness folders, crate test folders

Reads the repo only. Writes only graph.json next to this file.
Usage: nice -n 10 python3 extract.py [--mir WORKDIR ...] [--no-mir] [--quiet]
"""

import argparse
import fnmatch
import glob
import os
import re
import sys
import time

sys.dont_write_bytecode = True  # keep the folder clean
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from graphlib import (DEPENDS, GRAPH, REPO, TOP, clean_antt, clean_rt, expand_use, git, line_of,  # noqa: E402
                      line_starts, load_json, match_brace, read_text, rel, save_json, sha, tarjan)

PLAN_DIR = os.path.expanduser("~/Downloads/skjerm/experiments/rattle-arm64")
SCRATCH = os.path.join(TOP, "scratch")
SKIP_DIRS = {".git", "node_modules", "__pycache__"}
SKIP_TOP = {"build", "third_party", "antt"}  # only at the top of the repo
FUNCTION_ROOT = "compiler/backend/"

# ---------------------------------------------------------------------------------------------
# Evidence patterns. Each is (kind, regex, strong). Strong kinds make a node target-specific.
# Matched on source lines with comments removed (strings kept, so "/proc/..." is seen).

EVIDENCE_RT = [
    ("linux_syscall", re.compile(r"#\[\s*system_call\b|\bSYS_[A-Z0-9_]+\b|__NR_|\bexit_group\b|\bos::linux\b|\blinux::|"
                                 r"target_os\s*=\s*\"linux\"|\bepoll_|\bsignalfd\b|\binotify\b|\bsched_getaffinity\b|\bstatx\b|"
                                 r"\bgetdents64\b|\bmremap\b|\bfutex\b|(?<![.\w])clone3\b")),
    ("elf", re.compile(r"\bElf\w*|\bELF\w*|\be_ident\b|\bPT_(LOAD|DYNAMIC|TLS|GNU_\w+|NOTE|INTERP)\b|\bSHT_\w+|\bSHF_\w+|"
                       r"\bR_X86_64_\w+|\.note\.gnu|\bET_(DYN|EXEC|REL)\b|\bEM_X86_64\b|\bbuild_id\b|\bGNU_STACK\b")),
    ("proc", re.compile(r"\"/proc/|/proc/self")),
    ("target_name", re.compile(r"\"x86_64[^\"]*\"|target_arch\s*=\s*\"x86_64\"|\bX86_64Linux\b|\bx86_64_linux\b")),
    ("inline_asm", re.compile(r"\basm!\s*\(|\bglobal_asm!")),
    ("x86_isa", re.compile(r"\b(Rax|Rbx|Rcx|Rdx|Rsi|Rdi|Rsp|Rbp|R8|R9|R10|R11|R12|R13|R14|R15|Xmm\d+|Ymm\d+|Rip)\b|\bymm\d*\b|\bxmm\d+\b")),
]
PAGE_RE = re.compile(r"\b(4096|4095|0x1000|0xfff|0xFFF)\b|<<\s*12\b|>>\s*12\b")
PAGE_CONTEXT = re.compile(r"page|PAGE|Page")
TARGETS_ATTR = re.compile(r"#!\[\s*targets\s*\(")
A64_AWARE = re.compile(r"\bis_a64\b|aarch64|Arm64Macos|\bmacos\b|\bdarwin\b|\bmacho\b|\bMachO\b|\bA64\b")
GHOST_X86 = re.compile(r"Rattle\.x64_\w+|Rattle\.x86\w*|x64_refinement|x64_backend\.specs")

EVIDENCE_FILE = [  # scripts, C, Rust
    ("proc", re.compile(r"/proc/")),
    ("host_linux", re.compile(r"\bnproc\b|\bmusl\b|for-musl|rust-lld|--build-id|-z nodelete|-fuse-ld=bfd")),
    ("bash4?", re.compile(r"inherit_errexit|declare -A")),  # fine with Homebrew bash (P0.1); weak
    ("target_name", re.compile(r"x86_64-unknown-linux|x86_64-linux|target_arch\s*=\s*\"x86_64\"")),
    ("elf", re.compile(r"\bELF\b|\bElf64")),
    ("page4k", re.compile(r"\b4096\b.*[Pp]age|[Pp]age.*\b4096\b")),
]
EVIDENCE_ANTT = [
    ("x86_isa", re.compile(r"\bRattleMiniX86\b|\bX64\b|\bRax\b|\bRsp\b|\bRbp\b|\bR1[0-5]\b|\bRdi\b|\bRsi\b|\bymm\b|\bXmm\b")),
    ("elf", re.compile(r"\bElf\w*|\bELF\b|\bPT_LOAD\b|e_ident")),
    ("linux_syscall", re.compile(r"\bRattleLinux\b|\bsyscall\b|\bexit_group\b")),
    ("page4k", re.compile(r"\b4096\b|\b4095\b")),
]
STRONG = {"linux_syscall", "elf", "proc", "target_name", "inline_asm", "x86_direct", "x86_impl", "page4k",
          "host_linux", "x86_isa_antt"}
WEAK = {"x86_api", "x86_isa", "page4k?", "ghost_x86", "a64_aware", "bash4?"}

# Where the arm64 side already lives (class "ported" by location).
PORTED_PREFIXES = ["compiler/backend/arm64/", "compiler/backend/runtime/darwin/", "bootstrap/backend-a64/",
                   "compiler/backend/runtime/src/macos_arm64", "tools/a64-harness/", "bootstrap/mac-env.sh",
                   "bootstrap/stage0-cache.sh", "compiler/backend/link/src/macho"]

# A target-specific path whose arm64 twin exists covers it once the twin is done.
TWIN_SUBST = [("compiler/backend/x86/assembler/", "compiler/backend/arm64/assembler/"),
              ("bootstrap/backend/", "bootstrap/backend-a64/"),
              ("/elf.rt", "/macho.rt"), ("/elf/", "/macho/"), ("X64.antt", "A64.antt"),
              ("linux", "macos_arm64"), ("linux", "darwin"), ("x86", "arm64"), ("x64", "a64")]

# Feature words of the ladder's `needs` and the names of nodes that carry the feature (approximate).
FEATURES = {
    "floats": r"float|xmm|ucomis|fp\b|ieee|nan|round",
    "atomics": r"atomic|locked|fence|acquire|release|cas\b|swap",
    "wide_int": r"long|wide|u128|i128|division|remainder",
    "threads": r"thread|spawn|wait|wake|mutex|futex|ulock",
    "tls": r"thread_local|\btls\b|locals?\b",
    "panics": r"panic|unwind|overflow|refusal",
    "simd": r"vector|lane|simd|spread",
    "ffi": r"ffi|foreign|adapter|hosted|shim",
    "async": r"async|future|poll",
    "fs": r"\bfs\b|file|dir|stat|dirent",
    "env": r"env|args|argument",
    "signals": r"signal|sigpipe",
    "net": r"socket|net\b",
    "asm": r"asm",
    "linux": r"linux|syscall|system_call",
    "stdin": r"stdin|read",
    "processor": r"cpuid|processor|feature",
}
FEATURE_RES = {k: re.compile(v, re.I) for k, v in FEATURES.items()}

# x86-oracle vector families -> names of the lowering functions in arm64/assembler that they exercise.
ORACLE_FAMILIES = {
    "add": "alu arith", "sub": "alu arith", "adc": "alu with_carry", "sbb": "alu with_carry",
    "and": "alu logic", "or": "alu logic", "xor": "alu logic", "cmp": "alu arith", "test": "alu logic",
    "neg": "alu arith", "imul": "imul", "mul": "mul_wide", "div": "divide", "idiv": "divide",
    "shl": "shift shift_by", "shr": "shift shift_by", "sar": "shift shift_by", "setcc": "set",
    "cmov": "cmov", "mov": "mov set_constant materialize", "movabs": "mov set_constant materialize",
    "cqo": "cqo", "zeroextend": "extend", "signextend": "extend", "rorx": "rorx", "bits": "bits",
    "divfit": "divide", "idivfit": "divide", "facts": "alu arith logic with_carry",
}

TEST_EXTS = (".sh", ".py", ".c", ".rt", ".antt", ".s", ".S", ".jsonl", ".pl")

# ---------------------------------------------------------------------------------------------


class Out:
    def __init__(self):
        self.nodes = {}
        self.edges = []
        self.edge_keys = set()
        self.notes = []

    def node(self, nid, **kw):
        n = self.nodes.get(nid)
        if n is None:
            n = {"id": nid}
            self.nodes[nid] = n
        n.update(kw)
        return n

    def edge(self, a, b, kind, approx=False, how=None, line=None):
        if a == b or a is None or b is None:
            return
        key = (a, b, kind)
        if key in self.edge_keys:
            return
        self.edge_keys.add(key)
        e = {"from": a, "to": b, "kind": kind}
        if approx:
            e["approx"] = True
        if how:
            e["how"] = how
        if line:
            e["line"] = line
        self.edges.append(e)


def add_evidence(node, kind, path, line, text):
    ev = node.setdefault("evidence", [])
    counts = node.setdefault("evidence_counts", {})
    counts[kind] = counts.get(kind, 0) + 1
    if sum(1 for e in ev if e["kind"] == kind) < 3 and len(ev) < 12:
        ev.append({"kind": kind, "at": "%s:%d" % (path, line), "text": text.strip()[:140]})


def keep_dir(dirpath, d):
    if d in SKIP_DIRS or d.startswith("bazel-"):
        return False
    return not (os.path.abspath(dirpath) == REPO and d in SKIP_TOP)


def walk_files(root, exts):
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if keep_dir(dirpath, d))
        for f in sorted(files):
            if f.endswith(exts):
                yield os.path.join(dirpath, f)


# ---------------------------------------------------------------------------------------------
# Level: crate


def label_of(text, package):
    t = text.strip()
    if t.startswith("@"):
        return None
    if t.startswith(":"):
        return "%s:%s" % (package, t[1:])
    if t.startswith("//"):
        t = t[2:]
        if ":" not in t:
            t = "%s:%s" % (t, t.rsplit("/", 1)[-1])
        return t
    return None


def balanced(text, open_at, o="(", c=")"):
    depth = 0
    k = open_at
    in_str = None
    while k < len(text):
        ch = text[k]
        if in_str:
            if ch == "\\":
                k += 2
                continue
            if ch == in_str:
                in_str = None
        elif ch in "\"'":
            in_str = ch
        elif ch == "#":
            j = text.find("\n", k)
            k = len(text) if j < 0 else j
            continue
        elif ch == o:
            depth += 1
        elif ch == c:
            depth -= 1
            if depth == 0:
                return k + 1
        k += 1
    return len(text)


def list_attr(block, name):
    m = re.search(r"\b%s\s*=\s*\[" % name, block)
    if not m:
        return []
    end = balanced(block, m.end() - 1, "[", "]")
    return re.findall(r'"([^"]*)"', block[m.end():end])


def str_attr(block, name):
    m = re.search(r'\b%s\s*=\s*"([^"]*)"' % name, block)
    return m.group(1) if m else None


def extract_crates(out):
    crates = {}
    tests = []  # BUILD-declared tests that name a crate
    for path in walk_files(REPO, ("BUILD.bazel",)):
        package = os.path.dirname(rel(path))
        if package.startswith(("third_party", "build")):
            continue
        text = read_text(path)
        for m in re.finditer(r"^(rattle_library|rattle_binary|rattle_test|antt_library|printed_crate)\(", text, re.M):
            end = balanced(text, m.end() - 1)
            block = text[m.end():end]
            name = str_attr(block, "name")
            if not name:
                continue
            rule = m.group(1)
            label = "%s:%s" % (package, name)
            if rule == "antt_library":
                continue
            if rule == "printed_crate":  # generated by a build rule into build/PACKAGE/src/lib.rt
                rule = "rattle_library"
            deps = [d for d in (label_of(x, package) for x in list_attr(block, "deps")) if d]
            test_deps = [d for d in (label_of(x, package) for x in list_attr(block, "test_deps")) if d]
            uses_core = not re.search(r"\buses_core\s*=\s*False", block)
            if uses_core and label != "library/core:core":
                deps = ["library/core:core"] + [d for d in deps if d != "library/core:core"]
            root = str_attr(block, "root")
            if root:
                root = os.path.join(package, root)
            else:
                stem = "src/main" if rule in ("rattle_binary", "rattle_test") else "src/lib"
                root = os.path.join(package, stem + ".rt")
            generated = not os.path.exists(os.path.join(REPO, root))
            if generated and os.path.exists(os.path.join(REPO, "build", root)):
                root = os.path.join("build", root)
            crates[label] = {
                "label": label, "name": name, "package": package, "rule": rule, "root": root,
                "deps": deps, "test_deps": test_deps, "generated": generated,
                "proved": not re.search(r"\bproved\s*=\s*False", block),
                "is_test": rule == "rattle_test" or "/tests/" in "/" + package + "/" or package.startswith("tests"),
                "build_file": "%s:%d" % (rel(path), text.count("\n", 0, m.start()) + 1),
            }
    # closures for milestones
    def closure(top):
        seen, stack = set(), [top]
        while stack:
            c = stack.pop()
            if c in seen or c not in crates:
                continue
            seen.add(c)
            stack.extend(crates[c]["deps"])
        return seen

    stage1 = closure("compiler/cli/bootstrap:bootstrap")
    full = closure("compiler/cli/rattle:rattle")
    for label, c in crates.items():
        p = c["package"] + "/"
        if p.startswith("compiler/backend/x86/") and not p.startswith("compiler/backend/x86/assembler/"):
            ms = "M5"  # x86 inst/encode/machine/support: their A64 twins are P5.1/P5.2
        elif p.startswith(("compiler/backend/codegen/quick/", "compiler/backend/passes/quick-specialize/")):
            ms = "M5"
        elif p.startswith(("compiler/backend/codegen/optimizing/", "compiler/backend/passes/optimize/")):
            ms = "M6"
        elif p.startswith(("compiler/backend/refinement/", "logic/", "compiler/proving/")) or \
                re.search(r"/(proofs|specs|lemmas|theory)(/|$)", p):
            ms = "M7"
        elif p.startswith("library/"):
            ms = "M2"
        elif label in stage1:
            ms = "M3"
        elif label in full:
            ms = "M4"
        else:
            ms = "other"
        c["milestone"] = ms
        c["in_stage1"] = label in stage1
        c["in_rattle"] = label in full
        out.node("crate:" + label, level="crate", kind=c["rule"], path=c["package"], name=c["name"],
                 root=c["root"], milestone=ms, in_stage1=c["in_stage1"], in_rattle=c["in_rattle"],
                 generated=c["generated"], proved=c["proved"], test=c["is_test"], declared=c["build_file"])
    for label, c in crates.items():
        for d in c["deps"]:
            if d in crates:
                out.edge("crate:" + label, "crate:" + d, "depends", how="BUILD deps")
            else:
                out.notes.append("crate %s: dependency %s is not a rattle crate" % (label, d))
        for d in c["test_deps"]:
            if d in crates:
                out.edge("crate:" + label, "crate:" + d, "test-dep", how="BUILD test_deps")
    return crates


# ---------------------------------------------------------------------------------------------
# Level: module (.rt) and function


class Module:
    __slots__ = ("id", "crate", "path", "modpath", "children", "uses", "fns", "methods", "types", "enums",
                 "is_x86_crate", "text_code", "text_blank", "starts", "inline_spans", "pub_uses", "src", "_lines")

    def __init__(self, mid, crate, path, modpath):
        self.id = mid
        self.crate = crate
        self.path = path
        self.modpath = modpath
        self.children = {}
        self.uses = []  # (segs, alias, glob, line, is_pub)
        self.fns = {}  # free fn name -> [fn id]
        self.methods = []  # fn ids of methods defined in this file
        self.types = set()
        self.enums = {}  # name -> [variants]
        self.inline_spans = []


CLAUSES = {"ensures", "requires", "decreases", "invariant", "ghost", "reads", "writes", "panics", "terminates", "where",
           "total_if", "panics_only_if", "canceled", "always", "spec"}
# A clause that has a name, or a `*`: `ensures sum {`, `requires io {`, `ensures* {`, `ghost limit: {`
NAMED_CLAUSE = re.compile(r"\b(?:ensures|requires|always|ghost|canceled)\s*\*?\s*\w*\s*[:=]?\s*$")
KEYWORDS = {"if", "while", "match", "for", "return", "fn", "loop", "in", "as", "let", "mut", "ref", "move", "else",
            "Some", "None", "Ok", "Err", "Box", "Vec", "self", "Self", "super", "crate", "impl", "dyn", "where",
            "unsafe", "await", "break", "continue", "type", "struct", "enum", "use", "mod", "pub", "const", "static",
            "true", "false", "ensures", "requires", "ghost", "old", "new", "forall", "exists"}


def module_children_dir(path):
    base = os.path.basename(path)
    d = os.path.dirname(path)
    if base in ("lib.rt", "main.rt", "mod.rt"):
        return d
    return os.path.join(d, base[:-3])


def parse_crate_modules(out, crates, label, modules, by_file, fn_level):
    c = crates[label]
    if c["generated"]:
        return None
    root = c["root"]
    if not os.path.exists(os.path.join(REPO, root)):
        return None
    rootmod = None
    queue = [(root, [c["name"]], None)]
    while queue:
        path, modpath, parent = queue.pop(0)
        if path in by_file:  # a file shared by two crates (e.g. NAME and NAME.tests) belongs to the first
            if parent is not None:
                parent.children[modpath[-1]] = by_file[path]
            continue
        full = os.path.join(REPO, path)
        if not os.path.exists(full):
            out.notes.append("%s: module file %s is missing" % (label, path))
            continue
        mid = "mod:" + path
        m = Module(mid, label, path, modpath)
        modules[mid] = m
        by_file[path] = m
        if parent is not None:
            parent.children[modpath[-1]] = m
            out.edge(parent.id, mid, "contains")
        else:
            rootmod = m
        src = read_text(full)
        m.src = src
        code, blank = clean_rt(src)
        # ghost blocks hold AnTT references for proofs; take them out of the Rattle structure
        ghost_blank = blank
        for g in re.finditer(r"\bghost\s*\{", blank):
            e = match_brace(blank, g.end() - 1)
            seg = blank[g.start():e]
            ghost_blank = ghost_blank[:g.start()] + re.sub(r"[^\n]", " ", seg) + ghost_blank[e:]
        m.text_code, m.text_blank, m.starts = code, ghost_blank, line_starts(src)
        m._lines = code.split("\n")
        lines = src.count("\n") + 1
        out.node(mid, level="module", kind="rt", path=path, crate="crate:" + label, modpath="::".join(modpath),
                 lines=lines, own_hash=sha(src), milestone=c["milestone"])
        # inline modules
        for im in re.finditer(r"\bmod\s+([A-Za-z_]\w*)\s*\{", ghost_blank):
            e = match_brace(ghost_blank, im.end() - 1)
            m.inline_spans.append((im.end() - 1, e, im.group(1)))
        for im in re.finditer(r"(?:#\[\s*path\s*=\s*\"([^\"]*)\"\s*\]\s*)?(?:#\[[^\]]*\]\s*)*(?:pub(?:\([^)]*\))?\s+)?\bmod\s+([A-Za-z_]\w*)\s*;", ghost_blank):
            name = im.group(2)
            pathattr = None
            pm = re.search(r'#\[\s*path\s*=\s*"([^"]*)"', code[im.start():im.end()])
            if pm:
                pathattr = pm.group(1)
            inl = [s for s in m.inline_spans if s[0] < im.start() < s[1]]
            d = module_children_dir(path)
            for s in sorted(inl):
                d = os.path.join(d, s[2])
            if pathattr:
                cands = [os.path.normpath(os.path.join(os.path.dirname(path), pathattr)),
                         os.path.normpath(os.path.join(d, pathattr))]
            else:
                cands = [os.path.join(d, name + ".rt"), os.path.join(d, name, "mod.rt")]
            child = next((x for x in cands if os.path.exists(os.path.join(REPO, x))), None)
            if child is None:
                out.notes.append("%s: `mod %s;` in %s has no file" % (label, name, path))
                continue
            sub = modpath + [s[2] for s in sorted(inl)] + [name]
            queue.append((child, sub, m))
        # uses
        for um in re.finditer(r"(?:^|(?<=[;{}\]\n]))\s*(pub(?:\([^)]*\))?\s+)?use\s+([^;]*);", ghost_blank):
            body = um.group(2)
            if "{" in body and body.count("{") != body.count("}"):
                continue
            ln = line_of(m.starts, um.start(2))
            for segs, alias, glob_ in expand_use(body):
                if segs:
                    m.uses.append((segs, alias, glob_, ln, bool(um.group(1))))
        # types and enums
        for tm in re.finditer(r"\b(struct|enum|trait|type|union)\s+([A-Za-z_]\w*)", ghost_blank):
            m.types.add(tm.group(2))
            if tm.group(1) == "enum":
                bo = ghost_blank.find("{", tm.end())
                semi = ghost_blank.find(";", tm.end())
                if bo >= 0 and (semi < 0 or bo < semi):
                    e = match_brace(ghost_blank, bo)
                    inner = ghost_blank[bo + 1:e - 1]
                    # top-level variant names: identifiers at depth 0 followed by ( { , = or end
                    depth, variants, k = 0, [], 0
                    for tok in re.finditer(r"[A-Za-z_]\w*|[(){}\[\],=#]", inner):
                        t = tok.group(0)
                        if t in "({[":
                            depth += 1
                        elif t in ")}]":
                            depth -= 1
                        elif depth == 0 and t[0].isupper() and (k == 0 or prev in (",", "{")):
                            variants.append(t)
                        if depth == 0 and t not in "({[)}]":
                            prev = t
                        elif depth == 0:
                            prev = t
                        k += 1
                    m.enums[tm.group(2)] = variants
        # module-level evidence (functions add their own below)
        scan_evidence(out.nodes[mid], m, 0, len(src), c)
        if fn_level:
            parse_functions(out, m, c)
    return rootmod


def scan_evidence(node, m, a, b, crate):
    """Evidence lines in [a, b) of module m into node."""
    code = m.text_code
    la, lb = line_of(m.starts, a), line_of(m.starts, max(a, b - 1))
    lines = m._lines
    for ln in range(la, lb + 1):
        text = lines[ln - 1] if ln - 1 < len(lines) else ""
        if not text.strip() or TARGETS_ATTR.search(text):
            continue
        for kind, rx in EVIDENCE_RT:
            if rx.search(text):
                k = kind
                if kind == "x86_isa":
                    # x86 register names are the x86-shaped assembler API unless the crate is an x86 one
                    k = "x86_api" if not crate["package"].startswith("compiler/backend/x86/") else "x86_impl"
                add_evidence(node, k, m.path, ln, text)
        if PAGE_RE.search(text):
            strong_page = PAGE_CONTEXT.search(text) and not m.path.startswith("library/") and "unicode" not in m.path
            add_evidence(node, "page4k" if strong_page else "page4k?", m.path, ln, text)
        if A64_AWARE.search(text):
            add_evidence(node, "a64_aware", m.path, ln, text)
    # ghost references to x86 specs (proofs only; info)
    for g in GHOST_X86.finditer(m.src[a:b]):
        add_evidence(node, "ghost_x86", m.path, line_of(m.starts, a + g.start()), m.src[a + g.start():a + g.end()])
        break


def parse_functions(out, m, crate):
    blank = m.text_blank
    impl_spans = []
    for im in re.finditer(r"\bimpl\b", blank):
        k = im.end()
        # header to the first `{` at angle depth 0, unless a `;` comes first
        bo = blank.find("{", k)
        semi = blank.find(";", k)
        if bo < 0 or (0 <= semi < bo):
            continue
        header = blank[k:bo]
        header = re.sub(r"\bwhere\b.*", "", header, flags=re.S)
        h = header
        # drop leading generics
        h = h.strip()
        if h.startswith("<"):
            depth = 0
            for i, ch in enumerate(h):
                depth += (ch == "<") - (ch == ">")
                if depth == 0:
                    h = h[i + 1:]
                    break
        trait = None
        if re.search(r"\bfor\b", h):
            t, h = re.split(r"\bfor\b", h, maxsplit=1)
            tn = re.findall(r"[A-Za-z_]\w*", re.sub(r"<.*", "", t))
            trait = tn[-1] if tn else None
        names = re.findall(r"[A-Za-z_]\w*", re.sub(r"<.*", "", h, flags=re.S))
        names = [x for x in names if x not in ("dyn", "mut", "const")]
        selftype = names[-1] if names else "?"
        impl_spans.append((bo, match_brace(blank, bo), selftype, trait))
    for tm in re.finditer(r"\btrait\s+([A-Za-z_]\w*)", blank):
        bo = blank.find("{", tm.end())
        semi = blank.find(";", tm.end())
        if bo < 0 or (0 <= semi < bo):
            continue
        impl_spans.append((bo, match_brace(blank, bo), tm.group(1), tm.group(1) + "!trait"))
    bodies = []
    taken = {}
    for fm in re.finditer(r"\bfn\s+([A-Za-z_]\w*)", blank):
        start = fm.start()
        if any(a < start < b for a, b in bodies):
            continue  # nested fn: part of the outer one
        name = fm.group(1)
        po = blank.find("(", fm.end())
        if po < 0:
            continue
        k = balanced_rt(blank, po, "(", ")")
        body = None
        depth = 0
        while k < len(blank):
            ch = blank[k]
            if ch in "([":
                depth += 1
            elif ch in ")]":
                depth -= 1
            elif ch == ";" and depth == 0:
                break
            elif ch == "{" and depth == 0:
                before = re.findall(r"[A-Za-z_]\w*", blank[max(0, k - 40):k])
                word = before[-1] if before else ""
                e = match_brace(blank, k)
                if (word in CLAUSES or NAMED_CLAUSE.search(blank[max(0, k - 80):k])) and not blank[k - 1:k].isalnum():
                    k = e
                    continue
                body = (k, e)
                break
            k += 1
        if body is None:
            continue  # a declaration (trait method without default, extern)
        bodies.append((start, body[1]))
        enclosing = [s for s in impl_spans if s[0] < start < s[1]]
        enclosing.sort(key=lambda s: s[0])
        owner = enclosing[-1] if enclosing else None
        inl = [s[2] for s in sorted(m.inline_spans) if s[0] < start < s[1]]
        qual = "::".join(inl + ([owner[2]] if owner else []) + [name])
        fid = "fn:%s::%s" % (m.path, qual)
        if fid in taken:
            taken[fid] += 1
            fid = "%s#%d" % (fid, taken[fid])
        else:
            taken[fid] = 1
        ln = line_of(m.starts, start)
        lend = line_of(m.starts, body[1] - 1)
        node = out.node(fid, level="function", kind="method" if owner else "fn", path=m.path, line=ln,
                        end_line=lend, name=name, selftype=owner[2] if owner else None,
                        trait=(owner[3] if owner else None), module=m.id, crate="crate:" + m.crate,
                        lines=lend - ln + 1, own_hash=sha(m.src[start:body[1]]), milestone=out.nodes[m.id]["milestone"])
        out.edge(m.id, fid, "contains")
        if owner:
            m.methods.append(fid)
        elif not inl:
            m.fns.setdefault(name, []).append(fid)
        node["_span"] = (start, body[0], body[1])
        scan_evidence(node, m, start, body[1], crate)


def balanced_rt(text, open_at, o, c):
    depth = 0
    for k in range(open_at, len(text)):
        if text[k] == o:
            depth += 1
        elif text[k] == c:
            depth -= 1
            if depth == 0:
                return k + 1
    return len(text)


class Resolver:
    def __init__(self, crates, modules, roots):
        self.crates = crates
        self.modules = modules
        self.roots = roots  # crate label -> root Module
        self.externs = {}
        for label, c in crates.items():
            ex = {}
            for d in c["deps"] + c["test_deps"]:
                if d in crates:
                    ex[crates[d]["name"]] = d
            ex.setdefault(c["name"], label)
            self.externs[label] = ex
        self.parents = {}
        for m in modules.values():
            for ch in m.children.values():
                self.parents.setdefault(ch.id, m)
        self.memo = {}
        self.method_index = {}  # crate -> name -> [fid]
        self.self_index = {}  # crate -> (selftype, name) -> [fid]

    def start(self, m, first):
        if first == "crate":
            return self.roots.get(m.crate)
        if first == "self":
            return m
        if first == "super":
            return self.parents.get(m.id, m)
        return None

    def resolve(self, m, segs, depth=0):
        """(Module, rest) for a path written in module m, or (None, segs)."""
        key = (m.id, tuple(segs))
        if key in self.memo:
            return self.memo[key]
        self.memo[key] = (None, segs)  # cycle guard
        res = self._resolve(m, segs, depth)
        self.memo[key] = res
        return res

    def _resolve(self, m, segs, depth):
        if not segs or depth > 8:
            return (None, segs)
        first = segs[0]
        i = 0
        cur = None
        if first in ("crate", "self", "super"):
            cur = m
            while i < len(segs) and segs[i] in ("crate", "self", "super"):
                cur = self.start(cur, segs[i]) or cur
                i += 1
        elif first in m.children:
            cur = m.children[first]
            i = 1
        else:
            alias = self.import_of(m, first)
            if alias is not None:
                tm, rest = self.resolve(alias[0], alias[1], depth + 1)
                if tm is not None and not rest:
                    cur, i = tm, 1
                elif tm is not None:
                    return (tm, rest + segs[1:])
            if cur is None:
                ext = self.externs.get(m.crate, {}).get(first)
                if ext and ext in self.roots:
                    cur, i = self.roots[ext], 1
        if cur is None:
            return (None, segs)
        while i < len(segs):
            s = segs[i]
            if s in cur.children:
                cur = cur.children[s]
                i += 1
                continue
            if s == "super":
                cur = self.parents.get(cur.id, cur)
                i += 1
                continue
            alias = self.import_of(cur, s, pub_only=True)
            if alias is not None:
                tm, rest = self.resolve(alias[0], alias[1], depth + 1)
                if tm is not None and not rest:
                    cur = tm
                    i += 1
                    continue
                if tm is not None:
                    return (tm, rest + segs[i + 1:])
            break
        return (cur, segs[i:])

    def import_of(self, m, name, pub_only=False):
        """The (module, segs) a named import of `name` in m points at."""
        for segs, alias, glob_, ln, is_pub in m.uses:
            if glob_ or (pub_only and not is_pub):
                continue
            if (alias or segs[-1]) == name and segs[-1] != "self":
                if segs == [name] and alias is None:
                    # `use name;` names an extern crate
                    continue
                return (m, segs)
        return None

    def lookup(self, m, name, depth=0, seen=None):
        """What `name` means in module m: a list of ('fn', fid) | ('type', Module, name) |
        ('variant', Module, enum, name) | ('module', Module)."""
        seen = seen or set()
        if (m.id, name) in seen or depth > 6:
            return []
        seen.add((m.id, name))
        if name in m.fns:
            return [("fn", f) for f in m.fns[name]]
        if name in m.types:
            return [("type", m, name)]
        if name in m.children:
            return [("module", m.children[name])]
        imp = self.import_of(m, name)
        if imp is not None:
            tm, rest = self.resolve(imp[0], imp[1], depth + 1)
            if tm is not None:
                if not rest:
                    return [("module", tm)]
                if len(rest) == 1:
                    return self.lookup(tm, rest[0], depth + 1, seen)
                if len(rest) == 2:
                    if rest[0] in tm.enums and rest[1] in tm.enums[rest[0]]:
                        return [("variant", tm, rest[0], rest[1])]
                    return [("assoc", tm, rest[0], rest[1])]
            return []
        for segs, alias, glob_, ln, is_pub in m.uses:
            if not glob_:
                continue
            tm, rest = self.resolve(m, segs, depth + 1)
            if tm is None:
                continue
            if not rest:
                r = self.lookup(tm, name, depth + 1, seen)
                if r:
                    return r
            elif len(rest) == 1:
                owner = self.enum_owner(tm, rest[0])
                if owner and name in owner.enums.get(rest[0], []):
                    return [("variant", owner, rest[0], name)]
        return []

    def enum_owner(self, m, enum, depth=0):
        if enum in m.enums:
            return m
        r = self.lookup(m, enum)
        for x in r:
            if x[0] == "type" and enum in x[1].enums:
                return x[1]
        return None

    def build_method_index(self, fnodes):
        for fid, n in fnodes.items():
            if n["kind"] != "method":
                continue
            c = n["crate"][6:]
            self.method_index.setdefault(c, {}).setdefault(n["name"], []).append(fid)
            self.self_index.setdefault(c, {}).setdefault((n["selftype"], n["name"]), []).append(fid)

    def crate_closure(self, label, cache={}):
        if label in cache:
            return cache[label]
        seen, stack = [], [label]
        s = set()
        while stack:
            c = stack.pop()
            if c in s or c not in self.crates:
                continue
            s.add(c)
            seen.append(c)
            stack.extend(self.crates[c]["deps"])
        cache[label] = seen
        return seen


CALL_RE = re.compile(r"(\.\s*)?(?<![\w])((?:[A-Za-z_]\w*\s*::\s*)*)([A-Za-z_]\w*)\s*(?:::\s*<[^;{}()]*?>\s*)?(\(|!)")
IDENT_RE = re.compile(r"(?<![\w.:])([a-z_][a-z0-9_]*)\b(?!\s*(?:\(|::|!|:[^:]))")
PATH_RE = re.compile(r"(?<![\w:])([A-Za-z_]\w*)((?:\s*::\s*[A-Za-z_]\w*)+)")
METHOD_CAP = 6


def is_x86_module(r, mod):
    return mod is not None and r.crates[mod.crate]["package"].startswith("compiler/backend/x86/")


def link_functions(out, r, modules, fnodes, crates):
    r.build_method_index(fnodes)
    stats = {"calls": 0, "resolved": 0, "method_self": 0, "method_name": 0, "method_dropped": 0, "unresolved": 0,
             "refs": 0, "x86_names": 0}
    by_module = {}
    for fid, n in fnodes.items():
        by_module.setdefault(n["module"], []).append(fid)
    for mid, fids in by_module.items():
        m = modules[mid]
        crate = crates[m.crate]
        closure = r.crate_closure(m.crate)
        in_scope_fns = set(m.fns)
        for segs, alias, glob_, ln, is_pub in m.uses:
            if not glob_:
                in_scope_fns.add(alias or segs[-1])
        x86_names = {}
        for fid in fids:
            n = fnodes[fid]
            start, bo, be = n.pop("_span")
            body = m.text_blank[bo:be]
            unresolved = set()
            for cm in CALL_RE.finditer(body):
                dot, path, name, kind = cm.group(1), cm.group(2), cm.group(3), cm.group(4)
                if kind == "!" or name in KEYWORDS and not path:
                    continue
                stats["calls"] += 1
                ln = line_of(m.starts, bo + cm.start(3))
                segs = [s for s in re.split(r"\s*::\s*", path.strip()) if s] if path else []
                targets = []
                how = None
                if dot and not segs:
                    pre = body[max(0, cm.start() - 5):cm.start()]
                    if re.search(r"(?<![\w])self\s*$", pre) and n.get("selftype"):
                        targets = r.self_index.get(m.crate, {}).get((n["selftype"], name), [])
                        how = "method-self"
                    if not targets:
                        cands = []
                        for c in closure:
                            cands.extend(r.method_index.get(c, {}).get(name, []))
                        if 0 < len(cands) <= METHOD_CAP:
                            targets, how = cands, "method-name"
                        elif cands:
                            stats["method_dropped"] += 1
                            unresolved.add("." + name)
                            continue
                elif segs:
                    if segs[0] == "Self" and n.get("selftype"):
                        targets = r.self_index.get(m.crate, {}).get((n["selftype"], name), [])
                        how = "assoc-self"
                    else:
                        tm, rest = r.resolve(m, segs + [name])
                        if tm is not None:
                            if len(rest) == 1:
                                targets = [x[1] for x in r.lookup(tm, rest[0]) if x[0] == "fn"]
                                how = "path"
                            elif len(rest) == 2:
                                targets = r.self_index.get(tm.crate, {}).get((rest[0], rest[1]), [])
                                how = "assoc"
                        if not targets and len(segs) >= 1:
                            tname = segs[-1]
                            # Type::f with a local or imported type
                            look = r.lookup(m, tname) if len(segs) == 1 else []
                            for x in look:
                                if x[0] == "type":
                                    targets.extend(r.self_index.get(x[1].crate, {}).get((tname, name), []))
                                elif x[0] == "variant":
                                    pass
                            if not targets:
                                for c in closure:
                                    targets.extend(r.self_index.get(c, {}).get((tname, name), []))
                            how = "assoc-name"
                else:
                    look = r.lookup(m, name)
                    targets = [x[1] for x in look if x[0] == "fn"]
                    how = "local"
                    for x in look:
                        if x[0] in ("variant", "type") and is_x86_module(r, x[1]):
                            x86_names[name] = True
                if targets:
                    stats["resolved" if how not in ("method-self", "method-name") else
                          ("method_self" if how == "method-self" else "method_name")] += 1
                    for t in targets:
                        out.edge(fid, t, "calls", approx=True, how=how, line=ln)
                else:
                    stats["unresolved"] += 1
                    unresolved.add(("." if dot else "") + name)
            # function references (pointers) by name
            for im in IDENT_RE.finditer(body):
                nm = im.group(1)
                if nm in in_scope_fns and nm not in KEYWORDS:
                    for x in r.lookup(m, nm):
                        if x[0] == "fn":
                            out.edge(fid, x[1], "refs", approx=True, how="fn-value")
                            stats["refs"] += 1
            # x86 names used in the body: qualified paths and glob/named imports into an x86 crate
            for pm in PATH_RE.finditer(body):
                segs = [pm.group(1)] + [s for s in re.split(r"\s*::\s*", pm.group(2)) if s]
                tm, rest = r.resolve(m, segs)
                if tm is not None and tm.id != m.id:
                    out.edge(mid, tm.id, "path-ref", approx=True, how="qualified path")
                    if is_x86_module(r, tm):
                        k = "x86_api" if "x86/assembler" in r.crates[tm.crate]["package"] else "x86_direct"
                        add_evidence(n, k, m.path, line_of(m.starts, bo + pm.start()), m.src[bo + pm.start():bo + pm.end()])
            if unresolved:
                n["unresolved_calls"] = sorted(unresolved)[:200]
                n["unresolved_count"] = len(unresolved)
    stats["x86_names"] = 0
    return stats


def link_modules(out, r, modules):
    """`use` edges between modules, plus x86 evidence on use lines."""
    for m in modules.values():
        node = out.nodes[m.id]
        for segs, alias, glob_, ln, is_pub in m.uses:
            tm, rest = r.resolve(m, segs)
            if tm is None:
                continue
            if tm.id != m.id:
                out.edge(m.id, tm.id, "uses", how="use", line=ln)
            pkg = r.crates[tm.crate]["package"]
            if pkg.startswith("compiler/backend/x86/") and not r.crates[m.crate]["package"].startswith("compiler/backend/x86/"):
                k = "x86_api" if pkg.startswith("compiler/backend/x86/assembler") else "x86_direct"
                add_evidence(node, k, m.path, ln, "use " + "::".join(segs) + ("::*" if glob_ else ""))
        for segs, alias, glob_, ln, is_pub in m.uses:
            first = segs[0]
            if first not in ("crate", "self", "super") and first not in m.children and \
                    first not in r.externs.get(m.crate, {}) and first not in ("std", "core", "alloc") and \
                    r.import_of(m, first) is None and len(segs) > 1:
                out.notes.append("%s:%d: `use %s` names no dependency crate" % (m.path, ln, "::".join(segs)))
    # function evidence goes up into the module
    return


# ---------------------------------------------------------------------------------------------
# Level: module (.antt) for the two AnTT backends


def extract_antt(out):
    projects = {"bootstrap/backend": "RattleMini", "bootstrap/backend-a64": "RattleMiniA64"}
    mounts_seen = {}
    for proj, pname in projects.items():
        pj = load_json(os.path.join(REPO, proj, "antt-project.json"), {})
        name = pj.get("name", pname)
        mounts = pj.get("mounts", {})
        cid = "crate:antt:" + proj
        out.node(cid, level="crate", kind="antt_project", path=proj, name=name, milestone="M1",
                 in_stage1=False, in_rattle=False, generated=False)
        srcdir = os.path.join(REPO, proj, "src")
        names = {}
        for f in walk_files(srcdir, (".antt",)):
            relp = rel(f)
            modname = name + "." + os.path.relpath(f, srcdir)[:-5].replace("/", ".")
            names[modname] = relp
        alias_names = {}
        for mount, target in mounts.items():
            tp = os.path.normpath(os.path.join(REPO, proj, target))
            for other, oname in projects.items():
                if tp == os.path.join(REPO, other):
                    alias_names[mount] = load_json(os.path.join(REPO, other, "antt-project.json"), {}).get("name", oname)
        for modname, relp in names.items():
            src = read_text(os.path.join(REPO, relp))
            mid = "mod:" + relp
            n = out.node(mid, level="module", kind="antt", path=relp, crate=cid, modpath=modname,
                         lines=src.count("\n") + 1, own_hash=sha(src), milestone="M1")
            out.edge(cid, mid, "contains")
            code = clean_antt(src)
            for ln, text in enumerate(code.split("\n"), 1):
                im = re.match(r"\s*(?:from\s+([\w.]+)\s+use\b|use\s+([\w.]+))", text)
                if im:
                    target = im.group(1) or im.group(2)
                    parts = target.split(".")
                    head = parts[0]
                    if head in alias_names:
                        target = alias_names[head] + target[len(head):]
                    # longest prefix that is a module of a known project
                    found = None
                    for proj2, pname2 in projects.items():
                        pn = load_json(os.path.join(REPO, proj2, "antt-project.json"), {}).get("name", pname2)
                        if target == pn or target.startswith(pn + "."):
                            rest = target[len(pn) + 1:].split(".")
                            for k in range(len(rest), 0, -1):
                                cand = os.path.join(proj2, "src", *rest[:k]) + ".antt"
                                if os.path.exists(os.path.join(REPO, cand)):
                                    found = "mod:" + cand
                                    break
                    if found:
                        out.edge(mid, found, "imports", how="antt import", line=ln)
                    else:
                        # external: collapse to the mount (first two parts if dotted mount)
                        mount = next((mt for mt in sorted(mounts, key=len, reverse=True)
                                      if target == mt or target.startswith(mt + ".")), head)
                        eid = "ext:antt:" + mount
                        mounts_seen[eid] = mounts.get(mount, "")
                        out.node(eid, level="module", kind="antt_external", path=mounts.get(mount, ""), name=mount,
                                 crate=None, milestone="M1")
                        out.edge(mid, eid, "imports", how="antt import", line=ln)
                        if re.search(r"x64|x86|X86|Linux|linux", mount):
                            add_evidence(n, "ghost_x86" if proj.endswith("a64") else "x86_isa_antt", relp, ln, text)
                for kind, rx in EVIDENCE_ANTT:
                    if rx.search(text):
                        k = kind
                        if kind == "x86_isa":
                            k = "x86_isa_antt" if proj == "bootstrap/backend" else "x86_isa"
                        if kind == "page4k" and proj.endswith("a64"):
                            k = "page4k?"
                        if kind == "linux_syscall" and proj.endswith("a64"):
                            k = "a64_aware"
                        add_evidence(n, k, relp, ln, text)
    return mounts_seen


# ---------------------------------------------------------------------------------------------
# Plain files the port touches: scripts, C, Rust, assembly


FILE_GROUPS = [
    ("files:bootstrap-scripts", "bootstrap", ("*.sh",), False),
    ("files:stage0", "reference/stage0", ("*.sh",), False),
    ("files:image", "bootstrap/image", ("*.rs", "*.toml", "*.sh"), True),
    ("files:runtime-darwin", "compiler/backend/runtime/darwin", ("*.c", "*.h", "*.S", "*.s", "*.py", "*.sh"), True),
    ("files:backend-a64-container", "bootstrap/backend-a64/container", ("*",), True),
    ("files:backend-a64-runtime", "bootstrap/backend-a64/runtime", ("*",), True),
    ("files:a64-harness", "tools/a64-harness", ("*.c", "*.py", "*.sh", "*.s", "*.antt"), True),
]


def extract_files(out):
    for gid, d, pats, recursive in FILE_GROUPS:
        base = os.path.join(REPO, d)
        if not os.path.isdir(base):
            continue
        out.node(gid, level="crate", kind="files", path=d, name=gid[6:], milestone="M0" if "script" in gid or "stage0" in gid else "M2",
                 in_stage1=False, in_rattle=False, generated=False)
        it = walk_files(base, tuple()) if False else None
        files = []
        for dirpath, dirs, fs in os.walk(base):
            dirs[:] = sorted(x for x in dirs if keep_dir(dirpath, x) and x not in ("out", "t4", "stand-in"))
            if not recursive and dirpath != base:
                continue
            for f in sorted(fs):
                if any(fnmatch.fnmatch(f, p) for p in pats):
                    files.append(os.path.join(dirpath, f))
        for f in files:
            relp = rel(f)
            try:
                src = read_text(f)
            except Exception:
                continue
            if len(src) > 2_000_000 or "\0" in src[:4096]:
                continue
            mid = "mod:" + relp
            if mid in out.nodes:
                continue
            n = out.node(mid, level="module", kind="file", path=relp, crate=gid, lines=src.count("\n") + 1,
                         own_hash=sha(src), milestone=out.nodes[gid]["milestone"])
            out.edge(gid, mid, "contains")
            for ln, text in enumerate(src.split("\n"), 1):
                s = text.strip()
                if s.startswith(("#", "//")) and not s.startswith("#!") and not s.startswith("#include"):
                    continue
                for kind, rx in EVIDENCE_FILE:
                    if rx.search(text):
                        add_evidence(n, kind, relp, ln, text)
                if re.search(r"__APPLE__|darwin|Darwin|macos|arm64|aarch64", text):
                    add_evidence(n, "a64_aware", relp, ln, text)


# ---------------------------------------------------------------------------------------------
# Level: package (PLAN.md)


def expand_braces(s):
    m = re.search(r"\{([^{}]*)\}", s)
    if not m:
        return [s]
    out = []
    for alt in m.group(1).split(","):
        out.extend(expand_braces(s[:m.start()] + alt.strip() + s[m.end():]))
    return out


def all_repo_files():
    files = []
    for dirpath, dirs, fs in os.walk(REPO):
        dirs[:] = sorted(d for d in dirs if keep_dir(dirpath, d))
        for f in fs:
            files.append(os.path.relpath(os.path.join(dirpath, f), REPO))
    return files


PREFERRED_DIRS = ("bootstrap/", "reference/stage0/", "compiler/backend/", "compiler/")


def resolve_plan_files(tokens, repo_files, dirs_hint):
    """Plan file names to repo paths. A name without a folder is taken only near the package's other
    files, or when it is unique in a preferred folder. A folder alone is a hint, and is taken as files
    only when the row names no file at all. A name that ends in an ellipsis is left out."""
    resolved, unresolved, folders = set(), [], []
    for tok in tokens:
        tok = tok.strip().strip("`").rstrip(".,;:")
        if "\u2026" in tok or "..." in tok:
            unresolved.append(tok + " (elided)")
            continue
        tok = tok.rstrip("/")
        if not tok or not re.search(r"[A-Za-z]", tok):
            continue
        is_file = bool(re.search(r"\.(rt|antt|sh|c|h|rs|toml|json|s|S|py)$", tok)) or "*" in tok
        if not is_file:
            folders.append(tok)
            continue
        if "*" in tok:
            hits = [f for f in repo_files if fnmatch.fnmatch(f, tok) or fnmatch.fnmatch(f, "*/" + tok)]
        else:
            hits = [f for f in repo_files if f == tok or f.endswith("/" + tok)]
        if len(hits) > 1:
            near = [f for f in hits if any(f.startswith(d) for d in dirs_hint)]
            if near:
                hits = near
            elif "/" not in tok:
                for pref in PREFERRED_DIRS:
                    p = [f for f in hits if f.startswith(pref) and f.count("/") <= pref.count("/") + 3]
                    if len(p) == 1:
                        hits = p
                        break
                else:
                    hits = []
        if hits:
            resolved.update(hits)
        else:
            unresolved.append(tok)
    if not resolved:
        for tok in folders:
            hits = [f for f in repo_files if ("/" + tok + "/") in ("/" + f) and "/" in tok]
            if hits:
                resolved.update(hits)
            elif "/" in tok:
                unresolved.append(tok)
    return resolved, unresolved


def extract_packages(out, repo_files):
    plan = read_text(os.path.join(PLAN_DIR, "PLAN.md"))
    packages = {}
    milestone = None
    for line in plan.split("\n"):
        hm = re.match(r"###\s+(M\d)", line)
        if hm:
            milestone = hm.group(1)
        if not line.startswith("| P"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        pid = cells[0]
        if not re.match(r"P\d\.\d+[a-c]?(-c)?$", pid):
            continue
        if pid == "P5.3a-c":
            ids = ["P5.3a", "P5.3b", "P5.3c"]
        else:
            ids = [pid]
        for i in ids:
            row = {"id": i, "work": cells[1], "milestone": milestone, "row": line}
            if len(cells) >= 7:
                row.update(files=cells[2], lines=cells[3], test=cells[4], deps=cells[5], build=cells[6])
            else:
                row.update(files="", lines="", test="the P3.10 ladder built at dev level", deps="P3.10 (inferred)",
                           build="R")
            packages[i] = row
    allids = sorted(packages)

    def dep_ids(text):
        res = set()
        for a, b in re.findall(r"(P\d\.\d+)-(P\d\.\d+)", text):
            pa, pb = a[1:].split("."), b[1:].split(".")
            for i in allids:
                pi = i[1:].rstrip("abc").split(".")
                if pa[0] == pi[0] and int(pa[1]) <= int(pi[1]) <= int(pb[1]):
                    res.add(i)
        for t in re.findall(r"P\d\.\d+[a-c]?\*?", text):
            if t.endswith("*"):
                res.update(i for i in allids if i.startswith(t[:-1]))
            else:
                res.update(i for i in allids if i == t or (i.startswith(t) and i[len(t):] in ("a", "b", "c")))
        for m in re.findall(r"\bM(\d)\b", text):
            res.update(i for i in allids if packages[i]["milestone"] == "M" + m)
        return res

    for pid, row in packages.items():
        text = row["files"] + " " + row["work"]
        tokens = []
        for t in re.findall(r"[\w./{},*…+-]+", text):
            t = t.strip(",;:()")
            if re.search(r"\.(rt|antt|sh|c|h|rs|toml|json|s|S)\b|/", t) and re.search(r"[A-Za-z]", t):
                tokens.extend(x.strip(",;:()") for x in expand_braces(t))
        # make relative to repo: plan paths often start below compiler/backend or bootstrap
        dirs_hint = set()
        for t in tokens:
            t = t.replace("\u2026", "").strip("/")
            if "/" in t:
                exact = [f for f in repo_files if f.endswith("/" + t) or f == t]
                if len(exact) == 1:  # only an unambiguous name says where the package works
                    dirs_hint.add(os.path.dirname(exact[0]) + "/")
                if not re.search(r"\.\w+$", t):  # a folder: everything below it is near
                    for f in repo_files:
                        if ("/" + t + "/") in ("/" + f):
                            k = ("/" + f).index("/" + t + "/")
                            dirs_hint.add(f[:k + len(t)] + "/")
        files, unresolved = resolve_plan_files(tokens, repo_files, dirs_hint)
        files = sorted(f for f in files if not f.startswith(("build/", "third_party/")))
        deps = dep_ids(row["deps"]) - {pid}
        n = out.node("pkg:" + pid, level="package", kind="package", path="PLAN.md", name=row["work"][:120],
                     milestone=row["milestone"], plan_files=row["files"], plan_test=row["test"], plan_deps=row["deps"],
                     build=row["build"], files=files, files_unresolved=unresolved, own_hash=sha(row["row"]))
        for d in sorted(deps):
            out.edge("pkg:" + pid, "pkg:" + d, "plan-dep", how="PLAN.md Deps column" if "inferred" not in row["deps"]
                     else "inferred from PLAN.md text", approx="inferred" in row["deps"])
    # files the waves changed, by package
    for wave in ("wave1.json", "wave2.json"):
        data = load_json(os.path.join(PLAN_DIR, wave), [])
        for entry in data:
            if not isinstance(entry, dict):
                continue
            ids = set(re.findall(r"P\d\.\d+[a-c]?", entry.get("package", "")))
            for a, b, c2 in re.findall(r"P(\d\.\d+)([a-c])\s*\+\s*P\d\.\d+([a-c])", entry.get("package", "")):
                ids.update({"P%s%s" % (a, b), "P%s%s" % (a, c2)})
            changed = []
            for f in entry.get("files_changed", []):
                f = f.split(" ")[0]
                if f.startswith(REPO + "/"):
                    r_ = os.path.relpath(f, REPO)
                    if os.path.exists(os.path.join(REPO, r_)):
                        if os.path.isdir(os.path.join(REPO, r_)):
                            changed.extend(x for x in repo_files if x.startswith(r_.rstrip("/") + "/"))
                        else:
                            changed.append(r_)
            for pid in ids:
                if "pkg:" + pid in out.nodes:
                    n = out.nodes["pkg:" + pid]
                    n.setdefault("wave_files", [])
                    n["wave_files"] = sorted(set(n["wave_files"]) | set(changed))
                    n["wave"] = wave[:-5]
                    n["wave_status"] = entry.get("status")
    return packages


# ---------------------------------------------------------------------------------------------
# Level: test


def extract_tests(out, crates, repo_files):
    cat = load_json(os.path.join(REPO, "tools/arm64-ladder/catalog.json"), {})
    a64_mods = [n for n in out.nodes if n.startswith("mod:bootstrap/backend-a64/src/")]
    shim = [n for n in out.nodes if n.startswith("mod:compiler/backend/runtime/darwin/") and n.endswith((".c", ".h"))]
    # rung nodes: the stage0 pipeline every program of the rung runs through
    programs = cat.get("programs", [])
    rungs = {}
    for p in programs:
        rungs.setdefault(p.get("rung"), []).append(p)
    for rid, ps in rungs.items():
        if rid is None:
            continue
        tid = "test:rung:" + rid
        ps_sorted = sorted(ps, key=lambda p: (p.get("size", {}).get("lines", 0), p["id"]))
        ms = rid.split(".")[0].upper()
        out.node(tid, level="test", kind="ladder_rung", path="tools/arm64-ladder/catalog.json", milestone=ms,
                 count=len(ps), smallest=[p["id"] for p in ps_sorted[:5] if p.get("runnable")],
                 command="tools/arm64-ladder/run.sh (rung %s)" % rid)
        if ms in ("M1", "M2"):
            for m in a64_mods:
                out.edge(tid, m, "exercises", approx=True, how="stage0 with BACKEND=backend-a64")
        if ms == "M2":
            for m in shim:
                out.edge(tid, m, "exercises", approx=True, how="std through the shim")
        labels = set()
        for p in ps:
            labels.update(x[2:] if x.startswith("//") else x for x in p.get("crates", []))
        for lb in labels:
            if lb in crates:
                out.edge(tid, "crate:" + lb, "exercises", approx=True, how="crate list of a program")
    # feature groups
    feats = {}
    for p in programs:
        for f in p.get("needs", []):
            feats.setdefault(f, []).append(p)
    backend_targets = [n for n, d in out.nodes.items() if d.get("level") in ("module", "function")
                       and d.get("path", "").startswith(("compiler/backend/codegen/baseline/", "compiler/backend/runtime/",
                                                         "compiler/backend/abi/", "compiler/backend/arm64/",
                                                         "bootstrap/backend-a64/", "compiler/backend/codegen/src/"))]
    for f, ps in feats.items():
        rx = FEATURE_RES.get(f)
        tid = "test:feature:" + f
        ps_sorted = sorted([p for p in ps if p.get("runnable")], key=lambda p: (p.get("size", {}).get("lines", 0), p["id"]))
        out.node(tid, level="test", kind="ladder_feature", path="tools/arm64-ladder/catalog.json", count=len(ps),
                 smallest=[p["id"] for p in ps_sorted[:5]], rungs=sorted({p.get("rung") for p in ps if p.get("rung")}),
                 command="tools/arm64-ladder/run.sh on the programs that need %s" % f)
        if rx is None:
            continue
        for n in backend_targets:
            d = out.nodes[n]
            key = (d.get("name") or "") + " " + d.get("path", "")
            if d.get("level") == "function":
                key = (d.get("name") or "") + " " + (d.get("selftype") or "")
            if rx.search(key):
                out.edge(tid, n, "exercises", approx=True, how="feature word %s" % f)
    # oracle families
    vecdir = os.path.join(REPO, "tools/x86-oracle/vectors")
    arm_fns = {n: d for n, d in out.nodes.items() if d.get("level") == "function"
               and d.get("path", "").startswith("compiler/backend/arm64/assembler/")}
    for f in sorted(glob.glob(os.path.join(vecdir, "*.jsonl"))):
        fam = os.path.basename(f)[:-6]
        tid = "test:oracle:" + fam
        out.node(tid, level="test", kind="oracle_family", path=rel(f), own_hash=sha(read_text(f)),
                 command="python3 tools/x86-oracle/oracle.py replay %s ; tools/x86-oracle/replay" % rel(f))
        names = set(ORACLE_FAMILIES.get(fam, fam).split())
        for n, d in arm_fns.items():
            if d["name"] in names:
                out.edge(tid, n, "exercises", approx=True, how="oracle family -> lowering by name")
        for mod in ("mod:compiler/backend/arm64/assembler/src/flags.rt", "mod:compiler/backend/arm64/assembler/src/encode.rt"):
            if mod in out.nodes:
                out.edge(tid, mod, "exercises", approx=True, how="every family goes through encode and flags")
    # a64-harness folders
    hdir = os.path.join(REPO, "tools/a64-harness")
    harness_map = {"calls": ["Statements/Calls", "Frames"], "commands": ["Commands", "Streams"],
                   "floats": ["Statements/Floats", "Statements/Atomics"], "m1": None, ".": ["A64", "Words", "Arithmetic", "Numbers"]}
    for sub, mods in harness_map.items():
        p = os.path.join(hdir, sub) if sub != "." else hdir
        if not os.path.exists(p):
            continue
        tid = "test:harness:" + (sub if sub != "." else "words")
        out.node(tid, level="test", kind="harness", path=rel(p),
                 command="tools/a64-harness/%s" % ("run-cases.sh" if sub == "." else sub + "/run.sh"))
        targets = a64_mods if mods is None else ["mod:bootstrap/backend-a64/src/%s.antt" % x for x in mods]
        for t in targets:
            if t in out.nodes:
                out.edge(tid, t, "exercises", approx=sub == "m1", how="harness folder -> module by name")
    # crate test folders (tests/ next to src/) and their stage0 crate lists
    for label, c in crates.items():
        tdir = os.path.join(REPO, c["package"], "tests")
        if c["package"].count("/") < 1 or not os.path.isdir(tdir):
            continue
        if not c["package"].startswith(("compiler/backend/", "compiler/resolve", "compiler/driver", "compiler/syntax",
                                        "compiler/cli")):
            continue
        scripts = [x for x in repo_files if x.startswith(c["package"] + "/tests/") and x.endswith(TEST_EXTS)
                   and "/programs/" not in x]
        if not scripts:
            continue
        tid = "test:crate:" + c["package"]
        if tid in out.nodes:
            continue
        runner = [x for x in scripts if x.endswith("run.sh")]
        out.node(tid, level="test", kind="crate_tests", path=c["package"] + "/tests", files=len(scripts),
                 command=" ; ".join(runner[:4]) or "see %s/tests" % c["package"])
        out.edge(tid, "crate:" + label, "exercises", how="tests/ beside the crate")
        for cl in [x for x in scripts if x.endswith("/crates")]:
            for line in read_text(os.path.join(REPO, cl)).split("\n"):
                parts = line.split()
                if parts:
                    for l2, c2 in crates.items():
                        if c2["name"] == parts[0] and c2["package"].startswith("compiler/") and len(parts) > 1 \
                                and c2["package"] in parts[1]:
                            out.edge(tid, "crate:" + l2, "exercises", how="stage0 crate list " + cl)
    # runtime/darwin tests
    rdt = "compiler/backend/runtime/darwin/tests"
    if os.path.isdir(os.path.join(REPO, rdt)):
        out.node("test:crate:" + rdt, level="test", kind="c_tests", path=rdt,
                 command="see %s (clang, ASan/UBSan)" % rdt)
        for m in shim:
            out.edge("test:crate:" + rdt, m, "exercises", how="C tests of the shim")
    # per-package reference tests in tools/arm64-port
    pdir = os.path.join(REPO, "tools/arm64-port")
    for sub in sorted(os.listdir(pdir)):
        if not re.match(r"P\d", sub):
            continue
        tid = "test:port:" + sub
        out.node(tid, level="test", kind="package_tests", path="tools/arm64-port/" + sub,
                 command="see tools/arm64-port/%s" % sub)
        for pid in re.findall(r"P\d\.\d+[a-c]?", sub) or [sub]:
            pn = out.nodes.get("pkg:" + pid)
            if pn:
                out.edge(tid, "pkg:" + pid, "exercises", how="reference tests of the package")
                for f in set(pn.get("files", [])) | set(pn.get("wave_files", [])):
                    if "mod:" + f in out.nodes:
                        out.edge(tid, "mod:" + f, "exercises", approx=True, how="package files")


# ---------------------------------------------------------------------------------------------
# Exact calls from a stage0 WORK folder (MIR), when one holds the crate


REC_RE = re.compile(r"record \{id = (\d+); name = ((?:\d+ ∷ )*)\[\]; parent = (\d+); crate = (\d+);")


def chars(s):
    return "".join(chr(int(c)) for c in s.split(" ∷ ") if c.strip())


def import_mir(out, workdirs, modules, crates):
    stats = []
    file_hash = {}
    for m in modules.values():
        file_hash.setdefault(sha(m.src), []).append(m)
    for w in workdirs:
        if not os.path.isdir(w):
            continue
        items = {}
        crate_of = {}
        for f in glob.glob(os.path.join(w, "Crate_*")):
            if f.endswith((".log", ".antt")) or "." in os.path.basename(f):
                continue
            try:
                s = read_text(f)
            except OSError:
                continue
            for mm in REC_RE.finditer(s):
                iid = int(mm.group(1))
                kind = re.search(r"syntax = (A\.\w+)", s[mm.end():mm.end() + 20000])
                items[iid] = (chars(mm.group(2)), int(mm.group(3)), int(mm.group(4)), kind.group(1) if kind else "")
            crate_of[os.path.basename(f)[6:]] = True
        # which repo crate each WORK crate is: by its pieces' contents
        pieces = glob.glob(os.path.join(w, "pieces", "*"))
        work_to_repo = {}
        stale = {}
        for pf in pieces:
            cname = os.path.basename(pf).split(".")[0]
            try:
                h = sha(read_text(pf))
            except Exception:
                continue
            for m in file_hash.get(h, []):
                work_to_repo.setdefault(cname, {}).setdefault(m.crate, 0)
                work_to_repo[cname][m.crate] += 1
            if h not in file_hash:
                stale[cname] = stale.get(cname, 0) + 1
        mapping = {c: max(v, key=v.get) for c, v in work_to_repo.items()}
        # path of an item: names up to its crate, skipping impl blocks
        def path_of(iid, depth=0):
            it = items.get(iid)
            if it is None or depth > 20:
                return None
            name, parent, crate, kind = it
            if iid == crate or parent == iid:
                return [name]
            pp = path_of(parent, depth + 1)
            if pp is None:
                return None
            if kind == "A.impl_item" or not name:
                return pp
            return pp + [name]
        fn_by_path = {}
        for fid, n in out.nodes.items():
            if n.get("level") != "function":
                continue
            m = modules.get(n["module"])
            if m is None:
                continue
            fn_by_path.setdefault((m.crate, tuple(m.modpath[1:]), n["name"]), []).append(fid)
        defs = 0
        edges = 0
        matched = 0
        spl = re.compile(r"of_code (\d+) record")
        fnre = re.compile(r"M\.function (\d+)")
        methods = 0

        def node_for(iid):
            p = path_of(iid)
            if not p or len(p) < 2:
                return None
            root = items.get(iid)
            wcrate = items.get(root[2], ("",))[0] if root else ""
            label = mapping.get(wcrate)
            if not label:
                return None
            key = (label, tuple(p[1:-1]), p[-1])
            c = fn_by_path.get(key)
            return c
        for f in glob.glob(os.path.join(w, "Mir*")):
            if not re.match(r"Mir\d+$", os.path.basename(f)):
                continue
            try:  # a WORK folder may be in use: files come and go
                s = read_text(f)
            except OSError:
                continue
            parts = spl.split(s)
            for i in range(1, len(parts), 2):
                caller = int(parts[i])
                src = node_for(caller)
                if not src:
                    continue
                defs += 1
                methods += parts[i + 1].count("M.method")
                for callee in set(int(x) for x in fnre.findall(parts[i + 1])):
                    dst = node_for(callee)
                    if not dst:
                        continue
                    for a in src:
                        for b in dst:
                            out.edge(a, b, "calls-exact", how="MIR in " + os.path.relpath(w, TOP))
                            edges += 1
                matched += 1
        stats.append({"work": os.path.relpath(w, TOP), "crates": mapping, "stale_pieces": stale,
                      "functions_with_mir": defs, "exact_edges": edges, "trait_method_calls_unresolved": methods})
    return stats


def default_workdirs():
    """WORK folders that hold MIR of compiler crates (not only core/std)."""
    found = []
    for d in glob.glob(os.path.join(SCRATCH, "**", "Crate_*"), recursive=True):
        base = os.path.basename(d)
        if base.endswith((".log", ".antt")) or base[6:] in ("core", "std", "app", "alloc", "heap", "global", "os",
                                                             "access", "hello", "std_lemmas", "goal_lemmas"):
            continue
        w = os.path.dirname(d)
        if w not in found and glob.glob(os.path.join(w, "Mir1*")):
            found.append(w)
    return sorted(found)


# ---------------------------------------------------------------------------------------------
# Classification, twins, hashes


def classify(out, crates):
    nodes = out.nodes
    for nid, n in nodes.items():
        lvl = n.get("level")
        if lvl not in ("module", "function", "crate"):
            continue
        path = n.get("path", "") or ""
        counts = n.get("evidence_counts", {})
        strong = sorted(k for k in counts if k in STRONG)
        weak = sorted(k for k in counts if k in WEAK)
        if path.startswith("compiler/backend/x86/") and lvl != "crate":
            strong = sorted(set(strong) | {"x86_impl"})
        if n.get("kind") == "antt" and path.startswith("bootstrap/backend/"):
            strong = sorted(set(strong) | {"x86_isa_antt"})
        if lvl == "crate":
            continue
        if n.get("kind") == "antt_external":
            n["class"] = "unknown"
            continue
        if any(path.startswith(p) for p in PORTED_PREFIXES):
            cls = "ported"
        elif strong:
            cls = "target-specific"
        elif "x86_api" in weak:
            cls = "target-specific"
        elif n.get("kind") in ("rt", "antt", "file", "fn", "method"):
            cls = "target-neutral"
        else:
            cls = "unknown"
        n["class"] = cls
        if cls == "target-specific":
            n["severity"] = "direct" if strong else "x86-api"
            n["strong"] = strong
    # functions: x86-api evidence inherited from module glob imports of x86 names is in module; a function
    # whose module imports x86 names and whose body uses them gets x86_api through scan_evidence's x86_isa.
    # modules take the strongest class of their functions
    for nid, n in nodes.items():
        if n.get("level") == "function" and n.get("class") == "target-specific":
            m = nodes.get(n["module"])
            if m and m.get("class") == "target-neutral":
                m["class"] = "target-specific"
                m["severity"] = n["severity"]
                m["strong"] = n.get("strong", [])
            elif m and m.get("class") == "target-specific" and n["severity"] == "direct" and m.get("severity") != "direct":
                m["severity"] = "direct"
                m["strong"] = sorted(set(m.get("strong", [])) | set(n.get("strong", [])))
    # twins
    files = set(n["path"] for n in nodes.values() if n.get("level") == "module" and n.get("path"))
    for nid, n in nodes.items():
        if n.get("level") not in ("module", "function") or n.get("class") != "target-specific":
            continue
        p = n["path"]
        for a, b in TWIN_SUBST:
            if a in p:
                t = p.replace(a, b, 1)
                if t in files:
                    n["twin"] = "mod:" + t
                    break
                td = os.path.dirname(t)
                if a.endswith("/") and os.path.isdir(os.path.join(REPO, td)):
                    n["twin"] = "dir:" + td
                    break
    # crate summaries
    agg = {}
    for nid, n in nodes.items():
        if n.get("level") == "module" and n.get("crate"):
            a = agg.setdefault(n["crate"], {"modules": 0, "target-specific": 0, "direct": 0, "ported": 0, "lines": 0})
            a["modules"] += 1
            a["lines"] += n.get("lines", 0)
            if n.get("class") == "target-specific":
                a["target-specific"] += 1
                if n.get("severity") == "direct":
                    a["direct"] += 1
            if n.get("class") == "ported":
                a["ported"] += 1
    for cid, a in agg.items():
        if cid in nodes:
            c = nodes[cid]
            c["summary"] = a
            if a["ported"] and a["ported"] == a["modules"]:
                c["class"] = "ported"
            elif a["target-specific"]:
                c["class"] = "target-specific"
                c["severity"] = "direct" if a["direct"] else "x86-api"
            elif a["modules"]:
                c["class"] = "target-neutral"
            else:
                c["class"] = "unknown"
    for nid, n in nodes.items():
        if n.get("level") == "crate" and "class" not in n:
            n["class"] = "unknown"  # generated or unparsed


def merkle(out):
    """hash = H(own_hash, sorted hashes of what it depends on); a cycle shares one component hash."""
    nodes = out.nodes
    succ = {}
    for e in out.edges:
        if e["kind"] in DEPENDS:
            succ.setdefault(e["from"], []).append(e["to"])
    # a module/crate also covers what it contains
    contains = {}
    for e in out.edges:
        if e["kind"] == "contains":
            contains.setdefault(e["from"], []).append(e["to"])
    ids = list(nodes)
    comps = tarjan(ids, lambda n: succ.get(n, []))  # sinks first
    comp_of = {}
    for i, comp in enumerate(comps):
        for n in comp:
            comp_of[n] = i
    comp_hash = {}
    for i, comp in enumerate(comps):
        own = sorted(nodes[n].get("own_hash") or sha(n) for n in comp)
        deps = set()
        for n in comp:
            for t in succ.get(n, []):
                if comp_of.get(t) != i and comp_of.get(t) in comp_hash:
                    deps.add(comp_hash[comp_of[t]])
        comp_hash[i] = sha("|".join(own) + "#" + "|".join(sorted(deps)))
    for n in ids:
        nodes[n]["hash"] = sha((nodes[n].get("own_hash") or n) + "@" + comp_hash[comp_of[n]])
    # containers: own hash from their children if they have none
    for n in ids:
        if not nodes[n].get("own_hash") and n in contains:
            nodes[n]["own_hash"] = sha("|".join(sorted(nodes[c].get("own_hash", "") for c in contains[n])))
    big = [c for c in comps if len(c) > 1]
    return big


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mir", action="append", default=None, help="a stage0 WORK folder with MIR (repeatable)")
    ap.add_argument("--no-mir", action="store_true", help="do not read MIR from scratch/")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--out", default=GRAPH)
    ap.add_argument("--fn-level", choices=("backend", "stage1"), default="backend",
                    help="functions of compiler/backend/** only (default), or also of every other crate of stage 1 "
                         "(with --mir scratch/stage1-work it reads 740 MB of MIR; a run took over 20 minutes)")
    args = ap.parse_args()
    t0 = time.time()
    say = (lambda *a: None) if args.quiet else (lambda *a: print(*a, file=sys.stderr))
    out = Out()
    repo_files = all_repo_files()
    say("repo files:", len(repo_files))
    crates = extract_crates(out)
    say("crates:", len(crates))
    modules, by_file, roots = {}, {}, {}
    order = sorted(crates, key=lambda l: (crates[l]["is_test"], l))
    for label in order:
        fn_level = not crates[label]["is_test"] and (crates[label]["package"].startswith(FUNCTION_ROOT) or
                                                     (args.fn_level == "stage1" and crates[label]["in_stage1"]))
        rm = parse_crate_modules(out, crates, label, modules, by_file, fn_level)
        if rm is not None:
            roots[label] = rm
            out.edge("crate:" + label, rm.id, "contains")
    say("rt modules:", len(modules), "%.1fs" % (time.time() - t0))
    r = Resolver(crates, modules, roots)
    link_modules(out, r, modules)
    fnodes = {k: v for k, v in out.nodes.items() if v.get("level") == "function"}
    fstats = link_functions(out, r, modules, fnodes, crates)
    say("functions:", len(fnodes), fstats, "%.1fs" % (time.time() - t0))
    # module edges from calls
    for e in list(out.edges):
        if e["kind"] == "calls":
            a = out.nodes[e["from"]]["module"]
            b = out.nodes[e["to"]]["module"]
            if a != b:
                out.edge(a, b, "calls", approx=True, how="a function calls one there")
    extract_antt(out)
    extract_files(out)
    extract_packages(out, repo_files)
    mir_stats = []
    if not args.no_mir:
        wd = args.mir if args.mir else default_workdirs()
        say("MIR from:", wd)
        mir_stats = import_mir(out, wd, modules, crates)
    classify(out, crates)
    extract_tests(out, crates, repo_files)
    # package ownership edges (files the plan or a wave names)
    for nid, n in list(out.nodes.items()):
        if n.get("level") != "package":
            continue
        for f in sorted(set(n.get("files", [])) | set(n.get("wave_files", []))):
            if "mod:" + f in out.nodes:
                out.edge(nid, "mod:" + f, "owns", how="PLAN.md files" if f in n.get("files", []) else n.get("wave"))
    cycles = merkle(out)
    # exact-vs-approximate agreement where both exist
    agree = {"exact": 0, "also_approx": 0}
    approx_pairs = set((e["from"], e["to"]) for e in out.edges if e["kind"] in ("calls", "refs"))
    for e in out.edges:
        if e["kind"] == "calls-exact":
            agree["exact"] += 1
            agree["also_approx"] += (e["from"], e["to"]) in approx_pairs
    counts = {}
    for n in out.nodes.values():
        counts.setdefault(n["level"], 0)
        counts[n["level"]] += 1
    ecounts = {}
    for e in out.edges:
        ecounts[e["kind"]] = ecounts.get(e["kind"], 0) + 1
    head = git("rev-parse", "HEAD").strip()
    data = {
        "meta": {
            "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "repo": REPO, "git_head": head,
            "dirty_files": [l[3:] for l in git("status", "--short").split("\n") if l.strip()],
            "node_counts": counts, "edge_counts": ecounts,
            "function_link_stats": fstats, "mir": mir_stats, "exact_vs_approx": agree,
            "cycles": [{"size": len(c), "levels": sorted({out.nodes[x]["level"] for x in c}), "sample": sorted(c)[:6]}
                       for c in sorted(cycles, key=len, reverse=True)[:200]],
            "cycle_count": len(cycles),
            "notes": out.notes[:300], "note_count": len(out.notes),
            "seconds": round(time.time() - t0, 1),
            "approximate": {
                "package": "PLAN.md tables; file names resolved by suffix match (files_unresolved lists misses); P5 deps inferred",
                "crate": "exact as declared in BUILD.bazel deps (the list bootstrap/steps.sh reads)",
                "module": "mod tree exact; `use` resolution by path through modules and pub re-exports; macros and cfg ignored",
                "function": "approximate: free calls by scope, self.method by impl type, other .method by name (<= %d candidates), "
                            "fn values by name; generics, dyn, closures and macros are not followed" % METHOD_CAP,
                "test": "approximate: ladder by crate lists and `needs` words, oracle families by lowering names, harness by folder",
            },
        },
        "nodes": out.nodes,
        "edges": out.edges,
    }
    save_json(args.out, data, compact=True)
    say("wrote", args.out, counts, "%.1fs" % (time.time() - t0))


if __name__ == "__main__":
    main()
