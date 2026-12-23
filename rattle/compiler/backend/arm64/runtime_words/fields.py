#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""fields.py [--check]: writes what the lemmas in lemmas/ say about a word's fields, or says which are out of date.

The model's `decode_richer` tries about a hundred tests on a word, and grind runs out of steps if it has to work each one
out from a sum. So a lemma takes the word as a number of which it knows the value of each field that a test reads. A line

    -- fields: NAME OPCODE FREE FIELD=PLACE:BITS...

asks for them: the word is OPCODE plus the fields, which are all in its lowest FREE bits. What follows it, up to an empty
line, is written by this script from the tests in ../model/src/Richer.antt. prove.py and quick.py stop if it's stale."""
import glob, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__))
MARK = re.compile(r"-- fields: (.*)\n(?:(?!\n).*\n)*")


def tests():
    """The fields that the decoder reads, each as its lowest place and how many bits."""
    text = open(HERE + "/../model/src/Richer.antt").read()
    text = text[text.index("\nmod _ (w : "):]
    found = {(int(a), int(b)) for a, b in re.findall(r"\bat w (\d+) (\d+)", text)}
    found |= {(int(a), 1) for a in re.findall(r"\bbit w (\d+)", text)}
    others = re.findall(r"\b(?:at|bit) w (?!\d)\S+", text)
    if not found or others: raise SystemExit(f"fields.py can't read these tests: {others}")
    return sorted(found)


def written(asked, read):
    name, opcode, free, *fields = asked.split()
    opcode, free = int(opcode, 0), int(free)
    fields = [re.fullmatch(r"(\w+)=(\d+):(\d+)", f).groups() for f in fields]
    if opcode % 2 ** free or any(int(p) + int(b) > free for _, p, b in fields): raise SystemExit(f"fields.py: {name} has a field above bit {free}")
    names = " ".join(f for f, _, _ in fields)
    at = lambda place, bits: f"w / 2 ^ {place} % 2 ^ {bits}"
    lines = [f"({at(p, b)} ≡ {f})" for f, p, b in fields] + [f"({opcode} ≤ w) × (w < {opcode + 2 ** free})"]
    for place, bits in read:
        least = (opcode >> place) % 2 ** bits
        if place >= free: lines.append(f"({at(place, bits)} ≡ {least})")
        elif place + bits > free:
            most = least + 2 ** (free - place) - 1
            lines.append(f"({least} ≤ {at(place, bits)}) × ({at(place, bits)} ≤ {most})")
    return (f"-- fields: {asked}\nabbrev {name} : (w {names} : ℕ) → Type 0\n{name} w {names} =\n    " + "\n    × ".join(lines) + "\n")


def stale(write=False):
    """The files whose fields aren't what the decoder's tests ask for. With `write` it puts them right."""
    read, found = tests(), []
    for path in sorted(glob.glob(HERE + "/lemmas/*.antt")):
        old = open(path).read()
        new = MARK.sub(lambda m: written(m[1], read), old)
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
