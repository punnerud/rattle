#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""test_program.py PROGRAM C-OBJECT...: that program.py finds a wrong word wherever it is put.

PROGRAM is linked, by the opt-in compiler, with these C objects. Each case changes one word of a copy, and one more has to have
no source than before. Only the runtime's own words may have none before that."""
import collections, os, random, struct, sys, tempfile
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import places, program, recipe, words

path, *objects = sys.argv[1:] or sys.exit(__doc__)
random.seed(1)
sources, of_c = program.proved(os.path.dirname(os.path.realpath(__file__)) + "/../../.."), collections.defaultdict(list)
for o in objects:
    for name, those in program.c_functions(o).items(): of_c[name] += those
whole = open(path, "rb").read()
_, sections, _ = words.load(path)
survey = lambda p, only_words=True: program.Survey(p, sources, of_c, only_words)
base = survey(path)
if set(base.rest) - {"runtime"}: sys.exit(f"already without a source: {', '.join(set(base.rest) - {'runtime'})}")
everything = list(words.functions(path))
generated = [f for f in everything if words.origin(f[0]) != "runtime"]
tables = [f for f in generated if f[3] == "table"]
code = [f for f in generated if f[3] != "table"]
routines = [f for f in everything if words.origin(f[0]) == "runtime" and f[3] != "table" and words.distances(f[2])]
large = [f for f in tables if len(f[2]) > 8]


def left(address, word):
    s = next(s for s in sections if s[1] <= address < s[1] + s[2]); at = s[3] + address - s[1]
    with tempfile.NamedTemporaryFile(dir=os.environ.get("TMPDIR")) as t:
        t.write(whole[:at] + struct.pack("<I", word) + whole[at + 4:]); t.flush()
        return survey(t.name).left() - base.left()


def distance(those=code):
    """A word of a function that is a distance, and its address."""
    while True:
        name, start, own, _ = random.choice(those); apart = sorted(words.distances(own))
        if apart: i = random.choice(apart); return start + 4 * i, own[i]


def middle():
    name, start, own, _ = random.choice(large); i = random.randrange(1, len(own) - 1); return start + 4 * i, own[i]


of_shim = [f for f in everything if f[0] in of_c and program.is_c(f[2], of_c[f[0]]) and len(f[2]) > 8]
stubs = words.other_code(path).get("__stubs")
SVC, SMADDL, LDR, POINTER = 0xD4000001, 0x9B207C00, 0xF9400001, 0xF8716A00
pointers = [(start + 4 * i, own) for _, start, own, _ in code for i in range(len(own)) if program.is_pointer(own, i, words.distances(own))]
given = next(w for *_, own, _ in code for w in own if program.covers.given(w))
cases = [("a system call in the middle of a recipe", lambda: (middle()[0], SVC)), ("a load in the middle of a recipe", lambda: (middle()[0], LDR)),
         ("a recipe's first word", lambda: (random.choice(large)[1], 5)),
         ("a distance in code, 256 MiB further", lambda: (lambda a, w: (a, w + (1 << 28) & 0xFFFFFFFF))(*distance())),
         ("a distance in code to half an instruction", lambda: (lambda a, w: (a, w + 2 & 0xFFFFFFFF))(*distance())),
         ("a distance in the runtime, 256 MiB further", lambda: (lambda a, w: (a, w + (1 << 28) & 0xFFFFFFFF))(*distance(routines))),
         ("a distance in the runtime to half an instruction", lambda: (lambda a, w: (a, w + 2 & 0xFFFFFFFF))(*distance(routines))),
         ("SMADDL in a function", lambda: (random.choice([f for f in code if len(f[2]) > 4])[1] + 4, SMADDL))]
cases.append(("a load of a C function's pointer at the start of a function", lambda: (random.choice([f for f in code if len(f[2]) > 4])[1] + 4, POINTER)))
for apart in (-2, -1, 1) if pointers else ():
    cases.append((f"a load of a C function's pointer with another word at {apart}", lambda apart=apart: (random.choice(pointers)[0] + 4 * apart, given)))
if of_shim: cases.append(("a system call in a C function", lambda: (lambda f: (f[1] + 4 * random.randrange(4), SVC))(random.choice(of_shim))))
if stubs: cases.append(("a load in a stub", lambda: (stubs[1] + 4 * random.randrange(len(stubs[0])), LDR)))
bad = 0
if stubs:
    refused = survey(path, False).left() - base.left(); bad += refused != len(stubs[0])
    print(f"{'found' if refused == len(stubs[0]) else 'NOT FOUND'}: {refused} of the {len(stubs[0])} words of stubs, without --words")
for what, make in cases:
    found = sum(left(*make()) > 0 for _ in range(12))
    # Some units of a recipe are numbers that may have any value.
    enough = found == 12 or "recipe" in what and "first" not in what and found
    print(f"{'found' if enough else 'NOT FOUND'} in {found} of 12: {what}"); bad += not enough

# How much of all recipes is held by its form: each word in turn becomes an instruction.
held = every = 0; loose = collections.Counter(); names = base.place.names
for name, start, own, _ in tables:
    def lead(byte, value):
        if not value: return "none"
        return None if start + byte + (value - 2 ** 64 if value >> 63 else value) in names else "nothing there"
    for i in range(len(own)):
        copy = list(own); copy[i] = SVC; every += 1
        if recipe.read(copy, lead): held += 1
        else: loose[own[0] % 65536] += 1
print(f"a system call at each of the {every:,} words of recipes: {held:,} are refused, {every - held} pass as a number; by kind {dict(loose)}")
sys.exit(bad > 0)
