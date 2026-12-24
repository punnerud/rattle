#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Where every word of a finished program comes from.

    program.py [--words] [--c OBJECT]... [--compiler RATTLE] [--tree RATTLE] PROGRAM...

PROGRAM is Mach-O for arm64, an executable or an object. The exit code is 0 only when each word of its code is one of these:

- data that is read to its end: a recipe (recipe.py) or the runtime's `sigaction`; the padding after a function; or a distance that
  an encoder keeps among its words. Each distance has to lead to an instruction of its own function or to a symbol.
- C's or Rust's: a function of an OBJECT given with --c (for a library, each of its members), with the same
  words there but for what the linker fills in. An object that `rattle link` made has our code, so it mustn't be given here
- from a proved source, listed in SOURCES. Each is a theorem that says which words an encoder writes, and `decode` gives a
  meaning to all of them. A source counts only while the tree has the theorem.
- the load of a pointer to a C function (POINTER), which `adapters` puts between fixed words of generated code
- the start code of a file by `macho_image`, word for word as the theorems about it say

With --words it only asks what M7.1 is about: that every word has a proved decoding and a writer with a name. A linker's stub
through __got passes then, by the theorems STUB about its three words. Where it leads is linking, which is M7.5, so the
check without --words refuses every stub. `rattle link --executable` writes stubs too, and no theorem is about it.

Everything else is listed by function and form, and the exit code is 1. So a new form can't slip in, and neither can code
from another encoder. A file without symbols doesn't say whose its code is, so that code has no writer.

The words can't show which encoder wrote one that two of them write. --compiler looks at the compiler that built the program: it
prints its hash and what its build recorded, and fails if that compiler has ANOTHER_ENCODER among its symbols."""
import collections, hashlib, os, re, subprocess, sys
sys.dont_write_bytecode = True
here = os.path.dirname(os.path.realpath(__file__)); sys.path.insert(0, here)
import a64, covers, places, recipe, words

BACKEND, TREE = "compiler/backend", os.path.normpath(here + "/../../..")

# What it is, whose functions it speaks of, which words it gives, and the file and the names of what is proved there.
SOURCES = [
    ("the proved encoder", ("generated", "thunk", "adapter", "runtime"), covers.given, [
        (f"{BACKEND}/arm64/theory/lemmas/Follows.antt", "arm64_follows"),
        (f"{BACKEND}/arm64/over/{BACKEND}/x86/assembler/specs/Encoding.antt", "words_of")]),
    ("the proved encoder, for the tables' routines", ("routine",), covers.given, [
        (f"{BACKEND}/arm64/theory/lemmas/Follows.antt", "arm64_follows"),
        (f"{BACKEND}/abi/tables/src/routine.rt", "DefinesRuntime"), (f"{BACKEND}/abi/tables/src/line.rt", "AreListed")]),
    ("runtime/words, for the runtime and the adapters", ("runtime", "adapter"), covers.runtime, [
        (f"{BACKEND}/runtime/words/src/others.rt", "ldr_sum"),
        *((f"{BACKEND}/arm64/runtime_words/lemmas/{name}", what) for name, what in (("Others.antt", "is_load_sum"), ("Pairs.antt", "instruction")))]),
]
# A pointer to a C function, in generated code: `adapters` makes the encoder's `add` a load, and says that what it puts there is a Word.
POINTER = ("adapters, for a pointer to a C function", (), None, [
    (f"{BACKEND}/abi/ffi/adapters/src/pushed.rt", "ensures writes { result ≡ true → PutsWord (distance - 8) bytes.old bytes.new }"), *SOURCES[2][3]])
# What `tables` writes, by the contracts named above: the interpreter of recipes, and the routines on memory.
ROUTINE = re.compile(r"_?(table_(\d+|read_variant|write_tag)|rattle_(copy|fill|compare|remainder))")
DARWIN = f"{BACKEND}/arm64/darwin/lemmas"
START = ("the start code, as its theorems have it", (), None, [
    (f"{DARWIN}/Words.antt", "fill_words"), (f"{DARWIN}/Start.antt", "start_runs"), (f"{DARWIN}/Starts.antt", "begins"), (f"{DARWIN}/Entering.antt", "enters")])
STUB = ("the words of stubs", (), None, [(f"{BACKEND}/arm64/runtime_words/lemmas/Others.antt", name) for name in ("is_page", "is_load_ahead", "is_jump_to")])
FILLER = 0xCCCCCCCC  # `link` puts these between functions. `is_filler` says that the processor has no step there.
ANOTHER_ENCODER = "arm64_encode"  # the crate in arm64/encode, which no theorem is about
IGNORE_ACTION = [1] + [0] * 7  # `struct sigaction` with SIG_IGN, as `ignore_action` in runtime/src/lib.rt writes it


def proved(tree):
    """The sources whose theorems are in the tree."""
    found = []
    for source in SOURCES + [START, STUB, POINTER]:
        missing = [f"{name} in {path}" for path, name in source[3]
                   if not os.path.exists(f"{tree}/{path}") or not re.search(rf"(?<!\w){re.escape(name)}(?!\w)", open(f"{tree}/{path}").read())]
        if missing: print(f"{source[0]} doesn't count: the tree lacks {', '.join(missing)}")
        else: found.append(source)
    return found


def c_functions(path):
    """The functions of a C object by name: their words, and how the linker fills those in."""
    filled, found = places.filled(path), collections.defaultdict(list)
    for name, start, own, _ in words.functions(path):
        name = re.sub(r"\.llvm\.\d+$", "", name)  # LLVM adds it to a local name that it shares between objects, and ld takes it off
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


def is_stub(own):
    """ADRP X16, LDR X16, [X16, #n] and BR X16: the words that the theorems in STUB are about."""
    return len(own) == 3 and own[0] & 0x9F00001F == 0x90000010 and own[1] & 0xFFC003FF == 0xF9400210 and own[2] == 0xD61F0200


def is_pointer(own, i, apart):
    """LDR Xn, [X16, X17] where `load_from_there` puts it: after ADR X16 and LDRSW X17 of the distance, and before a B over it."""
    return i >= 2 and i + 2 in apart and own[i] & ~31 == 0xF8716A00 and list(own[i - 2:i]) == [0x100000B0, 0x98000071] and own[i + 1] == 0x14000002


def start_code(tree):
    """The words of the start code, read from the lists that the theorems are about, with None for each distance."""
    lists = {}
    for name, body in re.findall(r"^(\w+_words)\b[^:\n]*=(.*?)(?=^\S|\Z)", open(f"{tree}/{DARWIN}/Words.antt").read(), re.M | re.S):
        lists[name] = re.findall(r"\b0x[0-9A-F]{8}\b|\bgap\b|\b\w+_words\b", re.sub(r"--.*", "", body))
    def spell(name):
        for it in lists[name]:
            if it == "gap": yield None
            elif it in lists: yield from spell(it)
            else: yield int(it, 16)
    return [w for name in ("fill_words", "start_words", "enter_words") for w in spell(name)]


class Survey:
    """How many words each source has, and what has none."""

    def __init__(self, path, sources, of_c, only_words=False, tree=TREE):
        self.count, self.rest, self.why = collections.Counter(), collections.defaultdict(list), collections.Counter()
        self.place, self.sources = places.Places(path), [s for s in sources if s[2]]
        self.has = has = {s[0] for s in sources}
        all_ = list(words.functions(path))
        self.tables = {start for _, start, _, kind in all_ if kind == "table"}
        self.code = {start for _, start, _, kind in all_ if kind != "table"}
        for name, start, own, kind in all_:
            if not self.place.names: self.unnamed(start, own, start_code(tree) if START[0] in has else [])
            elif name in of_c and is_c(own, of_c[name]): self.count["C's"] += len(own)
            elif kind == "table": self.table(name, start, own)
            else: self.function(name, start, own)
        for name, (own, start) in words.other_code(path).items():
            linker = self.place.linker()
            for i in range(0, len(own), 3):
                if only_words and STUB[0] in has and is_stub(own[i:i + 3]): self.count[f"linking, M7.5: stubs of {linker}. Each word has its decoding theorem"] += 3
                else: self.rest[f"{linker}'s {name}{', which is linking, M7.5:' if is_stub(own[i:i + 3]) else ''}"] += [(name, start + 4 * i + 4 * k, w) for k, w in enumerate(own[i:i + 3])]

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

    def unnamed(self, start, own, begins):
        """Code of a file without symbols: `macho_image`'s start code, then functions that nothing tells apart."""
        n, apart = len(begins), words.distances(own)
        if n and len(own) >= n and all(was is None and i in apart or w == was for i, (w, was) in enumerate(zip(own, begins))): self.count[START[0]] += n
        else: n = 0
        for i, w in enumerate(own):
            at = start + 4 * i
            if i in apart:
                to = self.place.lead(at, w, 32, at + 4)
                inside = start <= to < start + 4 * len(own)
                if inside and (to % 4 or (to - start) // 4 in apart or own[(to - start) // 4] == FILLER) or not inside and not self.place.section(to):
                    self.fail("a distance that leads nowhere in", "code without a name", at, [w], f"it leads to {to:#x}")
                elif i >= n: self.count["data: distances"] += 1
            elif i < n: continue
            elif w == FILLER and i and (own[i - 1] == FILLER or words.ends(own[i - 1]) or i - 1 in apart or not own[i - 1]): self.count["data: padding"] += 1
            else:
                known = next((s[0] for s in self.sources if s[2](w) and (covers.meaning(w) or covers.stops(w))), None)
                self.rest[f"in a form of {known}, but the file doesn't say whose it is:" if known else "unnamed"].append(("code without a name", at, w))

    def function(self, name, start, own):
        end = len(own)
        while end and own[end - 1] == 0: end -= 1
        if end < len(own) and not (end and words.ends(own[end - 1])): end += 1
        self.count["data: padding"] += len(own) - end
        whose = "routine" if ROUTINE.fullmatch(name) else words.origin(name)
        apart = words.distances(own)
        for i, w in enumerate(own[:end]):
            if i in apart:
                wrong = self.distance(own, start, i, apart)
                if wrong: self.fail("a distance that leads nowhere in", name, start + 4 * i, [w], wrong)
                else: self.count["data: distances"] += 1
                continue
            source = next((s[0] for s in self.sources if whose in s[1] and s[2](w) and (covers.meaning(w) or covers.stops(w))), None)
            if not source and whose == "generated" and POINTER[0] in self.has and is_pointer(own, i, apart): source = POINTER[0]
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
    args, of_c, paths, tree, by, only_words = sys.argv[1:], collections.defaultdict(list), [], TREE, None, False
    while args:
        a = args.pop(0)
        if a == "--c":
            for name, those in c_functions(args.pop(0)).items(): of_c[name] += those
        elif a == "--tree": tree = args.pop(0)
        elif a == "--compiler": by = args.pop(0)
        elif a == "--words": only_words = True
        elif a.startswith("-"): sys.exit(f"no option {a}\n{__doc__}")
        else: paths.append(a)
    if not paths: sys.exit(__doc__)
    good, sources = True, proved(tree)
    if by: good = compiler(by, tree)
    else: print("which encoder wrote these words isn't shown: give --compiler")
    for path in paths:
        it = Survey(path, sources, of_c, only_words, tree); it.show(path); good &= not it.left() and bool(it.count)
    what = "a proved decoding and a writer with a name" if only_words else "a proved source"
    print(f"every word has {what}" if good else f"NOT every word has {what}")
    sys.exit(not good)


if __name__ == "__main__": main()
