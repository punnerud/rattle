#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""What each generator writes, word by word, and what is proved about it.

    words.py [--json OUT] [--all] LABEL=FILE[,FILE...] ...     FILE is Mach-O for arm64: an object, or an executable
    words.py --model ANTT [N]                                  sees that covers.py answers as the model does, on N random words

For each label it decodes every word of __TEXT,__text (a64.py), sees that llvm-mc assembles the text of every distinct one
back to the word, and puts the words in forms. A symbol's bytes are data where they begin as a table does, and the words
of 0 at the end of a function are padding. For each form: words, functions that have it, whether the model gives it a
meaning, which decoding theorems say so, and an example. A form is split where a theorem covers only some of its words."""
import array, collections, json, os, random, re, struct, subprocess, sys, tempfile
sys.dont_write_bytecode = True
here = os.path.dirname(os.path.realpath(__file__)); sys.path.insert(0, here)
import a64, covers

ROUTINES = "_"  # the runtime's names begin so in our objects
WHOLE = b"__RATTLE_TEXT"  # the segment of all code in a file by `macho_image`, which has no symbols


def load(path):
    """The sections of a file with their addresses, sizes and places, and its symbols. A segment that isn't divided counts as a
    section, as in the files that `macho_image` writes."""
    b = open(path, "rb").read()
    assert b[:4] == b"\xcf\xfa\xed\xfe" and b[4:8] == b"\x0c\0\0\x01", f"{path} is no Mach-O file for arm64"
    at, sections, symbols = 32, [], []
    for _ in range(struct.unpack_from("<I", b, 16)[0]):
        kind, size = struct.unpack_from("<2I", b, at)
        if kind == 0x19:
            count, runs = struct.unpack_from("<I", b, at + 64)[0], b[at + 60] & 4
            for i in range(count):
                q = at + 72 + 80 * i
                sections.append((b[q:q + 16].rstrip(b"\0"), *struct.unpack_from("<2QI", b, q + 32), struct.unpack_from("<I", b, q + 64)[0]))
            if not count and b[at + 8:at + 24].rstrip(b"\0") not in (b"__PAGEZERO", b"__LINKEDIT"):
                start, room, offset, _ = struct.unpack_from("<4Q", b, at + 24)
                sections.append((b[at + 8:at + 24].rstrip(b"\0"), start, room, offset, 0x80000400 if runs and offset else 0))
        elif kind == 2:
            first, count, names, _ = struct.unpack_from("<4I", b, at + 8)
            for i in range(count):
                name, t, section, _, value = struct.unpack_from("<IBBHQ", b, first + 16 * i)
                if t & 0xEE == 0xE: symbols.append((section, value, b[names + name:b.index(b"\0", names + name)].decode(errors="replace")))
        at += size
    return b, sections, symbols


def other_code(path):
    """The words and the address of each section but __text that has instructions, by the flags that say so."""
    b, sections, _ = load(path)
    return {s[0].decode(): (array.array("I", b[s[3]:s[3] + s[2] // 4 * 4]), s[1]) for s in sections if s[4] & 0x80000400 and s[0] not in (b"__text", WHOLE)}


def macho(path):
    """The code of a file, where it is, and its symbols there. A name for the start of the whole file isn't one of them."""
    b, sections, symbols = load(path)
    k = next(i for i, s in enumerate(sections) if s[0] in (b"__text", WHOLE))
    _, address, size, offset, _ = sections[k]
    inside = {v: n for s, v, n in symbols if s == k + 1 and address <= v < address + size}
    return array.array("I", b[offset:offset + size // 4 * 4]), address, sorted(inside.items())


def functions(path):
    """(name, address, words, kind) for each symbol, where kind is code or table. What comes before a symbol is `unnamed`."""
    words, address, starts = macho(path)
    if not starts or starts[0][0] != address: starts.insert(0, (address, "unnamed"))
    for i, (start, name) in enumerate(starts):
        a = (start - address) // 4; z = (starts[i + 1][0] - address) // 4 if i + 1 < len(starts) else len(words)
        own = words[a:z]
        yield name, start, own, "table" if own and 0 < own[0] < 1 << 20 else "code"


def origin(name):
    if "::" not in name: return "runtime"
    if name.endswith("::adapter"): return "adapter"
    if ".thunk" in name: return "thunk"
    return "generated"


def survey(paths, only=None):
    forms, count, inside, known, tally = {}, collections.Counter(), collections.defaultdict(set), {}, collections.Counter()
    example, strange, i = {}, collections.Counter(), 0
    for path in paths:
        for name, start, own, kind in functions(path):
            if only and origin(name) != only: continue
            if kind == "table": tally["words in tables"] += len(own); continue
            end = len(own)
            while end and own[end - 1] == 0: end -= 1
            # Code doesn't run into what follows it, so a zero word after anything but a jump is UDF.
            if end < len(own) and not (end and ends(own[end - 1])): end += 1
            tally["words of padding"] += len(own) - end; tally["functions"] += 1; tally["words"] += end
            mean = proved = given = True
            data = distances(own)
            for at, w in enumerate(own[:end]):
                if at in data: tally["words of distances"] += 1; tally["words"] -= 1; continue
                it = known.get(w)
                if it is None:
                    d = a64.decode(w); t = covers.theorems(w)
                    it = known[w] = (d[0] if d else "unknown", covers.meaning(w) or ("no step" if covers.stops(w) else None), t[0] if t else None, covers.given(w))
                    if not d: strange[w] += 1
                key = it
                count[key] += 1; inside[key].add(i)
                if key not in example: example[key] = (f"{w:08x}", a64.decode(w)[1] if d_ok(w) else "?", f"{name}+{4 * at}")
                mean &= it[1] is not None; proved &= it[2] is not None; given &= it[3]
            tally["functions of given words"] += given; tally["functions with a meaning"] += mean; tally["functions under decoding theorems"] += proved
            i += 1
    tally["distinct words"] = len(known)
    return count, inside, example, tally, list(known), strange


def tried():
    """The forms that `arm64/prove.py` has this Mac run: those of the words that compare.py draws for the runs listed there."""
    tests = f"{here}/../../../compiler/backend/arm64/model/tests"; sys.path.insert(0, tests)
    source = open(f"{tests}/compare.py").read(); source = source[:source.index("with tempfile")]; found = collections.Counter()
    before = sys.argv, os.environ.get("SEED")
    prove = open(f"{tests}/../../prove.py").read(); runs = {}
    exec(prove[prove.index("RUNS_HERE = ["):prove.index("RICHER, RUNS =")], runs)
    for seed, more in runs["RUNS_HERE"]:
        os.environ["SEED"] = str(seed); sys.argv = ["compare.py", "-"]
        own = {"__file__": f"{tests}/compare.py", "__name__": "compare"}; exec(compile(source, "compare.py", "exec"), own); case = own["case"]
        if more: import richer; case = richer.cases(own["value"], own["usable"], own["float_bits"], more[1:])
        for _ in range(1500):
            it = a64.decode(int(case().split()[0], 16))
            if it: found[it[0]] += 1
    sys.argv = before[0]
    if before[1] is None: del os.environ["SEED"]
    return found


def ends(w): return w >> 26 == 5 or w & 0xFF9FFC1F == 0xD61F0000  # B, BR and RET


def distances(own):
    """Where the proved encoder keeps a distance among a function's words, which LDRSW X17 loads."""
    found = set()
    for i, w in enumerate(own):
        if w == 0x98000071 and i and own[i - 1] == 0x100000B0: found.add(i + 3)
        if w == 0x98000091 and i and own[i - 1] == 0x100000D0: found.add(i + 4)
    return found


def d_ok(w): return a64.decode(w) is not None


def show(label, count, inside, example, tally, every, ran):
    total, functions_ = tally["words"], tally["functions"]
    mean = sum(v for k, v in count.items() if k[1]); proved = sum(v for k, v in count.items() if k[2])
    print(f"## {label}\n\n{total} words in {functions_} functions, {tally['distinct words']} distinct; {tally['words in tables']} words in tables and "
          f"{tally['words of padding']} of padding are apart.\nThe model gives {100 * mean / total:.2f} % of the words a meaning, and "
          f"{100 * tally['functions with a meaning'] / functions_:.2f} % of the functions only have such words.\nA decoding theorem covers "
          f"{100 * proved / total:.2f} % of the words, and all words of {100 * tally['functions under decoding theorems'] / functions_:.2f} % of the functions.\n")
    given = sum(v for k, v in count.items() if k[3])
    print(f"The proved encoder can write {100 * given / total:.2f} % of the words, and all words of {100 * tally['functions of given words'] / functions_:.2f} % of the functions. "
          f"{tally['words of distances']} more are its distances.\n")
    print("| form | words | % | functions % | model | theorem | proved encoder's | cases on this Mac | example |\n|---|--:|--:|--:|---|---|---|--:|---|")
    for key, v in sorted(count.items(), key=lambda kv: -kv[1]):
        form, model, theorem, own = key
        if every or not theorem or not own or v / total > .001:
            w, text, where = example[key]
            print(f"| {form} | {v} | {100 * v / total:.3f} | {100 * len(inside[key]) / functions_:.2f} | {model or 'NONE'} | {theorem or '-'} | {'yes' if own else '-'} | {ran[form]} | `{w}` {text}, {where[-70:]} |")
    print(f"\nWith a meaning, but not tried on this Mac: {', '.join(sorted({k[0] for k in count if k[1] and k[1] != 'no step' and not ran[k[0]]})) or 'none'}.\n")


def constructors(text, name):
    """How many arguments each constructor of a data type has."""
    body = text[text.index(f"pub data {name} :"):]; body = body[:body.index("\n\n")]; found = {}
    for line in body.splitlines()[1:]:
        names, _, kind = line.split("--")[0].partition(" : ")
        count = 0
        for part in re.split("→", kind)[:-1]:
            groups = re.findall(r"\(([^:()]*):[^()]*\)", part)
            count += sum(len(g.split()) for g in groups) if groups else 1
        for one in names.split(): found[one] = count
    return found


def compare_model(antt, n):
    """AnTT computes the original decoder for these words, and its answer must have the constructor that covers.py names."""
    random.seed(7)
    words = []
    for name, word, free, asks in covers.THEOREMS:  # words that theorems speak about
        for _ in range(4):
            w = word | random.getrandbits(32) & free
            if asks is None or asks(w): words.append(w)
    pool = json.load(open(os.environ["WORDS"])) if "WORDS" in os.environ else []
    words += random.sample(pool, min(n, len(pool)))
    while len(words) < 2 * n:
        w = random.getrandbits(32)
        words.append(w if random.random() < .3 else w & ~(0xF << 25) | random.choice([4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15]) << 25)
    names = sorted({covers.meaning(w) or "" for w in words} - {""}); richer = [n[7:] for n in names if n.startswith("richer ")]; plain = [n for n in names if " " not in n]
    fields = constructors(open(f"{here}/../../../compiler/backend/arm64/model/src/Decode.antt").read(), "Instr") | {
        "richer " + k: v for k, v in constructors(open(f"{here}/../../../compiler/backend/arm64/model/src/Richer.antt").read(), "Richer").items()}
    def case(name): return f"{'Plain' if name in plain else 'More'}.{name.split()[-1]}" + " _" * fields[name]
    text = ("use Arm64.Decode as Plain\nfrom Arm64.Decode use Instr, decode, decode_more\nuse Arm64.Richer as More\n"
            "from Arm64.Richer use Richer, decode_richer, logical_constant, repeated\nfrom Prim.Native.Nat use ℕ\nfrom std.Option use Option, none, some\nfrom std.Path use refl, ◌≡◌\n\n"
            "name_of_richer : Richer → ℕ\n" + "".join(f"name_of_richer ({case('richer ' + n)}) = {names.index('richer ' + n) + 1}\n" for n in richer) + ("name_of_richer _ = 0\n\n" if len(richer) < sum(" " in k for k in fields) else "\n") +
            "name_of : Option Instr → ℕ\nname_of none = 0\nname_of (some (Plain.richer it)) = name_of_richer it\n"
            + "".join(f"name_of (some ({case(n)})) = {names.index(n) + 1}\n" for n in plain) + (f"name_of _ = {len(names) + 9}\n\n" if len(plain) < sum(" " not in k and k != "richer" for k in fields) else "\n"))
    root = os.path.realpath(f"{here}/../../../.."); A = f"{root}/rattle/compiler/backend/arm64"
    for i, w in enumerate(words): text += f"w{i}_{w:08x} : name_of (decode {w}) ≡ {names.index(covers.meaning(w)) + 1 if covers.meaning(w) else 0}\nunfolding decode decode_more decode_richer logical_constant repeated name_of name_of_richer\nw{i}_{w:08x} = refl\n\n"
    with tempfile.TemporaryDirectory() as t:
        os.makedirs(f"{t}/src"); open(f"{t}/src/Lib.antt", "w").write(text)
        lib = f"{root}/antt/lib"
        json.dump({"name": "Names", "mounts": {"std": lib, "native": f"{lib}/native", "Arm64": f"{A}/model", "RattleIeee": f"{root}/rattle/logic/semantics/ieee",
                                               "RattleIntegers": f"{root}/rattle/logic/semantics/integers"}, "native-extensions": ["nat"]}, open(f"{t}/antt-project.json", "w"))
        r = subprocess.run([antt, "check", "-j", "1", f"{t}/src"], capture_output=True, text=True)
    out = r.stdout + r.stderr
    print(f"{len(words)} words, exit {r.returncode}"); print(out[:3000])
    return r.returncode


def main():
    args = sys.argv[1:]
    if args[:1] == ["--model"]: sys.exit(compare_model(args[1], int(args[2]) if len(args) > 2 else 300))
    out = None; every = "--all" in args; args = [a for a in args if a != "--all"]
    if args and args[0] == "--json": out = args[1]; args = args[2:]
    if not args: sys.exit(__doc__)
    saved, failed, ran = {}, False, tried()
    for arg in args:
        label, _, paths = arg.partition("=")
        label, _, only = label.partition("@")
        count, inside, example, tally, distinct, strange = survey(paths.split(","), only)
        if not tally["words"]: print(f"## {arg.partition('=')[0]}\n\nNone.\n"); continue
        show(arg.partition("=")[0], count, inside, example, tally, every, ran)
        wrong = a64.check(distinct)
        print(f"llvm-mc agrees on {len(distinct) - len(wrong)} of {len(distinct)} distinct words; {len(strange)} have no form here.\n")
        for w, ours, theirs in wrong[:20]: print(f"- {w:08x}: {ours}: {theirs}")
        failed |= bool(wrong or strange)
        saved[arg.partition("=")[0]] = {"tally": tally, "forms": [[*k, v, len(inside[k]), *example[k]] for k, v in count.most_common()], "words": distinct}
    if out: json.dump(saved, open(out, "w"))
    sys.exit(failed)


if __name__ == "__main__": main()
