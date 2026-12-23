#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Where every word of a finished program comes from.

    program.py [--c OBJECT]... [--assume-stubs] [--compiler RATTLE] [--tree RATTLE] PROGRAM...

PROGRAM is Mach-O for arm64, an executable or an object. The exit code is 0 only when each word of its code is one of these:

- data that is read to its end: a recipe (recipe.py) or the runtime's `sigaction`; the padding after a function; or a distance that
  the proved encoder keeps among its words. Each distance has to lead to an instruction of its own function or to a symbol.
- C's: a function of an OBJECT given with --c, with the same words there but for what the linker fills in
- from a proved source, listed in SOURCES. Each is a theorem that says which words an encoder writes, and `decode` gives a
  meaning to all of them. A source counts only while the tree has the theorem.
- with --assume-stubs, one of a linker's stubs that jumps through __got. That is an assumption, and it is printed as one, with
  the linker whose it is. `rattle link --executable` writes such stubs too, and no theorem is about those either.

Everything else is listed by function and form, and the exit code is 1. So a new form can't slip in, and neither can code
from another encoder.

The words can't show which encoder wrote one that two of them write. --compiler looks at the compiler that built the program: it
prints its hash and what its build recorded, and fails if that compiler has ANOTHER_ENCODER among its symbols."""
import collections, hashlib, os, re, subprocess, sys
sys.dont_write_bytecode = True
here = os.path.dirname(os.path.realpath(__file__)); sys.path.insert(0, here)
import a64, covers, places, recipe, words

BACKEND = "compiler/backend"

# What it is, whose functions it speaks of, which words it gives, and the file and the names of what is proved there.
SOURCES = [
    ("the proved encoder", ("generated", "thunk", "adapter"), covers.given, [
        (f"{BACKEND}/arm64/theory/lemmas/Follows.antt", "arm64_follows"),
        (f"{BACKEND}/arm64/over/{BACKEND}/x86/assembler/specs/Encoding.antt", "words_of")]),
]
ANOTHER_ENCODER = "arm64_encode"  # the crate in arm64/encode, which no theorem is about
IGNORE_ACTION = [1] + [0] * 7  # `struct sigaction` with SIG_IGN, as `ignore_action` in runtime/src/lib.rt writes it


def proved(tree):
    """The sources whose theorems are in the tree."""
    found = []
    for source in SOURCES:
        missing = [f"{name} in {path}" for path, name in source[3]
                   if not os.path.exists(f"{tree}/{path}") or not re.search(rf"\b{name}\b", open(f"{tree}/{path}").read())]
        if missing: print(f"{source[0]} doesn't count: the tree lacks {', '.join(missing)}")
        else: found.append(source)
    return found


def c_functions(path):
    """The functions of a C object by name: their words, and how the linker fills those in."""
    filled, found = places.filled(path), collections.defaultdict(list)
    for name, start, own, _ in words.functions(path):
        found[name].append([(w, filled.get(start + 4 * i)) for i, w in enumerate(own)])
    return found


def as_filled(w, it):
    """Is this the object's word, but for the field that the linker fills in?"""
    was, kind = it
    if kind is None: return w == was
    stays = places.STAYS.get(kind)
    if stays is None: return False
    # What is in reach needs no entry in __got or load of an address, so the linker makes that load an ADD.
    return not (w ^ was) & stays or kind in (6, 9) and w & 0xFFC003FF == 0x91000000 | was & 0x3FF


def is_c(own, those):
    """The same function, but for what the linker filled in, and for what fills up after it."""
    for it in those:
        n = min(len(own), len(it))
        if n and all(map(as_filled, own, it)) and not any(w for w in own[n:] if w != 0xD503201F) and not any(w for w, _ in it[n:]): return True
    return False


def stub(own, at, sections):
    """ADRP X16, LDR X16 and BR X16 through an entry of __got?"""
    a, b, c = own
    page = (a >> 29 & 3 | (a >> 5 & 0x7FFFF) << 2) << 12
    if a & 0x9F00001F != 0x90000010 or b & 0xFFC003FF != 0xF9400210 or c != 0xD61F0200: return False
    if page >> 32: page -= 1 << 33
    entry = (at & ~0xFFF) + page + (b >> 10 & 0xFFF) * 8
    return any(s[0] in (b"__got", b"__la_symbol_ptr") and s[1] <= entry < s[1] + s[2] for s in sections)


class Survey:
    """How many words each source has, and what has none."""

    def __init__(self, path, sources, of_c, assume_stubs=False):
        self.count, self.rest, self.why = collections.Counter(), collections.defaultdict(list), collections.Counter()
        self.place, self.sources = places.Places(path), sources
        all_ = list(words.functions(path))
        self.tables = {start for _, start, _, kind in all_ if kind == "table"}
        self.code = {start for _, start, _, kind in all_ if kind != "table"}
        for name, start, own, kind in all_:
            if name in of_c and is_c(own, of_c[name]): self.count["C's"] += len(own)
            elif kind == "table": self.table(name, start, own)
            else: self.function(name, start, own)
        for name, (own, start) in words.other_code(path).items():
            for i in range(0, len(own), 3):
                if assume_stubs and len(own[i:i + 3]) == 3 and stub(own[i:i + 3], start + 4 * i, self.place.sections): self.count[f"ASSUMED, not proved: stubs that {self.place.linker()} wrote"] += 3
                else: self.rest[f"{self.place.linker()}'s {name}"] += [(name, start + 4 * i + 4 * k, w) for k, w in enumerate(own[i:i + 3])]

    def fail(self, whose, name, start, own, why):
        self.why[f"{name[-70:]} at {start:#x}: {why}"] += 1
        self.rest[whose] += [(name, start + 4 * i, w) for i, w in enumerate(own)]

    def table(self, name, start, own):
        if list(own) == IGNORE_ACTION and name == "_ignore_action": self.count["data: a sigaction"] += len(own); return
        def lead(byte, value):
            if not value and start + byte not in self.place.at: return "none"
            to = self.place.lead(start + byte, value, 64, start + byte)
            return None if isinstance(to, str) or to in self.place.names else f"it leads to {to:#x}, where nothing starts"
        wrong = recipe.read(own, lead)
        if wrong: self.fail("a table that is no recipe,", name, start, own, wrong)
        else: self.count["data: recipes, read to their end"] += len(own)

    def distance(self, own, start, i, apart):
        """What is wrong with the distance at word i."""
        to = self.place.lead(start + 4 * i, own[i], 32, start + 4 * i + 4)
        if isinstance(to, str): return None  # a symbol that isn't in this object
        jumps = own[i - 1] in (0xD61F0200, 0xD61F0220)  # not only an address
        if start <= to < start + 4 * len(own): return None if to % 4 == 0 and (to - start) // 4 not in apart else "it leads into data"
        if to in (self.code if jumps else self.place.names): return None
        return f"it leads to {to:#x}, where no {'function' if jumps else 'symbol'} starts"

    def function(self, name, start, own):
        end = len(own)
        while end and own[end - 1] == 0: end -= 1
        if end < len(own) and not (end and words.ends(own[end - 1])): end += 1
        self.count["data: padding"] += len(own) - end
        whose = words.origin(name)
        apart = words.distances(own) if whose != "runtime" else ()
        for i, w in enumerate(own[:end]):
            if i in apart:
                wrong = self.distance(own, start, i, apart)
                if wrong: self.fail("a distance that leads nowhere in", name, start + 4 * i, [w], wrong)
                else: self.count["data: distances"] += 1
                continue
            source = next((s[0] for s in self.sources if whose in s[1] and s[2](w) and (covers.meaning(w) or covers.stops(w))), None)
            if source: self.count[source] += 1
            else: self.rest[whose].append((name, start + 4 * i, w))

    def left(self): return sum(map(len, self.rest.values()))

    def show(self, path):
        print(f"{path}: {sum(self.count.values()) + self.left():,} words")
        for what, n in sorted(self.count.items(), key=lambda it: -it[1]):
            if n: print(f"  {n:>10,}  {what}")
        for whose, them in self.rest.items():
            forms = collections.defaultdict(list)
            for name, at, w in them: d = a64.decode(w); forms[d[0] if d else "unknown"].append((name, at, w))
            print(f"  {len(them):>10,}  FROM NO PROVED SOURCE: {whose} code, {len({n for n, *_ in them})} functions, {len(forms)} forms")
            for form, those in sorted(forms.items(), key=lambda it: -len(it[1]))[:12]:
                name, at, w = those[0]; print(f"{'':14}{len(those):>7,}  {form:34} {w:08x} at {at:#x} in {name[-70:]}")
            if len(forms) > 12: print(f"{'':14}and {len(forms) - 12} more forms")
        for why in list(self.why)[:20]: print(f"  {why}")


def compiler(path, tree):
    """What shows which encoder a compiler has: its hash, what its build recorded, and the crates among its symbols."""
    digest = hashlib.sha256(open(path, "rb").read()).hexdigest(); print(f"built by {path}\n  sha256 {digest}")
    said = subprocess.run([path, "--version"], capture_output=True, text=True)
    print("  it says " + said.stdout.strip() if not said.returncode and said.stdout and "usage:" not in said.stdout else "  it can't say what it was built from: it has no --version")
    good, beside = True, os.path.dirname(os.path.abspath(path))
    listed = re.search(rf"^(\w+)  {re.escape(os.path.basename(path))}$", open(f"{beside}/SHA256SUMS").read(), re.M) if os.path.exists(f"{beside}/SHA256SUMS") else None
    if listed and listed[1] == digest and os.path.exists(f"{beside}/BUILDINFO"):
        info = dict(line.split(" ", 1) for line in open(f"{beside}/BUILDINFO").read().splitlines() if " " in line)
        print(f"  BUILDINFO beside it, for this hash: commit {info.get('commit')}, proved_generator_and_encoder {info.get('proved_generator_and_encoder')}")
        if info.get("proved_generator_and_encoder") != "1": print("  so it WASN'T BUILT with the proved encoder"); good = False
        for part in (f"{BACKEND}/arm64/over/{BACKEND}/x86/assembler/src", f"{BACKEND}/arm64/over/{BACKEND}/x86/assembler/specs/Encoding.antt"):
            at = [subprocess.run(["git", "-C", tree, "rev-parse", f"{c}:./{part}"], capture_output=True, text=True).stdout.strip() for c in (info.get("commit"), "HEAD")]
            print(f"  {part}: git {at[0][:12] or 'unknown'} there, {'the same here' if at[0] == at[1] else at[1][:12] + ' HERE, so not the same'}")
    else: print("  NO RECORD of its build for this hash"); good = False
    names = subprocess.run(["nm", path], capture_output=True, text=True).stdout
    crates = collections.Counter(re.findall(r" (?:_*)([a-z]\w*)::", names))
    print(f"  symbols: {crates['assembler']} of the crate assembler, {crates[ANOTHER_ENCODER]} of {ANOTHER_ENCODER}, which is the unproved one")
    if not crates["assembler"] or crates[ANOTHER_ENCODER]: print("  so ANOTHER ENCODER may have written the program"); good = False
    return good


def main():
    args, of_c, paths, tree, by, ld = sys.argv[1:], collections.defaultdict(list), [], os.path.normpath(here + "/../../.."), None, False
    while args:
        a = args.pop(0)
        if a == "--c":
            for name, those in c_functions(args.pop(0)).items(): of_c[name] += those
        elif a == "--tree": tree = args.pop(0)
        elif a == "--compiler": by = args.pop(0)
        elif a == "--assume-stubs": ld = True
        elif a.startswith("-"): sys.exit(f"no option {a}\n{__doc__}")
        else: paths.append(a)
    if not paths: sys.exit(__doc__)
    good, sources = True, proved(tree)
    if by: good = compiler(by, tree)
    else: print("which encoder wrote these words isn't shown: give --compiler")
    for path in paths:
        it = Survey(path, sources, of_c, ld); it.show(path); good &= not it.left() and bool(it.count)
    print("every word has a source" if good else "NOT every word has a proved source")
    sys.exit(not good)


if __name__ == "__main__": main()
