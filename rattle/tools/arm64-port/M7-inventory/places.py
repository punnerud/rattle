# SPDX-License-Identifier: Apache-2.0
"""Where the distances in a Mach-O file lead: to a symbol of any section, once the linker's relocations are counted in."""
import bisect, struct
import words


class Places:
    def __init__(self, path):
        b, self.sections, _ = words.load(path); self.at, self.names, table, reloc = {}, {}, [], (0, 0); self.bytes = b
        at = 32
        for _ in range(struct.unpack_from("<I", b, 16)[0]):
            kind, size = struct.unpack_from("<2I", b, at)
            if kind == 0x19:
                for i in range(struct.unpack_from("<I", b, at + 64)[0]):
                    q = at + 72 + 80 * i
                    if b[q:q + 16].rstrip(b"\0") == b"__text": self.text = struct.unpack_from("<Q", b, q + 32)[0]; reloc = struct.unpack_from("<2I", b, q + 56)
            elif kind == 2:
                first, count, names, _ = struct.unpack_from("<4I", b, at + 8)
                for i in range(count):
                    name, t, section, _, value = struct.unpack_from("<IBBHQ", b, first + 16 * i)
                    text = b[names + name:b.index(b"\0", names + name)].decode(errors="replace")
                    table.append((t & 0xEE == 0xE, value, text))
                    if t & 0xEE == 0xE: self.names.setdefault(value, []).append((section, text))
            at += size
        # An object's distance to another section is a pair: the symbol to subtract, and the one to add.
        found = {}
        for i in range(reloc[1]):
            where, info = struct.unpack_from("<iI", b, reloc[0] + 8 * i)
            found.setdefault(where, []).append((info >> 28, info >> 27 & 1, info & 0xFFFFFF))
        for where, those in found.items():
            if len(those) == 2 and those[0][0] == 1 and those[1][0] == 0 and those[0][1] and those[1][1]:
                (_, _, minus), (_, _, plus) = those
                if table[minus][0]: self.at[self.text + where] = (table[plus][1] - table[minus][1] if table[plus][0] else None, table[plus][2])
        self.pairs = len(self.at)

    def lead(self, address, value, bits, base):
        """The address that a distance in the file leads to, or the name of a symbol that isn't in the file. The value counts
        from `base`."""
        extra = 0
        if address in self.at:
            extra, name = self.at[address]
            if extra is None: return name
        n = value + extra & 2 ** bits - 1
        return base + (n - 2 ** bits if n >> bits - 1 else n)

    def linker(self):
        """Apple's ld puts its number, 3, among the tools of LC_BUILD_VERSION. Ours lists no tool."""
        at = 32
        for _ in range(struct.unpack_from("<I", self.bytes, 16)[0]):
            kind, size = struct.unpack_from("<2I", self.bytes, at)
            if kind == 0x32:
                tools = [struct.unpack_from("<2I", self.bytes, at + 24 + 8 * i) for i in range(struct.unpack_from("<I", self.bytes, at + 20)[0])]
                for tool, v in tools:
                    if tool == 3: return f"Apple's ld {v >> 16}.{v >> 8 & 255}"
                if not tools: return "rattle's linker (macho/src/executable.rt)"
            at += size
        return "an unknown linker"

    def section(self, address):
        return next((s[0].decode() for s in self.sections if s[1] <= address < s[1] + s[2]), None)


# By a relocation's kind: the bits of a word that stay when a linker fills in BL or B, ADRP, and an offset in a page.
STAYS = {2: 0xFC000000, 3: 0x9F00001F, 4: 0xFFC003FF, 5: 0x9F00001F, 6: 0xFFC003FF, 8: 0x9F00001F, 9: 0xFFC003FF}


def filled(path):
    """The words of an object's code that a linker fills in, by address: the kind of the relocation."""
    b = open(path, "rb").read(); at, found = 32, {}
    for _ in range(struct.unpack_from("<I", b, 16)[0]):
        kind, size = struct.unpack_from("<2I", b, at)
        if kind == 0x19:
            for i in range(struct.unpack_from("<I", b, at + 64)[0]):
                q = at + 72 + 80 * i
                if b[q:q + 16].rstrip(b"\0") != b"__text": continue
                base = struct.unpack_from("<Q", b, q + 32)[0]; first, count = struct.unpack_from("<2I", b, q + 56)
                for k in range(count):
                    where, info = struct.unpack_from("<iI", b, first + 8 * k)
                    if info >> 28 != 10: found[base + where] = info >> 28  # 10 is an addend for the next one
        at += size
    return found
