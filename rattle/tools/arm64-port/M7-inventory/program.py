#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Where every word of a finished program comes from.

    program.py [--c OBJECT]... [--tree RATTLE] PROGRAM...

PROGRAM is Mach-O for arm64, an executable or an object. The exit code is 0 only when each word of its code is one of these:

- data: a table of jumps, the padding after a function, or a distance that the proved encoder keeps among its words
- C's: in a function that an OBJECT given with --c defines
- from a proved source, listed in SOURCES. Each is a theorem that says which words an encoder writes, and `decode` gives a
  meaning to all of them. A source counts only while the tree has the theorem.

Everything else is listed by function and form, and the exit code is 1. So a new form can't slip in, and neither can code
from another encoder. One thing it can't see: an unproved encoder that wrote a word that the proved one writes too. Which
encoder a build used is for the build to say."""
import collections, os, re, sys
sys.dont_write_bytecode = True
here = os.path.dirname(os.path.realpath(__file__)); sys.path.insert(0, here)
import a64, covers, words

BACKEND = "compiler/backend"

# What it is, whose functions it speaks of, which words it gives, and the file and the names of what is proved there.
SOURCES = [
    ("the proved encoder", ("generated", "thunk", "adapter"), covers.given, [
        (f"{BACKEND}/arm64/theory/lemmas/Follows.antt", "arm64_follows"),
        (f"{BACKEND}/arm64/over/{BACKEND}/x86/assembler/specs/Encoding.antt", "words_of")]),
]


def proved(tree):
    """The sources whose theorems are in the tree."""
    found = []
    for source in SOURCES:
        missing = [f"{name} in {path}" for path, name in source[3]
                   if not os.path.exists(f"{tree}/{path}") or not re.search(rf"\b{name}\b", open(f"{tree}/{path}").read())]
        if missing: print(f"{source[0]} doesn't count: the tree lacks {', '.join(missing)}")
        else: found.append(source)
    return found


def names_in(path):
    return {name for name, *_ in words.functions(path)} - {"unnamed"}


def survey(path, sources, of_c):
    """How many words each source has, and what has none."""
    count, rest = collections.Counter(), collections.defaultdict(list)
    for name, start, own, kind in words.functions(path):
        if name in of_c: count["C's"] += len(own); continue
        if kind == "table": count["data: tables"] += len(own); continue
        end = len(own)
        while end and own[end - 1] == 0: end -= 1
        if end < len(own) and not (end and words.ends(own[end - 1])): end += 1
        count["data: padding"] += len(own) - end
        whose = words.origin(name)
        apart = words.distances(own) if whose != "runtime" else ()
        for i, w in enumerate(own[:end]):
            if i in apart: count["data: distances"] += 1; continue
            source = next((s[0] for s in sources if whose in s[1] and s[2](w) and (covers.meaning(w) or covers.stops(w))), None)
            if source: count[source] += 1
            else: rest[whose].append((name, start + 4 * i, w))
    for name, (own, start) in words.other_code(path).items():  # as the linker's stubs
        rest[f"the linker's {name}"] = [(name, start + 4 * i, w) for i, w in enumerate(own)]
    return count, rest


def main():
    args, of_c, paths, tree = sys.argv[1:], set(), [], os.path.normpath(here + "/../../..")
    while args:
        a = args.pop(0)
        if a == "--c": of_c |= names_in(args.pop(0))
        elif a == "--tree": tree = args.pop(0)
        else: paths.append(a)
    if not paths: sys.exit(__doc__)
    sources, bad = proved(tree), False
    for path in paths:
        count, rest = survey(path, sources, of_c)
        left = sum(map(len, rest.values()))
        print(f"{path}: {sum(count.values()) + left:,} words")
        for what, n in sorted(count.items(), key=lambda it: -it[1]):
            if n: print(f"  {n:>10,}  {what}")
        for whose, them in rest.items():
            forms = collections.defaultdict(list)
            for name, at, w in them: d = a64.decode(w); forms[d[0] if d else "unknown"].append((name, at, w))
            print(f"  {len(them):>10,}  FROM NO PROVED SOURCE: {whose} code, {len({n for n, *_ in them})} functions, {len(forms)} forms")
            for form, those in sorted(forms.items(), key=lambda it: -len(it[1]))[:12]:
                name, at, w = those[0]; print(f"{'':14}{len(those):>7,}  {form:34} {w:08x} at {at:#x} in {name[-70:]}")
            if len(forms) > 12: print(f"{'':14}and {len(forms) - 12} more forms")
        bad |= left > 0 or not sum(count.values())
    sys.exit(bad)


if __name__ == "__main__": main()
