# SPDX-License-Identifier: Apache-2.0
"""Prints one function's MIR from the file that `rattle mir` writes. A viewing aid, outside what is checked.

The layout is `compiler/mir/src/pack.rt`'s: a tag byte for each enum, in the order of declaration, and then the fields.
If the types there change, decoding stops at an unknown tag or doesn't end where the item ends, and nothing is printed.
"""

import re


class Unreadable(Exception):
    pass


class Reader:
    def __init__(self, data):
        self.data, self.at = data, 0

    def take(self, n):
        if self.at + n > len(self.data):
            raise Unreadable("the item ends too soon")
        self.at += n
        return self.data[self.at - n:self.at]

    def byte(self):
        return self.take(1)[0]

    def u32(self):
        first = self.byte()
        return first if first < 255 else int.from_bytes(self.take(4), "little")

    def u64(self):
        return int.from_bytes(self.take(8), "little")

    def u128(self):
        tag = self.byte()
        if tag == 0:
            return self.u32()
        if tag == 1:
            return self.u64()
        if tag == 2:
            return self.u64() + (self.u64() << 64)
        raise Unreadable("unknown number")

    def counted(self):
        return self.take(int.from_bytes(self.take(4), "little"))

    def list(self, item):
        count = self.u32()
        if not count:
            return []
        inner = Reader(self.counted())
        out = [item(inner) for _ in range(count - 1)]
        if inner.at != len(inner.data):
            raise Unreadable("a list has bytes left")
        return out


def enum(*variants):
    """A reader of an enum: each variant is a name, or a name with the readers of its fields."""
    rows = [(v, ()) if isinstance(v, str) else (v[0], v[1:]) for v in variants]

    def read(r):
        tag = r.byte()
        if tag >= len(rows):
            raise Unreadable(f"unknown tag {tag}")
        name, fields = rows[tag]
        return (name, *[f(r) for f in fields])
    return read


def listed(item):
    return lambda r: r.list(item)


u32, u64, u128, item_id = Reader.u32, Reader.u64, Reader.u128, Reader.u64


def option(item):
    def read(r):
        tag = r.byte()
        if tag > 1:
            raise Unreadable("unknown option")
        return item(r) if tag else None
    return read


int_ty = enum(*"U8 U16 U32 U64 U128 I8 I16 I32 I64 I128".split())
float_format = enum("Binary32", "Binary64")
ty = enum("Unit", "Bool", "Usize", "Isize", "RawPointer", "NonNull", ("Int", int_ty), ("Float", float_format),
          ("MaybeNan", float_format), ("Term", u32))
term = enum(("Type", ty), ("FixedArray", ty, u64), ("FixedSimd", ty, u32), ("MaybeUninit", ty),
            ("Named", item_id, listed(u32)), ("Const", u64), ("Array", u32, u32), ("Simd", u32, u32),
            ("Impl", item_id, listed(u32)), ("Part", u32, u32), ("Apply", u32, listed(u32)))
operand = enum(("Copy", u32), ("Constant", ty, u64), ("WideConstant", ty, u128))
projection = enum(("Field", u32, u32), ("Element", operand), ("Further", operand), "Unaligned")


def place(r):
    return ("Place", operand(r), ty(r), r.list(projection))


mode = enum("Strict", "Wrapping", "Saturating", "AnyNan")
rounding = enum("TowardZero", "TowardNegative", "TowardPositive", "TiesAway", "TiesEven")
unary = enum(("Neg",), ("Not",), ("Abs", mode), "LeadingZeros", "TrailingZeros", "CountOnes", "SwapBytes",
             "ReverseBits", "IsNan", "Canonical", ("Sqrt", mode), ("ToWhole", mode, rounding))
binary = enum(*[(n, mode) for n in "Add Sub Mul Div Rem Min Max Minimum Maximum".split()], "CopySign", "BitAnd",
              "BitOr", "BitXor", "BitNand", ("Shl", mode), ("Shr", mode), "RotateLeft", "RotateRight", "BitDeposit",
              "BitExtract", "CarrylessMul", "Eq", "Ne", "Lt", "Le", "Gt", "Ge", "ThreeWay")
wide = enum("OverflowingAdd", "OverflowingSub", "OverflowingMul", "WideningMul", "WideningCarrylessMul")
ordering = enum("AcquireRelease", "SeqCst")
intrinsic = enum(("Wide", wide, ty), "FunnelShl", "FunnelShr", ("Select", ty), ("Repeat", ty), ("BlackBox", ty),
                 ("Transmute", ty, ty), "Prefetch", "SpinLoop", "Offset", "Distance", "Addr", "WithAddr",
                 "ExposeProvenance", "WithExposedProvenance", "MapPages", "UnmapPages", ("AtomicLoad", ordering, ty),
                 ("AtomicStore", ordering, ty), ("Swap", ordering, ty), ("CompareExchange", ordering, ty),
                 ("Fetch", binary, ordering, ty), "Fence", "Spawn", "Wait", "Wake",
                 ("SystemCall", lambda r: r.counted().decode(errors="replace")), "RemapPages")
generic_arg = enum(("Known", u32), ("FromTable", operand), ("TablePart", operand, u32))
function_ref = enum(("Function", item_id, listed(generic_arg)), ("Method", generic_arg, item_id, u32, listed(generic_arg)),
                    ("Indirect", operand), ("IndirectC", operand))
casts = [(n, ty, ty, operand) for n in ("Cast", "TruncatingCast", "SaturatingCast", "BitCast")]
rvalue = enum(("Operand", operand), ("Unary", unary, ty, operand), ("Binary", binary, ty, operand, operand),
              ("MulAdd", mode, ty, operand, operand, operand), *casts, ("RoundingCast", mode, ty, ty, operand),
              ("ChooseBits", float_format, operand), ("Construct", ty, u32, listed(operand)),
              ("Extract", operand, u32, u32), ("VariantOf", operand), ("Load", place), ("AddressOf", place),
              ("VariantAt", place), ("SizeOf", ty), ("AlignOf", ty), ("SizeFrom", generic_arg),
              ("AlignFrom", generic_arg), ("ConstValue", u32), ("IsSame", generic_arg, generic_arg),
              ("FunctionPointer", function_ref), ("CFunctionPointer", item_id), ("TablePointer", u32),
              ("StaticPointer", item_id), ("ThreadLocalPointer", item_id), ("Intrinsic", intrinsic, listed(operand)))
mask = enum(*[(n, operand) for n in ("TrueLanes", "TopBits", "SetBits", "FirstLanes")])
vector_op = enum(("EachLane", rvalue), ("AllOnesIf", rvalue), "LaneIndices", ("Select", mask, operand, operand),
                 ("Fold", binary, operand, operand), ("GetLane", operand, operand),
                 ("SetLane", operand, operand, operand), ("Shuffle", operand, operand, listed(u32)),
                 ("ShuffleBy", operand, operand, operand), ("Swizzle", option(u32), operand, operand),
                 ("ToBools", mask), ("ToBitmask", operand), ("FromArray", operand), ("ToArray", operand),
                 ("Reinterpret", operand), ("MaskedLoad", mask, operand, operand), ("Gather", mask, operand, operand),
                 ("MaskedStore", mask, operand, operand), ("Scatter", mask, operand, operand),
                 ("Sha256Rounds", operand, operand), ("Sha256Schedule", operand))
bulk_op = enum("CopyBytes", "CopyNonoverlapping", "FillBytes", "CompareBytes")
abort = enum("UserAbort", "StackOverflow", "HeapOverflow", "TypeOverflow", "TableOverflow")


def body(r):
    return r.list(statement)


def arm(r):
    return (r.list(u128), body(r))


statement = enum(("Assign", u32, rvalue), ("Store", place, operand), ("Vector", u32, vector_op),
                 ("Bulk", u32, bulk_op, listed(operand)), ("Call", u32, function_ref, listed(operand)),
                 ("ReadConstant", u32, generic_arg, item_id, u32), ("WithStorage", u32, ty, body),
                 ("WithWitness", operand, item_id, listed(term), listed(ty), body), ("Cond", operand, body, body),
                 ("Switch", operand, listed(arm), body), ("Block", body), ("Loop", body), ("Exit", u32),
                 ("Return", operand), ("Label", u32), ("Abort", abort), "Unreachable")
entry = enum("Start", ("Resume", place, u32, u32))


def function(data):
    r = Reader(data)
    out = {"parameter_count": r.u32(), "terms": r.list(term), "parameters": r.list(ty), "result": ty(r),
           "variables": r.list(ty), "entry": entry(r), "body": body(r)}
    if r.at != len(data):
        raise Unreadable(f"{len(data) - r.at} bytes are left over")
    return out


def items(data, name):
    """(id, bytes) of each place in the file that looks like an item of this name."""
    encoded = name.encode()
    if len(encoded) >= 128:
        return
    key, at = bytes([len(encoded)]) + encoded, 8
    while True:
        at = data.find(key, at)
        if at < 0:
            return
        start = at + len(key) + 4
        size = int.from_bytes(data[start - 4:start], "little")
        if start + size <= len(data):
            yield int.from_bytes(data[at - 8:at], "little"), data[start:start + size]
        at += 1


def find(data, name):
    """(id, decoded function). Raises Unreadable if no place with this name decodes exactly."""
    why = "the file has no item of this name"
    for number, raw in items(data, name):
        try:
            return number, function(raw)
        except (Unreadable, IndexError, RecursionError) as error:
            why = f"this can't read it as a function ({error}): it may be a type, a table or a type's constructor"
    raise Unreadable(why)


class Names:
    """The names of items, where the file has them: an id, a length byte and the name."""

    def __init__(self, data):
        self.data, self.found = data, {}

    def get(self, number, default):
        if number not in self.found:
            self.found[number] = self.search(number)
        return self.found[number] or default

    def search(self, number):
        key, at = number.to_bytes(8, "little"), 0
        while True:
            at = self.data.find(key, at)
            if at < 0:
                return None
            start = at + 9
            if start <= len(self.data):
                name = self.data[start:start + self.data[at + 8]]
                if len(name) == self.data[at + 8] and re.fullmatch(rb"\w+::[\w:\-<>]+", name):
                    return name.decode()
            at += 1


class Printer:
    def __init__(self, f, names):
        self.f, self.names, self.lines = f, names, []

    def item(self, number):
        return self.names.get(number, f"item#{number:016x}")

    def ty(self, t):
        if t[0] == "Int":
            return t[1][0].lower()
        if t[0] in ("Float", "MaybeNan"):
            name = "f32" if t[1][0] == "Binary32" else "f64"
            return name if t[0] == "Float" else f"MaybeNan<{name}>"
        if t[0] == "Term":
            return self.term(t[1])
        return {"Unit": "()", "Bool": "bool", "Usize": "usize", "Isize": "isize", "RawPointer": "*raw",
                "NonNull": "NonNull"}[t[0]]

    def term(self, i, depth=0):
        first = i - self.f["parameter_count"]
        if first < 0 or first >= len(self.f["terms"]) or depth > 8:
            return f"T{i}"
        t = self.f["terms"][first]
        inner = lambda j: self.term(j, depth + 1)
        if t[0] == "Type":
            return self.ty(t[1])
        if t[0] == "FixedArray":
            return f"[{self.ty(t[1])}; {t[2]}]"
        if t[0] in ("Named", "Impl"):
            args = ", ".join(map(inner, t[2]))
            return self.item(t[1]) + (f"<{args}>" if args else "")
        if t[0] == "Array":
            return f"[{inner(t[1])}; {inner(t[2])}]"
        if t[0] == "Const":
            return str(t[1])
        return f"{t[0]}({', '.join(map(str, t[1:]))})"

    def operand(self, o):
        if o[0] == "Copy":
            return f"_{o[1]}"
        kind, bits = o[1], o[2]
        name = self.ty(kind)
        if kind[0] == "Bool":
            return "true" if bits else "false"
        if kind[0] == "Unit":
            return "()"
        if kind[0] == "Int" and name.startswith("i") and bits >> (int(name[1:]) - 1):
            bits -= 1 << int(name[1:])
        return f"{bits}{name}" if kind[0] == "Int" else f"{bits}:{name}"

    def operands(self, values):
        return ", ".join(map(self.operand, values))

    def place(self, p):
        text = f"*({self.operand(p[1])} as {self.ty(p[2])})"
        for step in p[3]:
            if step[0] == "Field":
                text += f".{step[1]}.{step[2]}"
            elif step[0] == "Element":
                text += f"[{self.operand(step[1])}]"
            elif step[0] == "Further":
                text += f".add({self.operand(step[1])})"
            else:
                text += ".unaligned"
        return text

    def operator(self, op):
        """`Add(Strict)` is Add, and `Add(Wrapping)` is Add.wrapping."""
        return op[0] + "".join("." + m[0].lower() for m in op[1:] if m[0] != "Strict")

    def generics(self, args):
        out = [self.term(a[1]) if a[0] == "Known" else f"table {self.operand(a[1])}" for a in args]
        return f"::<{', '.join(out)}>" if out else ""

    def callee(self, f):
        if f[0] == "Function":
            return self.item(f[1]) + self.generics(f[2])
        if f[0] == "Method":
            return f"method {f[3]} of {self.item(f[2])}" + self.generics(f[4])
        return f"(*{self.operand(f[1])})"

    def rvalue(self, v):
        kind, rest = v[0], v[1:]
        if kind == "Operand":
            return self.operand(rest[0])
        if kind == "Unary":
            return f"{self.operator(rest[0])}({self.operand(rest[2])})"
        if kind == "Binary":
            return f"{self.operator(rest[0])}({self.operand(rest[2])}, {self.operand(rest[3])})"
        if kind.endswith("Cast") and kind != "RoundingCast":
            return f"{kind}({self.operand(rest[2])}: {self.ty(rest[0])} -> {self.ty(rest[1])})"
        if kind in ("Load", "VariantAt"):
            return f"{kind} {self.place(rest[0])}"
        if kind == "AddressOf":
            return f"&{self.place(rest[0])}"
        if kind == "Construct":
            return f"{self.ty(rest[0])}::variant{rest[1]}({self.operands(rest[2])})"
        if kind == "Extract":
            return f"{self.operand(rest[0])}.{rest[1]}.{rest[2]}"
        if kind in ("SizeOf", "AlignOf"):
            return f"{kind}({self.ty(rest[0])})"
        if kind == "FunctionPointer":
            return f"fn {self.callee(rest[0])}"
        if kind == "Intrinsic":
            return f"{rest[0][0]}({self.operands(rest[1])})"
        return f"{kind}{self.raw(rest)}"

    def raw(self, value):
        """What has no form of its own here."""
        if isinstance(value, tuple):
            if value and value[0] in ("Copy", "Constant", "WideConstant"):
                return self.operand(value)
            if value and isinstance(value[0], str):
                return value[0] + (self.raw(list(value[1:])) if len(value) > 1 else "")
        if isinstance(value, (list, tuple)):
            return "(" + ", ".join(map(self.raw, value)) + ")"
        return str(value)

    def body(self, statements, depth):
        for s in statements:
            self.statement(s, depth)

    def line(self, depth, text):
        self.lines.append("    " * depth + text)

    def block(self, depth, head, statements):
        self.line(depth, head + " {")
        self.body(statements, depth + 1)
        self.line(depth, "}")

    def statement(self, s, d):
        kind, rest = s[0], s[1:]
        if kind == "Assign":
            self.line(d, f"_{rest[0]} = {self.rvalue(rest[1])}")
        elif kind == "Store":
            self.line(d, f"{self.place(rest[0])} = {self.operand(rest[1])}")
        elif kind == "Call":
            self.line(d, f"_{rest[0]} = call {self.callee(rest[1])}({self.operands(rest[2])})")
        elif kind == "Cond":
            self.block(d, f"if {self.operand(rest[0])}", rest[1])
            if rest[2]:
                self.lines[-1] += " else {"
                self.body(rest[2], d + 1)
                self.line(d, "}")
        elif kind == "Switch":
            self.line(d, f"switch {self.operand(rest[0])} {{")
            for keys, inner in rest[1]:
                self.block(d + 1, " | ".join(map(str, keys)) + " =>", inner)
            self.block(d + 1, "_ =>", rest[2])
            self.line(d, "}")
        elif kind in ("Block", "Loop"):
            self.block(d, kind.lower(), rest[0])
        elif kind == "WithStorage":
            self.block(d, f"with storage _{rest[0]}: {self.ty(rest[1])}", rest[2])
        elif kind == "WithWitness":
            self.block(d, f"with witness {self.operand(rest[0])} of {self.item(rest[1])}", rest[4])
        elif kind == "Return":
            self.line(d, f"return {self.operand(rest[0])}")
        elif kind == "Abort":
            self.line(d, f"abort {rest[0][0]}")
        elif kind == "Vector":
            self.line(d, f"_{rest[0]} = vector {self.raw(rest[1])}")
        elif kind == "Bulk":
            self.line(d, f"_{rest[0]} = {rest[1][0]}({self.operands(rest[2])})")
        else:
            self.line(d, kind.lower() + "".join(" " + self.raw(x) for x in rest))


def show(name, f, names):
    p = Printer(f, names)
    parameters = ", ".join(f"_{i}: {p.ty(t)}" for i, t in enumerate(f["parameters"]))
    p.line(0, f"fn {name}({parameters}) -> {p.ty(f['result'])} {{")
    for i, t in enumerate(f["variables"], len(f["parameters"])):
        p.line(1, f"let _{i}: {p.ty(t)}")
    p.body(f["body"], 1)
    p.line(0, "}")
    return "\n".join(p.lines)
