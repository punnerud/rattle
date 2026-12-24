# SPDX-License-Identifier: Apache-2.0
"""The parts of an arm64 Mach-O executable that a trace needs: symbols and code."""
from pathlib import Path
import struct
import sys

sys.path.append(str(Path(__file__).resolve().parent.parent / "rattle-mac"))
from symbol_names import item_name  # noqa: E402

PROLOGUE = 0xF81F8085  # stur x5, [x4, #-8]
PUSH = 0xF81F8C90  # str x16, [x4, #-8]!, the return address
BL = 0b100101


class Image:
    def __init__(self, path):
        self.data = bytearray(Path(path).read_bytes())
        magic, _, _, _, count = struct.unpack_from("<5I", self.data)
        if magic != 0xFEEDFACF:
            raise ValueError(f"{path} is no 64-bit Mach-O file")
        self.base, self.sections, names = None, [], []
        at = 32
        for _ in range(count):
            kind, size = struct.unpack_from("<II", self.data, at)
            if kind == 0x19:
                name = self.data[at + 8:at + 24].rstrip(b"\0")
                if name == b"__TEXT":
                    self.base = struct.unpack_from("<Q", self.data, at + 24)[0]
                for i in range(struct.unpack_from("<I", self.data, at + 64)[0]):
                    s = at + 72 + 80 * i
                    start, length, offset = struct.unpack_from("<QQI", self.data, s + 32)
                    self.sections.append((self.data[s:s + 16].rstrip(b"\0").decode(), start, length, offset))
            elif kind == 2:
                table, number, strings, _ = struct.unpack_from("<4I", self.data, at + 8)
                for i in range(number):
                    text, sort, _, _, value = struct.unpack_from("<IBBHQ", self.data, table + 16 * i)
                    if sort & 0xE0 == 0 and sort & 0x0E == 0x0E:
                        end = self.data.index(0, strings + text)
                        names.append((value - self.base, item_name(self.data[strings + text:end].decode())))
            at += size
        _, start, self.length, self.offset = next(s for s in self.sections if s[0] == "__text")
        self.start = start - self.base
        self.names = sorted(names)
        # A function's symbol. A generic start-up stub and its table share the name, so the code decides.
        places = sorted({at for at, _ in names if self.has(at)})
        ends = dict(zip(places, places[1:] + [self.start + self.length]))
        self.functions = {}
        for at, name in self.names:
            if self.has(at) and self.word(at) == PROLOGUE and not name.endswith((".thunk", ".shortcut")):
                self.functions[name] = (at, ends[at])

    def has(self, at):
        return self.start <= at < self.start + self.length

    def word(self, at):
        return struct.unpack_from("<I", self.data, self.offset + at - self.start)[0]

    def code(self, at, end):
        return bytes(self.data[self.offset + at - self.start:self.offset + end - self.start])

    def function_at(self, at):
        return next((n for n, (start, end) in self.functions.items() if start <= at < end), None)

    def name_of(self, at):
        """The last symbol at or before an address, and how far it is past it."""
        found = None
        for place, name in self.names:
            if place > at:
                break
            if found is None or place > found[0]:
                found = (place, name)
        return None if found is None else f"{found[1]}+{at - found[0]}"


def signed(value, bits):
    return value - (1 << bits) if value >> (bits - 1) else value


def distances(image, name):
    """The words of a function's code that are distances, with what they lead to, and whether that is a call.

    The encoder writes `adr x16, #n; ldrsw x17, <the word>; add x, x16, x17`, where x16 is the word's end. In a long call,
    x16 is then pushed. A short call is `adr x16, #12; str x16, [x4, #-8]!; bl`, whose distance is in the `bl`.
    """
    start, end = image.functions[name]
    out = {}
    for at in range(start + 4, end - 4, 4):
        word = image.word(at)
        if word & 0xFF00001F == 0x98000011 and image.word(at - 4) & 0x9F00001F == 0x10000010:  # ldrsw x17; adr x16
            place = at + 4 * signed(word >> 5 & 0x7FFFF, 19)
            if at < place < end:
                out[place] = (place + 4 + signed(image.word(place), 32), image.word(at + 8) == PUSH)
    for at in range(start + 4, end, 4):
        word = image.word(at)
        if word >> 26 == BL and image.word(at - 4) == PUSH:
            out[at] = (at + 4 * signed(word & 0x3FFFFFF, 26), True)
    return out


def steps(image, name):
    """A function's instructions, with what each address means in place of its distance."""
    at, end = image.functions[name]
    far, out = distances(image, name), []
    start = at
    while at < end:
        word = image.word(at)
        meaning = word
        if at in far:
            target = far[at][0]
            meaning = ("to", target - start if start <= target < end else image.name_of(target))
        elif word >> 26 == 0b000101:  # b
            target = at + 4 * signed(word & 0x3FFFFFF, 26)
            meaning = ("b", target - start if start <= target < end else image.name_of(target))
        out.append(meaning)
        at += 4
    return out


def constant(word):
    """The value of a `mov` of one constant, with its register, or None."""
    if word & 0xFF800000 == 0xD2800000:  # movz x, #n, lsl #s
        return word & 31, (word >> 5 & 0xFFFF) << 16 * (word >> 21 & 3)
    if word & 0xFF800000 == 0x92800000:  # movn x, #n, lsl #s
        return word & 31, ~((word >> 5 & 0xFFFF) << 16 * (word >> 21 & 3)) & (1 << 64) - 1
    if word & 0xFF8003E0 == 0xB20003E0:  # orr x, xzr, #bits
        n, immr, imms = word >> 22 & 1, word >> 16 & 63, word >> 10 & 63
        size = 64 if n else 1 << (5 - next((i for i in range(6) if not imms >> (5 - i) & 1), 5))
        ones = (1 << (imms & (size - 1)) + 1) - 1
        turn = immr & (size - 1)
        part = (ones >> turn | ones << (size - turn)) & ((1 << size) - 1)
        return word & 31, sum(part << i for i in range(0, 64, size))
    return None


def places(image, name):
    """Each line and column in the function's code, which the compiler gives to calls that report where they are."""
    at, end = image.functions[name]
    known, out = {}, []
    while at < end:
        word = image.word(at)
        found = constant(word)
        if found:
            known[found[0]] = found[1]
        elif word & 0xFF800000 == 0xF2800000 and word & 31 in known:  # movk
            shift = 16 * (word >> 21 & 3)
            known[word & 31] = known[word & 31] & ~(0xFFFF << shift) | (word >> 5 & 0xFFFF) << shift
            found = (word & 31, known[word & 31])
            if out and out[-1][0] == at - 4:  # only a part of this one
                out.pop()
        else:
            found = None
        # A line of 0 is left out, since those are small numbers that mean something else.
        if found and 0 < found[1] >> 32 < 1 << 20 and found[1] & 0xFFFFFFFF < 4096:
            out.append((at, (found[1] >> 32) + 1, (found[1] & 0xFFFFFFFF) + 1))
        at += 4
    return out


def calls(image, name):
    """The function's direct calls, as the addresses of their distances, which they return after, and names."""
    out = []
    for at, (target, is_call) in sorted(distances(image, name).items()):
        called = image.function_at(target) if is_call else None
        if called:
            out.append((at, called))
    return out
