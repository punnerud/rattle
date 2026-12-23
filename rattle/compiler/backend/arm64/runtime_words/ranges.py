#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""ranges.py [--check]: writes what the lemmas in lemmas/Others.antt say about a word's fields, or says if that is out of date.

It is fields.py as it was at first, for lemmas that grind proves: each field that a test reads has a value or a range. A line

    -- ranges: NAME OPCODE FREE FIELD=PLACE:BITS...

asks for them: the word is OPCODE plus the fields, which are all in its lowest FREE bits. A bit there that no field has is
as in OPCODE. What follows it, up to an empty line, is written by this script from the tests in ../model/src/Richer.antt. If
it's stale, the lemmas are refused, or prove the same as before."""
import glob, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__))
MARK = re.compile(r"-- ranges: (.*)\n(?:(?!\n).*\n)*")


def tests():
    """The fields that the decoder reads, each as its lowest place and how many bits."""
    text = open(HERE + "/../model/src/Richer.antt").read()
    text = text[text.index("\nmod _ (w : "):]
    found = {(int(a), int(b)) for a, b in re.findall(r"\bat w (\d+) (\d+)", text)}
    found |= {(int(a), 1) for a in re.findall(r"\bbit w (\d+)", text)}
    others = re.findall(r"\b(?:at|bit) w (?!\d)\S+", text)
    if not found or others: raise SystemExit(f"ranges.py can't read these tests: {others}")
    return sorted(found)


def written(asked, read):
    name, opcode, free, *fields = asked.split()
    opcode, free = int(opcode, 0), int(free)
    fields = [re.fullmatch(r"(\w+)=(\d+):(\d+)", f).groups() for f in fields]
    free_bits = sum((2 ** int(b) - 1) << int(p) for _, p, b in fields)
    if free_bits >> free or opcode & free_bits: raise SystemExit(f"ranges.py: {name} has a field above bit {free}, or on a bit of the opcode")
    names = " ".join(f for f, _, _ in fields)
    at = lambda place, bits: f"w / 2 ^ {place} % 2 ^ {bits}"
    lines = [f"({at(p, b)} ≡ {f})" for f, p, b in fields] + [f"({opcode} ≤ w) × (w < {opcode + free_bits + 1})"]
    for place, bits in read:
        least, may = (opcode >> place) % 2 ** bits, (free_bits >> place) % 2 ** bits
        if not may: lines.append(f"({at(place, bits)} ≡ {least})")
        elif may != 2 ** bits - 1: lines.append(f"({least} ≤ {at(place, bits)}) × ({at(place, bits)} ≤ {least + may})")
    return (f"-- ranges: {asked}\nabbrev {name} : (w {names} : ℕ) → Type 0\n{name} w {names} =\n    " + "\n    × ".join(lines) + "\n")


def stale(write=False):
    """The files whose fields aren't what the decoder's tests ask for. With `write` it puts them right."""
    read, found = tests(), []
    for path in sorted(glob.glob(HERE + "/lemmas/*.antt")):
        old = open(path).read()
        new = MARK.sub(lambda m: written(m[1], read), old)
        if old.count("-- ranges: ") != len(MARK.findall(old)): raise SystemExit(f"ranges.py can't read {path}")
        if new != old:
            found.append(os.path.basename(path))
            if write: open(path, "w").write(new)
    return found


if __name__ == "__main__":
    check = sys.argv[1:] == ["--check"]
    if sys.argv[1:] and not check: sys.exit("usage: ranges.py [--check]")
    found = stale(not check)
    print(("out of date: " if check else "written: ") + (", ".join(found) or "none"))
    sys.exit(1 if check and found else 0)
