# SPDX-License-Identifier: Apache-2.0
"""Reads a recipe to its last unit.

A recipe is data that the compiler writes among the code: it says how the runtime makes the tables of a function, a type or
an impl. compiler/backend/abi/tables/recipes/src/format.rt describes it. `read` follows the header to every piece, as the runtime
does, and gives why something isn't as that file says. Every unit has to belong to exactly what refers to it, and what no
piece has must be a zero that fills up to 8 or 16 bytes."""

FUNCTION, PLAIN, SCOPE, TYPE, IMPL = range(5)
END, APPLY, APPLY_WITNESS, BUILT_IN, NUMBER, PART, ARGUMENT_OF, METHOD, CONSTANT, VTABLE, LAY_OUT = range(11)
OFFSET, FIELD_TYPE, APPLY_WITH_CODE = 12, 13, 14
SCALARS, FIRST_CONSTANT = 18, 32


class Wrong(Exception): pass


class Recipe:
    def __init__(self, words, distance):
        """`distance(byte, value)` sees where a distance leads, and gives what is wrong with that or None."""
        self.u = [w >> s & 0xFFFF for w in words for s in (0, 16)]
        self.seen, self.distance = {}, distance

    def take(self, at, what, count=1):
        """Units may be read twice, but only as the same thing."""
        for i in range(at, at + count):
            if i >= len(self.u): raise Wrong(f"{what} at unit {i} is past the end")
            if self.seen.setdefault(i, (what, at)) != (what, at): raise Wrong(f"unit {i} is {what} and {self.seen[i][0]}")
        return self.u[at] if count == 1 else sum(self.u[at + i] << 16 * i for i in range(count))

    def lead(self, at, may_be_zero=False):
        n = self.take(at, "a distance", 4)
        wrong = self.distance(2 * at, n)
        if wrong and not (may_be_zero and n == 0 and wrong == "none"): raise Wrong(f"the distance at unit {at}: {wrong}")

    def operand(self, at, what="an operand"):
        n = self.take(at, what); kind, index = n % 4, n // 4
        if kind == 2 and index >= 32: raise Wrong(f"register {index} at unit {at}")
        if kind == 3:
            if index >= FIRST_CONSTANT: self.lead(4 * (index - FIRST_CONSTANT))
            elif index >= SCALARS: raise Wrong(f"scalar {index} at unit {at}")

    def zero(self, at):
        if self.take(at, "an unused unit"): raise Wrong(f"unit {at} should be 0")

    def step(self, at, types_only, ends_method=False):
        first = self.take(at, "a step"); op, count = first % 16, first // 16
        if op == END:
            if count: raise Wrong(f"END with items at unit {at}")
            return None
        if op not in range(1, 11) and op not in (OFFSET, FIELD_TYPE, APPLY_WITH_CODE): raise Wrong(f"step {op} at unit {at}")
        if types_only and not ends_method and op > ARGUMENT_OF: raise Wrong(f"step {op} at unit {at}, in a type or an impl")
        a, b, items = at + 2, at + 3, at + 4
        if op == LAY_OUT or ends_method: self.zero(at + 1)
        elif self.take(at + 1, "a destination") % 4 not in (1, 2) or self.u[at + 1] % 4 == 2 and self.u[at + 1] // 4 >= 32: raise Wrong(f"unit {at + 1} is no destination")
        if op in (APPLY, APPLY_WITH_CODE):
            fixed = 2 if op == APPLY else 6
            if count < fixed: raise Wrong(f"{count} items at unit {at}")
            self.lead(a)
            if op == APPLY_WITH_CODE: self.lead(items + 2)
            for i in range(fixed, count): self.operand(items + i)
        elif op == NUMBER:
            if count != 4: raise Wrong(f"{count} items at unit {at}")
            self.zero(a); self.zero(b); self.take(items, "a const", 4)
        elif op in (OFFSET, FIELD_TYPE):
            if count % 2: raise Wrong(f"half a field at unit {at}")
            self.operand(a); self.zero(b)
            for i in range(count): self.take(items + i, "a path")
        elif op == LAY_OUT:
            self.zero(a); self.zero(b)
            for i in range(count): self.operand(items + i)
        else:
            if op == BUILT_IN:
                if self.take(a, "a head") not in (1, 2, 3): raise Wrong(f"head {self.u[a]} at unit {a}")
                self.zero(b)
                if count not in (1, 2): raise Wrong(f"{count} items at unit {at}")
            else:
                self.operand(a)
                if op in (APPLY_WITNESS, VTABLE): self.zero(b)
                else: self.take(b, "an index")
                if count and op not in (APPLY_WITNESS, METHOD): raise Wrong(f"{count} items at unit {at}")
            for i in range(count): self.operand(items + i)
        return items + count

    def steps(self, at, types_only):
        """Gives the unit after END."""
        done = set()
        while at not in done:
            done.add(at); after = self.step(at, types_only)
            if after is None: return at + 1
            at = after

    def read(self):
        kind = self.take(0, "the kind"); self.take(1, "the argument count"); below = self.take(2, "the word count")
        if kind in (FUNCTION, PLAIN, SCOPE):
            if kind == PLAIN and (self.u[1] or below != 1): raise Wrong("a plain function with arguments or slots")
            self.lead(3, may_be_zero=True)
            place = self.take(7, "a position")
            if place: self.operand(self.steps(place, False))
        elif kind == IMPL:
            parts, methods, constants = (self.take(i, "a count") for i in (3, 4, 5)); at = 6
            for i in range(parts): self.operand(self.steps(self.take(at + i, "a position"), True))
            at += parts
            for i in range(methods):
                after = self.steps(self.take(at + i, "a position"), True)
                if self.u[after] % 16 != APPLY: raise Wrong(f"no APPLY after a method's steps, at unit {after}")
                self.step(after, True, True)
            at += methods
            for i in range(constants):
                form = self.take(at + 5 * i, "a constant's form")
                if form == 0: self.lead(at + 5 * i + 1)
                elif form in (1, 2):
                    self.take(at + 5 * i + 1, "a parameter"); self.take(at + 5 * i + 2, "an index"); self.zero(at + 5 * i + 3); self.zero(at + 5 * i + 4)
                else: raise Wrong(f"constant form {form}")
        elif kind == TYPE: self.type()
        else: raise Wrong(f"kind {kind}")
        # What is left fills up: to a word before the distances to plain types, and to the end.
        rest = [i for i in range(len(self.u)) if i not in self.seen]
        for i in rest:
            if self.u[i]: raise Wrong(f"unit {i} of {len(self.u)} is {self.u[i]:#x}, and nothing leads to it")
        last = max(self.seen) + 1
        if len(self.u) - last > 7: raise Wrong(f"{len(self.u) - last} units after the last piece")
        if len([i for i in rest if i < last]) > 3: raise Wrong("more than 3 unused units inside")

    def type(self):
        place = self.take(3, "a position")
        variants, fields = self.take(4, "a count"), self.take(5, "a count")
        size, _, flags = self.take(6, "the tag's size"), self.take(7, "the alignment"), self.take(8, "the flags")
        if size not in (0, 1, 2, 4, 8, 16) or flags > 3: raise Wrong("a tag's size or flags that no type has")
        valid = self.take(9, "a position")
        if valid: self.take(valid, "the range's size"); self.take(valid + 1, "a number", 4); self.take(valid + 5, "a number", 4)
        at = 10
        for i in range(variants):
            p = self.take(at + i, "a position"); self.take(p, "a first field"); n = self.take(p + 1, "a field count")
            for j in range(n): self.take(p + 2 + j, "a field")
            if flags & 2: self.take(p + 2 + n, "a discriminant", 4)
        at += variants; own = place
        for i in range(fields):
            steps = self.take(at + 2 * i, "a position"); self.steps(steps, True); self.operand(at + 2 * i + 1)
            if i == 0: own = steps
        if self.u[1]: self.steps(place, True); return
        # Its table: the words below the head, the head, and the head's position in bytes.
        if self.take(place, "the head", 4): raise Wrong("the head isn't 0")
        if self.take(place + 4, "the head's place", 4) != 2 * place: raise Wrong("the word after the head isn't its place")
        info = self.take(place - 8, "a word", 4)
        if info >> 48 != fields: raise Wrong(f"the table has {info >> 48} fields, and the header {fields}")
        words = 5 + fields + (2 if info >> 24 & 4 else 0)
        for i in range(1, words + 1): self.take(place - 4 * i, "a word", 4)
        if fields: return
        # With no fields nothing leads to their steps, which are only an END before the table.
        self.steps(place - 4 * words - 1, True)


def read(words, distance):
    """None, or what is wrong."""
    try: Recipe(words, distance).read()
    except Wrong as it: return str(it)
    return None
