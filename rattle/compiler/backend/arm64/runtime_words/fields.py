#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""fields.py [--check]: writes what the lemmas in lemmas/ say about a word's fields, or says which are out of date.

The model's `decode_richer` tries about a hundred tests on a word, which are too many cases for grind. So each test is rewritten
to its answer, and the decoder then computes. A line

    -- fields: NAME OPCODE FREE FIELD=PLACE:BITS... => RESULT

asks for that: the word is OPCODE plus the fields, which are all in its lowest FREE bits, and `decode_richer` gives RESULT. What
follows the line, up to an empty line, is written by this script from the tests in ../model/src/Richer.antt. `HasNAME` has the
value of each field that the opcode fixes, `NAME_tests` the tests that also read lower bits and fail whatever those are, and
`NAME_at` the result. They are lemmas like others, so a wrong line is refused, and so is a proof without one that it needs.
prove.py and quick.py stop if any is stale."""
import glob, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__))
MARK = re.compile(r"-- fields: (.*)\n(?:(?!\n).*\n)*")


def decoder():
    """The fields that the decoder reads, each as its lowest place and how many bits, and its tests against a number."""
    text = open(HERE + "/../model/src/Richer.antt").read()
    text = text[text.index("\nmod _ (w : "):]
    read = {(int(a), int(b)) for a, b in re.findall(r"\bat w (\d+) (\d+)", text)}
    read |= {(int(a), 1) for a in re.findall(r"\bbit w (\d+)", text)}
    others = re.findall(r"\b(?:at|bit) w (?!\d)\S+", text)
    if not read or others: raise SystemExit(f"fields.py can't read these tests: {others}")
    tests = {(int(a), int(b), int(k, 0)) for a, b, k in re.findall(r"\beqb \(at w (\d+) (\d+)\) (\w*\d\w*)\b", text)}
    wide = [(int(a), int(b), int(one, 0), int(other, 0))
            for a, b, one, other in re.findall(r"\beqb \(at w (\d+) (\d+)\) \(cond wide (\w+) (\w+)\)", text)]
    whole = {int(k, 0) for k in re.findall(r"\beqb w (\w+)", text)}
    based = {(int(k, 0), int(size)) for k, size in re.findall(r"\beqb w \((\w+) \+ (\d+) \* n\)", text)}
    # A field that is read behind another's test is gone once that is rewritten to its answer. So those that stand first in a
    # condition come last, and of the others the rarest first.
    often = lambda field: len(re.findall(rf"\bat w {field[0]} {field[1]}\b" + (rf"|\bbit w {field[0]}\b" if field[1] == 1 else ""), text))
    leads = lambda field: bool(re.search(rf"(?:only\s*\(+eqb \(at w {field[0]} {field[1]}\)|cond \(eqb \(at w {field[0]} {field[1]}\) \w+ &&)", text))
    read = sorted(read, key=lambda field: (leads(field), often(field), field))
    return read, sorted(tests), wide, sorted(whole), sorted(based)


def written(asked, tests_of):
    word, result = asked.split(" => ")
    name, opcode, free, *fields = word.split()
    opcode, free = int(opcode, 0), int(free)
    fields = [re.fullmatch(r"(\w+)=(\d+):(\d+)", f).groups() for f in fields]
    if opcode % 2 ** free or any(int(p) + int(b) > free for _, p, b in fields): raise SystemExit(f"fields.py: {name} has a field above bit {free}")
    names = " ".join(f for f, _, _ in fields)
    type_name = "Has" + "".join(p.capitalize() for p in name.split("_"))
    at = lambda place, bits: f"w / 2 ^ {place} % 2 ^ {bits}"
    read, tests, wide, whole, based = tests_of
    lines = [f"({at(p, b)} ≡ {f})" for f, p, b in fields] + [f"({opcode} ≤ w) × (w < {opcode + 2 ** free})"]
    lines += [f"({at(p, b)} ≡ {(opcode >> p) % 2 ** b})" for p, b in read if p >= free]
    n = next(f for f, p, b in fields if (p, b) == ("5", "5"))  # what the decoder calls n
    # What fails, and why. The first ones have a field in them that is rewritten later.
    fail = [(f"eqb ({at(place, bits)}) (cond (eqb ({at(31, 1)}) 1) {one} {other})", "grind_qf only fields") for place, bits, one, other in wide]
    late = []
    for place, bits, number in tests:
        if place >= free or place + bits <= free: continue
        least = (opcode >> place) % 2 ** bits
        if number < least: fail.append((f"eqb ({at(place, bits)}) {number}", "above (omega only fields)"))
        elif number >= least + 2 ** (free - place): fail.append((f"eqb ({at(place, bits)}) {number}", "below (omega only fields)"))
    for number, more, what in [(k, 0, f"{k}") for k in whole] + [(k, 31 * size, f"({k} + {size} * {n})") for k, size in based]:
        if number + more < opcode: late.append((f"eqb w {what}", "above (omega only fields)"))
        elif number >= opcode + 2 ** free: late.append((f"eqb w {what}", "below (omega only fields)"))
    # Of `fields`, each entry but the two bounds of the word is an equation.
    paths = [i for i in range(len(lines) + 1) if i not in (len(fields), len(fields) + 1)]
    rules = [f"tests.{i}" for i in range(len(fail))] + [f"fields.{i}" for i in paths]
    rules += [f"tests.{len(fail) + i}" for i in range(len(late))]
    rows = [", ".join(rules[i:i + 9]) for i in range(0, len(rules), 9)]
    fail += late
    return (f"-- fields: {asked}\nabbrev {type_name} : (w {names} : ℕ) → Type 0\n{type_name} w {names} =\n    " + "\n    × ".join(lines)
            + f"\n{name}_tests : (w {names} : ℕ)\n    → {type_name} w {names}\n    → " + "\n      × ".join(f"({test} ≡ false)" for test, _ in fail)
            + f"\n{name}_tests w {names} fields = (\n    " + ",\n    ".join(why for _, why in fail) + ")"
            + f"\n{name}_at : (w {names} : ℕ)\n    → {type_name} w {names}\n    → decode_richer w ≡ {result}"
            + f"\nunfolding decode_richer\n{name}_at w {names} fields =\n    let tests = {name}_tests w {names} fields in\n    rw (\n        "
            + ",\n        ".join(rows) + ") refl\n")


def stale(write=False):
    """The files whose fields aren't what the decoder's tests ask for. With `write` it puts them right."""
    tests, found = decoder(), []
    for path in sorted(glob.glob(HERE + "/lemmas/*.antt")):
        old = open(path).read()
        new = MARK.sub(lambda m: written(m[1], tests), old)
        if old.count("-- fields: ") != len(MARK.findall(old)): raise SystemExit(f"fields.py can't read {path}")
        if new != old:
            found.append(os.path.basename(path))
            if write: open(path, "w").write(new)
    return found


if __name__ == "__main__":
    check = sys.argv[1:] == ["--check"]
    if sys.argv[1:] and not check: sys.exit("usage: fields.py [--check]")
    found = stale(not check)
    print(("out of date: " if check else "written: ") + (", ".join(found) or "none"))
    sys.exit(1 if check and found else 0)
