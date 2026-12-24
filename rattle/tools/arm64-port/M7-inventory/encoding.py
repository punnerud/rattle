#!/usr/bin/env python3
"""The proved encoder's words, worked out from its specification, and the list in covers.py compared with them.

  encoding.py                 compares both ways, over every instruction with every register, width, condition and offset
  encoding.py --antt ANTT [N] also has AnTT itself work out `words_of`: for every instruction without a constant or an
                              offset, and for N with one (2,000 unless given)

This reads arm64/over/.../assembler/specs/Encoding.antt by itself: the part of the language that its clauses use. So
nobody has to copy the words by hand, and a changed clause shows up here."""
import itertools, json, os, random, re, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ARM64 = os.path.normpath(HERE + "/../../../compiler/backend/arm64")
SPEC = ARM64 + "/over/compiler/backend/x86/assembler/specs/Encoding.antt"
TOKEN = re.compile(r"\s*(0[xb][0-9A-Fa-f]+|\d+|[A-Za-z_][\w.-]*|\+\+|∷|&&|\|\||[()\[\],=+*/%^:-])")


class Con(tuple):
    """A constructor and its fields."""


class Reader:
    """An expression as nested tuples."""
    LEVELS = [["∷", "++"], ["||"], ["&&"], ["+", "-"], ["*", "/", "%"], ["^"]]
    ENDS = {"then", "else", "in", "let"}

    def __init__(self, text):
        self.t, at = [], 0
        while text[at:].strip():
            m = TOKEN.match(text, at)
            if not m: sys.exit(f"{SPEC}: can't read {text[at:at + 60]!r}")
            self.t.append(m[1]); at = m.end()
        self.i = 0

    def look(self): return self.t[self.i] if self.i < len(self.t) else None

    def take(self, want=None):
        t = self.look(); self.i += 1
        if want and t != want: sys.exit(f"{SPEC}: expected {want}, found {t} in {' '.join(self.t[:40])}")
        return t

    def whole(self):
        e = self.expression()
        if self.look() is not None: sys.exit(f"{SPEC}: left over: {self.t[self.i:self.i + 10]}")
        return e

    def expression(self):
        if self.look() == "let":
            self.take(); name = self.take(); self.take("="); value = self.expression(); self.take("in")
            return "let", name, value, self.expression()
        if self.look() == "if":
            self.take(); c = self.expression(); self.take("then"); a = self.expression(); self.take("else")
            return "if", c, a, self.expression()
        return self.level(0)

    def level(self, k):
        if k == len(self.LEVELS): return self.applied()
        left = self.level(k + 1)
        if k == 0:  # to the right
            if self.look() in self.LEVELS[0]: op = self.take(); return "op", op, left, self.level(0)
            return left
        while self.look() in self.LEVELS[k]: op = self.take(); left = "op", op, left, self.level(k + 1)
        return left

    def applied(self):
        parts = [self.atom()]
        while self.look() and self.look() not in self.ENDS and re.match(r"[\w(\[]", self.look()): parts.append(self.atom())
        return parts[0] if len(parts) == 1 else ("apply", *parts)

    def atom(self):
        t = self.take()
        if t == "(": e = self.expression(); self.take(")"); return e
        if t == "[":
            items = []
            while self.look() != "]":
                items.append(self.expression())
                if self.look() == ",": self.take()
            self.take(); return "list", *items
        if re.match(r"\d", t): return "number", int(t, 0)
        return "name", t


OPS = {"+": lambda a, b: a + b, "-": lambda a, b: max(a - b, 0), "*": lambda a, b: a * b, "/": lambda a, b: a // b if b else 0,
       "%": lambda a, b: a % b if b else a, "^": lambda a, b: a ** b, "&&": lambda a, b: a and b, "||": lambda a, b: a or b,
       "++": lambda a, b: a + b, "∷": lambda a, b: [a] + b}
BUILT = {"ltb": (2, lambda a, b: a < b), "leb": (2, lambda a, b: a <= b), "eqb": (2, lambda a, b: a == b),
         "cond": (3, lambda c, a, b: a if c else b), "of_ℤ": (2, lambda width, n: n % 2 ** width)}


class Spec:
    def __init__(self, path=SPEC):
        text = re.sub(r"--.*", "", open(path).read())
        text = text[text.index("abbrev pub number :"):text.index("unfoldable pub code_bytes")]
        self.clauses = {}
        for block in re.split(r"^abbrev pub ", text, flags=re.M)[1:]:
            name = block.split()[0]
            lines = re.split(r"^(?=" + re.escape(name) + r"\b)", block, flags=re.M)
            self.clauses[name] = []
            for clause in lines[2:]:
                left, right = re.split(r"\s=\s", clause, maxsplit=1)
                pattern = Reader(left).whole()
                self.clauses[name].append(([] if pattern[0] == "name" else list(pattern[2:]), Reader(right).whole()))
        self.clauses["low_bits"] = [([("name", "n")], ("apply", ("name", "of_ℤ"), ("number", 32), ("name", "n")))]

    def match(self, pattern, value, env):
        if pattern[0] == "name" and not re.match(r"[A-Z]", pattern[1]):
            if pattern[1] != "_": env[pattern[1]] = value
            return True
        name, *fields = [pattern[1]] if pattern[0] == "name" else [pattern[1][1], *pattern[2:]]
        return isinstance(value, Con) and value[0] == name.split(".")[-1] and len(fields) == len(value) - 1 \
            and all(self.match(p, v, env) for p, v in zip(fields, value[1:]))

    def call(self, name, args):
        if name in BUILT: n, f = BUILT[name]; return f(*args) if len(args) == n else (name, *args)
        clauses = self.clauses[name]
        need = len(clauses[0][0])
        if not need and args:  # another name for a function
            body = clauses[0][1]
            return self.call(body[1][1], [self.value(x, {}) for x in body[2:]] + args)
        for patterns, body in clauses:
            env = {}
            if all(self.match(p, a, env) for p, a in zip(patterns, args)): return self.value(body, env)
        sys.exit(f"{name}: no clause for {args}")

    def value(self, e, env):
        kind = e[0]
        if kind == "number": return e[1]
        if kind == "list": return [self.value(x, env) for x in e[1:]]
        if kind == "op": return OPS[e[1]](self.value(e[2], env), self.value(e[3], env))
        if kind == "if": return self.value(e[2] if self.value(e[1], env) else e[3], env)
        if kind == "let": return self.value(e[3], {**env, e[1]: self.value(e[2], env)})
        if kind == "name":
            if e[1] in env: return env[e[1]]
            if "." in e[1] and e[1].split(".")[0] in env: return dict(offset=env[e[1].split(".")[0]][2], base=env[e[1].split(".")[0]][1])[e[1].split(".")[1]]
            return Con((e[1].split(".")[-1],)) if e[1][0].isupper() else self.call(e[1], [])
        return self.call(e[1][1], [self.value(x, env) for x in e[2:]])

    def words(self, i): return self.call("words_of", [i])


names = lambda text: [Con((n,)) for n in text.split()]
REGISTERS = names("Rax Rcx Rdx Rbx Rsp Rbp Rsi Rdi R8 R9 R10 R11 R12 R13 R14 R15")
XMMS = names("Xmm0 Xmm1 Xmm2 Xmm3 Xmm4 Xmm5 Xmm6 Xmm7")
WIDTHS = names("Bits8 Bits16 Bits32 Bits64")
CONDITIONS = names("Equal NotEqual AboveOrEqual Below Parity NoParity Above BelowOrEqual GreaterOrEqual Less Greater LessOrEqual")
PRECISIONS = names("Single Double")
ALU = names("Add Sub Cmp And Or Xor Adc Sbb")
SHIFTS = names("Shl Shr Sar")
FLOATS = names("Add Sub Mul Div Sqrt") + [Con(("Round", r)) for r in names("TiesEven TowardNegative TowardPositive TowardZero")]
LOCKED = names("Swap Add CompareSwap")
FAR = 0x12345678


def every(name, *kinds): return (Con((name, *fields)) for fields in itertools.product(*kinds))


def with_offsets(offsets, registers=REGISTERS):
    at = [Con(("Address", r, n)) for r in registers for n in offsets]
    mem = [Con(("Mem", a)) for a in at]
    yield from every("Mov", registers, mem); yield from every("Load", registers, WIDTHS, at)
    yield from every("Store", WIDTHS, at, registers); yield from every("Alu", ALU, registers[:1], mem)
    for name in ("LoadWide", "StoreWide", "EqualWide"): yield from every(name, at)


def with_constants(some, registers=REGISTERS):
    imm = [Con(("Imm", n)) for n in some]
    at = [Con(("Address", r, n)) for r in registers for n in some]
    yield from every("Mov", registers, imm); yield from every("MovAbs", registers, [n % 2 ** 64 for n in some])
    yield from every("Alu", ALU, registers, imm); yield from every("Imul", registers, imm)
    yield from every("Lea", registers, at); yield from every("LeaWide", registers, [n % 2 ** 32 for n in some])
    yield from every("ShiftImm", SHIFTS, registers, [n % 256 for n in some]); yield from every("Rorx", registers, [n % 256 for n in some])
    yield from every("LoadAcquire", registers, WIDTHS, at); yield from every("StoreRelease", WIDTHS, at, registers)
    yield from every("Locked", LOCKED, WIDTHS, at, registers); yield from with_offsets(some, registers)
    yield from every("Imul", registers, [Con(("Mem", a)) for a in at])


def plain():
    """Every instruction that has no constant and no offset."""
    R, X, P = REGISTERS, XMMS, PRECISIONS
    reg = [Con(("Reg", r)) for r in R]
    yield from every("Mov", R, reg); yield from every("Alu", ALU, R, reg); yield from every("Imul", R, reg)
    yield from every("ZeroExtend", R, WIDTHS); yield from every("SignExtend", R, WIDTHS); yield from every("Shift", SHIFTS, R)
    yield from every("Cmov", CONDITIONS, R, R); yield from every("Set", CONDITIONS, R)
    for name in ("Mul", "Idiv", "Div", "SignsWide", "CallIndirect", "JumpIndirect"): yield from every(name, R)
    yield from every("Bits", names("Lzcnt Tzcnt Popcnt"), R, R)
    yield from every("ToXmm", X, R); yield from every("FromXmm", P, R, X); yield from every("SpreadWide", X)
    yield from every("Float", FLOATS, P, X, X); yield from every("MulAdd", P, X, X, X); yield from every("Ucomis", P, X, X)
    yield from every("IntToFloat", P, X, R); yield from every("FloatToInt", P, R, X); yield from every("FloatToFloat", P, X, X)
    for name in ("Cqo", "ClearHighHalves", "Pause", "Ret", "Ud2", "Syscall"): yield Con((name,))


def relative():
    """Without the distance, which is data."""
    yield from names("Jump Call FarJump"); yield from every("JumpIf", CONDITIONS); yield from every("FarJumpIf", CONDITIONS); yield from every("LoadAddress", REGISTERS)


def from_spec(spec):
    """Every word that the specification gives."""
    out = set()
    for i in plain(): out.update(spec.words(i))
    for op in relative(): out.update(spec.call("relative_words", [op]) + spec.call("near_words", [op]))
    for i in with_offsets(range(-256, 256)): out.update(spec.words(i))
    for i in with_constants([FAR, -1, 0]): out.update(spec.words(i))
    # Each of a constant's four parts by itself takes every value, in each register that one is put in. So does `MOVN`'s.
    for d in range(18):
        for part, op in ((0, 0xD2800000), (0, 0x92800000), *((part, 0xF2800000) for part in (1, 2, 3))):
            word = spec.call("part_word", [op, d, 0, part])
            assert spec.call("part_word", [op, d, 0xFFFF << 16 * part, part]) == word + (0xFFFF << 5)
            out.update(range(word, word + (1 << 21), 32))
    # Every sum that fits in one word, in the registers that `sum_words` is given.
    for d, base in {(w % 32, w >> 5 & 31) for i in with_constants([1]) for w in spec.words(i) if w & 0xFFFFFC00 == 0x91000400}:
        for op, of in ((0x91000000, lambda n: n), (0xD1000000, lambda n: 2 ** 64 - n)):
            word = op + base * 32 + d
            assert all(spec.call("sum_words", [d, base, of(n)]) == [word + n * 1024] for n in (*(1 << i for i in range(12)), 4095))
            assert len(spec.call("sum_words", [d, base, of(4096)])) > 1
            out.update(range(word + 1024 * (op == 0xD1000000), word + (1 << 22), 1024))
    return out


def near_jumps(spec):
    """A jump within a function has any `B`, which are too many to list. Every bit of its field comes from the distance."""
    import covers
    for op in relative():
        if op[0] not in ("Jump", "JumpIf"): continue
        for field in (0, 2 ** 26 - 1, *(1 << i for i in range(26))):
            distance = (field - 2 ** 26 * (field >> 25)) * 4 - 4  # from the end of the jump
            words = spec.call("words_of", [Con(("Relative", op, distance % 2 ** 32))])
            assert words == [*spec.call("near_words", [op]), 0x14000000 + field] and all(map(covers.given, words))
            assert spec.call("is_near_jump", [distance % 2 ** 32]), distance
        for distance, fits in ((2 ** 27 - 8, True), (2 ** 27 - 4, False), (2 ** 32 - 2 ** 27 - 4, True), (2 ** 32 - 2 ** 27 - 8, False), (2, False)):
            assert spec.call("is_near_jump", [distance]) == fits, distance


def from_list():
    """Every word that `covers.given` takes: those by name, and all that its masks let through."""
    import covers
    out = set(covers.GIVEN)
    def let(base, bits):
        k = bits
        while True:  # through all that have some of these bits
            if covers.given(base | k): out.add(base | k)
            if not k: return
            k = k - 1 & bits
    for top in (0xD2800000, 0x92800000, 0xF2A00000, 0xF2C00000, 0xF2E00000): let(top, 0x1FFFFF)
    for top in (0x91000000, 0xD1000000): let(top, 0x3FFFFF)
    for op in (0x38400000, 0x38000000):
        for size in range(4): let(op | size << 30, 0x1FF3FF)
    for op in (0x3CC00000, 0x3C800000): let(op, 0x1FF3FF)
    return out


def written(v):
    """In AnTT."""
    if isinstance(v, Con):
        if v[0] == "Address": return f"(record {{ base = {v[1][0]}; offset = {whole(v[2])} }})"
        if v[0] == "Imm": return f"(Imm {whole(v[1])})"
        if v[0] in ("Float", "Locked"):  # their first field is an op of `SHARED`
            op = written(v[1]); op = f"({v[0]}Op.{op[1:]}" if op[0] == "(" else f"{v[0]}Op.{op}"
            return "(" + " ".join([v[0], op, *map(written, v[2:])]) + ")"
        return v[0] if len(v) == 1 else "(" + " ".join([v[0], *map(written, v[1:])]) + ")"
    return str(v)


def whole(n): return f"(pos {n})" if n >= 0 else f"(negsuc {-n - 1})"


SHARED = "LockedOp", "FloatOp"  # some of their variants have names that others have too


def types():
    """The enums of src/instruction.rt as types for AnTT, in two modules."""
    source = re.sub(r"//.*", "", open(ARM64 + "/over/compiler/backend/x86/assembler/src/instruction.rt").read())
    kinds = {"u8": "ℕ", "u32": "ℕ", "u64": "ℕ", "i32": "ℤ"}
    one, two, names = "", "", []
    for name, body in re.findall(r"pub enum (\w+) \{(.*?)\n\}", source, re.S):
        text = f"pub data {name} : Type 0 where\n"
        for variant, fields in re.findall(r"^    (\w+)(?:\(([^)]*)\))?(?: = \d+)?,", body, re.M):
            text += f"  {variant} : " + "".join(f"{kinds.get(k, k)} → " for k in fields.split(", ") if k) + name + "\n"
            if name not in SHARED: names.append(variant)
        if name not in SHARED: names.append(name)
        if name in SHARED: two += text + "\n"
        else:
            if name == "Source": one += "pub record Address : Type 0 where\n  pub base : Register\n  pub offset : ℤ\n\n"
            one += text + "\n"
    return one, two, names


def prove_all(antt, lines):
    spec = open(SPEC).read()
    one, two, names = types()
    rounding = one[one.index("pub data Rounding"):].split("\n\n")[0] + "\n\n"; one = one.replace(rounding, "")
    names.append("Address")
    start = "from Prim.Native.Nat use ℕ\nfrom RattleIntegers.Integer use ℤ\n"
    uses = f"from Words.Types use {', '.join(names)}\nfrom Words.Shared use FloatOp, LockedOp\n"
    # The types come from here. Nothing after `words_of` is needed.
    text = re.sub(r"^from Rattle\.\S+ use\s[^\n]*\n(?: +[^\n]*\n)*", "", spec[:spec.index("unfoldable pub code_bytes")], flags=re.M)
    root = os.path.normpath(ARM64 + "/../../.."); lib = os.path.dirname(root) + "/antt/lib"
    with tempfile.TemporaryDirectory() as t:
        os.makedirs(t + "/src")
        shared = start + rounding + two
        one = one.replace("pub data Instruction ", "from Words.Shared use FloatOp, LockedOp\n\npub data Instruction ", 1)
        head, tail = one.split("from Words.Shared use FloatOp, LockedOp\n\n")
        files = {"Shared": shared, "Types": start + "pub from Words.Shared use Rounding, TiesEven, TowardNegative, TowardPositive, TowardZero\nfrom Words.Shared use FloatOp, LockedOp\n\n" + head + tail,
                 "Encoding": text.replace("from Prim", uses + "from Prim", 1),
                 "Lib": f"mod Encoding\nmod Shared\nmod Types\n\nfrom Words.Encoding use relative_words, words_of\n{uses}from Prim.Native.Nat use ℕ\nfrom RattleIntegers.Integer use negsuc, pos\nfrom std.List use [], ◌∷◌\nfrom std.Path use refl, ◌≡◌\n\n"
                        + "".join(f"case{i} : {line}\ncase{i} = refl\n\n" for i, line in enumerate(lines))}
        for name, content in files.items(): open(f"{t}/src/{name}.antt", "w").write(content)
        mounts = {"std": lib, "native": lib + "/native", "RattleIntegers": root + "/logic/semantics/integers", "RattleLemmas": root + "/compiler/lemmas"}
        json.dump({"name": "Words", "mounts": mounts, "native-extensions": ["nat"]}, open(t + "/antt-project.json", "w"))
        r = subprocess.run([antt, "check", "-j", "1", t + "/src"], capture_output=True, text=True)
    if r.returncode: sys.exit("AnTT disagrees or can't read it:\n" + (r.stdout + r.stderr)[:4000])


def in_antt(spec, antt, count):
    """Has AnTT work out the words of the same instructions, so that this reader isn't what has to be believed."""
    random.seed(1)
    near = [*range(-300, 300), 2 ** 31 - 1, -2 ** 31, 239, 240, 255, 256, -256, -257]
    some = lambda: random.choice([random.choice(near), random.randrange(-2 ** 31, 2 ** 31)])
    pool = []
    while len(pool) < count:
        few = random.sample(REGISTERS, 2); pool += random.sample(list(with_constants([some()], few)), 20)
        pool += random.sample(list(with_offsets([random.choice(near)], few)), 20)
    lines = [f"words_of {written(i)} ≡ [ {', '.join(map(str, spec.words(i)))} ]" for i in [*plain(), *pool[:count]]]
    lines += [f"relative_words {written(op)} ≡ [ {', '.join(map(str, spec.call('relative_words', [op])))} ]" for op in relative()]
    for op in relative():
        for distance in (0, 4, 2 ** 27 - 8, 2 ** 32 - 4, 2 ** 32 - 2 ** 27 - 4):
            i = Con(("Relative", op, distance)); lines.append(f"words_of {written(i)} ≡ [ {', '.join(map(str, spec.words(i)))} ]")
    prove_all(antt, lines)
    print(f"AnTT works out the same words for {len(lines):,} instructions, {count:,} of them with a constant or an offset")


def main():
    spec = Spec()
    ours, listed = from_spec(spec), from_list()
    print(f"{len(ours):,} words by {os.path.relpath(SPEC, ARM64)}, {len(listed):,} by covers.py")
    for what, words in (("only by the specification", ours - listed), ("only by covers.py", listed - ours)):
        print(f"{what}: {len(words)}", *(f"{w:08x}" for w in sorted(words)[:40]))
    if ours != listed: sys.exit(1)
    near_jumps(spec)
    if "--antt" in sys.argv:
        rest = sys.argv[sys.argv.index("--antt") + 1:]
        in_antt(spec, rest[0], int(rest[1]) if len(rest) > 1 else 2000)


if __name__ == "__main__": main()
