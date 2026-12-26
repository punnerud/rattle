#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""std_allows.py: checks the Mac's std/macos/specs/Allows.antt, which says which calls each function of std may make.

std's theorem refuses a function that makes a call that it isn't allowed, and says nothing of one that is allowed and
never made. So this holds each allowed name two ways:

  linux   Linux's Allows.antt allows the same function the call that this one stands for (`RENAMED`). What is allowed
          here and not there needs a path in the source.
  source  Each allowed name has a path in std's source from the function to a function that makes that call.

The paths are found by name and not by type: a call `x.m()` goes to each method `m` of the types that the caller's file
names. So the second check can take a path that the program can't take; it can't see that a call is never made on the
path that is there. `std_allows.txt` has every allowed name with no path that the search finds, as `ENTRY NAME kind reason`:

  hand      the function makes the call, in a way that the search can't see, which the reason says: it was read.
  drop      `close`, where Linux's allows it and the search finds no path on Linux either. Not read one by one.
  dispatch  a call of reading, writing or seeking, likewise: a trait's method, or one of a type that isn't named.
  other     anything else, likewise.

Only the first are checked against the source; the rest are only compared with Linux's list. An allowed name too many
gives a function a wider permission than it needs, and std's theorem doesn't see it. It fails on a name with no path
that isn't listed, and on a line that no longer holds. `--write` writes the lines but the reasons of `hand` again."""
import collections
import os
import re
import sys
import tempfile

import lay_std
from std_items import blocks, normal, stripped

HERE = os.path.dirname(os.path.realpath(__file__))
ENTRY = re.compile(r'\("([^"]+)",\s*(?:calls_named \[([^\]]*)\]|[A-Za-z_]+)')

# What a call of Linux's is on macOS. A name that isn't here is the same on both.
RENAMED = {
    "newfstatat": ["fstatat"], "statx": ["fstatat"], "lstat": ["fstatat"], "pread64": ["pread"], "pwrite64": ["pwrite"],
    "getdents64": ["getattrlistbulk"], "getrandom": ["getentropy"], "fsync": ["fcntl_fullfsync"],
    "fdatasync": ["fcntl_fullfsync"], "mkdir": ["mkdirat"], "rmdir": ["unlinkat"], "symlink": ["symlinkat"],
    "readlink": ["readlinkat", "proc_pidpath", "getpid"], "chmod": ["fchmodat"], "chown": ["fchownat"],
    "lchown": ["fchownat"], "utimensat": ["futimens"], "renameat2": ["renameatx_np"],
    "copy_file_range": ["fcopyfile_data"], "ioctl_tcgets": ["ioctl_tiocgeta"], "sched_getaffinity": ["sysconf"],
    "accept4": ["accept", "fcntl_setfd"], "recvfrom_no_address": ["recvfrom"], "pipe2": ["pipe", "fcntl_setfd"],
    "getcwd": ["openat", "fcntl_getpath", "close"], "socket": ["socket", "fcntl_setfd", "setsockopt_nosigpipe"],
    "socketpair": ["socketpair", "fcntl_setfd", "setsockopt_nosigpipe"],
}


def allowances(path):
    with open(path) as f:
        text = f.read()
    text = text[text.index("allowances = ["):]
    return {m[1]: set(re.findall(r'"([^"]+)"', m[2] or "")) for m in ENTRY.finditer(text)}


class Function:
    def __init__(self, key, file, owner, name, body):
        self.key, self.file, self.owner, self.name, self.body = key, file, owner, name, body
        self.type = owner.split("-for-")[-1] if owner else None


def impl_name(words):
    """An `impl` as the keys of allowances name it: `impl-Type`, or `impl-Trait-for-Type`."""
    rest = re.sub(r"^(unsafe )?impl\s*(<(?:[^<>]|<(?:[^<>]|<[^<>]*>)*>)*>)?", "", words).split(" where ")[0]
    return "-for-".join((re.findall(r"\w+", re.sub(r"<.*?>+", "", part)) or ["?"])[-1] for part in rest.split(" for "))


def functions(src):
    found = []

    def walk(text, path, file, owner):
        for header, body in blocks(text):
            words = normal(re.sub(r"#!?\[(?:[^\[\]]|\[[^\]]*\])*\]", " ", header))
            if body is None:
                continue
            mod = re.match(r"(?:pub(?:\([a-z]+\))? )?mod (\w+)", words)
            fn = re.search(r"\bfn (\w+)", words)
            trait = re.match(r"(?:pub(?:\([a-z]+\))? )?(?:unsafe )?trait (\w+)", words)
            if mod:
                walk(body, path + [mod[1]], file, owner)
            elif re.match(r"(unsafe )?impl\b", words):
                walk(body, path, file, impl_name(words))
            elif trait:
                walk(body, path, file, trait[1])
            elif fn:
                key = "::".join(path + ([f"impl-{owner}"] if owner else []) + [fn[1]])
                found.append(Function(key, file, owner, fn[1], body))
            elif re.match(r"(macro_rules!|extern)", words):
                walk(body, path, file, owner)

    for at, _, names in os.walk(src):
        for name in sorted(names):
            if name.endswith((".rt", ".rs")):
                rel = os.path.relpath(os.path.join(at, name), src)
                path = rel[:-3].split(os.sep)
                with open(os.path.join(at, name)) as f:
                    walk(stripped(f.read()), [] if path == ["lib"] else path, rel, None)
    return found


def graph(found, src):
    """Each function's callees, and the rows of the table that it calls itself."""
    by_name = collections.defaultdict(list)
    for f in found:
        by_name[f.name].append(f)
    words = {}
    for file in {f.file for f in found}:
        with open(os.path.join(src, file)) as f:
            words[file] = set(re.findall(r"\w+", stripped(f.read())))
    callees, rows = {}, {}
    for f in found:
        calls, direct = set(), set()
        for m in re.finditer(r"((?:\w+::)*)(\.?)\b(\w+)\s*(?:::<[^()]*>)?\(", f.body):
            path, dot, name = m[1].split("::")[:-1], m[2], m[3]
            system = f.file.startswith((os.path.join("os", "macos"), os.path.join("os", "linux"), "sys"))
            if path and path[-1] in ("macos", "linux", "sys", "raw", "intrinsics") and not system:
                direct.add(name)
                continue
            if system and (path[-1:] == ["raw"] or f.name == name):
                direct.add(name)
                continue
            for g in by_name.get(name, ()):
                if dot:
                    fits = g.type is not None and (g.file == f.file or g.type in words[f.file] or len(g.type) == 1)
                elif path and path[-1][:1].isupper():
                    fits = g.type == (f.type if path[-1] == "Self" else path[-1])
                else:
                    fits = g.type is None
                if fits:
                    calls.add(g.key)
        callees.setdefault(f.key, set()).update(calls)
        rows.setdefault(f.key, set()).update(direct)
    return callees, rows


def reached(key, callees, rows):
    """The rows that are called from this function, or from one that it reaches."""
    seen, todo, found = {key}, [key], set()
    while todo:
        at = todo.pop()
        found |= rows.get(at, set())
        for to in callees.get(at, ()):
            if to not in seen:
                seen.add(to)
                todo.append(to)
    return found


def kind_of(name):
    if name == "close":
        return "drop"
    if name in ("read", "readv", "write", "writev", "lseek", "fstat", "sendto", "sendmsg", "recvfrom", "recvmsg"):
        return "dispatch"
    return "other"


def paths_of(src, allowed):
    """For each entry: the calls that have a path from it in the source in `src`."""
    found = functions(src)
    callees, rows = graph(found, src)
    there = {}
    for entry in allowed:
        keys = [k for k in callees if k == entry or k.startswith(entry + "::")]
        there[entry] = set().union(*(reached(k, callees, rows) for k in keys)) if keys else set()
    return there


def images(names):
    return {m for n in names for m in RENAMED.get(n, [n])}


def main():
    library = os.path.join(HERE, "../../library")
    linux = allowances(os.path.join(library, "std/specs/Allows.antt"))
    mac = allowances(os.path.join(library, "std/macos/specs/Allows.antt"))
    with tempfile.TemporaryDirectory() as laid:
        lay_std.lay(laid, library)
        mac_paths = paths_of(os.path.join(laid, "std/src"), mac)
    linux_paths = paths_of(os.path.join(library, "std/src"), linux)
    listed = {}
    with open(os.path.join(HERE, "std_allows.txt")) as f:
        for line in f:
            if line.strip() and not line.startswith("#"):
                entry, name, kind, *reason = line.rstrip().split(maxsplit=3)
                listed[entry, name] = [kind, reason[0] if reason else "", False]
    wrong, seen, inherited, more, unsearched = [], 0, 0, 0, []
    write = "--write" in sys.argv
    for entry, names in sorted(mac.items()):
        of_linux = linux.get(entry, set())
        # What Linux's allows there and the search finds no path for either: the search's own limit, or upstream's.
        unfound = images(of_linux - linux_paths.get(entry, set()))
        for name in sorted(names):
            new = name not in images(of_linux)
            more += new
            if name in mac_paths[entry]:
                seen += 1
            elif not new and name in unfound:
                inherited += 1
                unsearched.append((entry, name, kind_of(name)))
                line = listed.get((entry, name))
                if line and line[0] == kind_of(name):
                    line[2] = True
                elif not write:
                    wrong.append(f"not listed as {kind_of(name)}: {entry} {name}")
            elif listed.get((entry, name), [""])[0] == "hand":
                listed[entry, name][2] = True
            else:
                wrong.append(f"no path in the source: {entry} is allowed {name}" + (" (not in Linux's)" if new else ""))
    if write:
        with open(os.path.join(HERE, "std_allows.txt")) as f:
            kept = [line for line in f.read().splitlines() if line.startswith("#") or line.split()[2:3] == ["hand"]]
        with open(os.path.join(HERE, "std_allows.txt"), "w") as f:
            f.write("".join(line + "\n" for line in kept + [" ".join(it) for it in unsearched]))
    else:
        wrong += [f"listed, but no longer so: {e} {n}" for (e, n), line in listed.items() if not line[2]]
    for line in wrong:
        print(line)
    print(f"{sum(len(n) for n in mac.values())} allowed names: {seen} with a path on the Mac, {inherited} with none as "
          f"Linux's has none, {sum(line[0] == 'hand' for line in listed.values())} read by hand, {len(wrong)} wrong; {more} stand for no call that Linux's allows")
    sys.exit(1 if wrong else 0)


if __name__ == "__main__":
    main()
