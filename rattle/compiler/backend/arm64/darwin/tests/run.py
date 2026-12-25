#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""run.py: makes a small program by `Writing.antt`, and runs it on this Mac.

    ANTT=... run.py [--keep FILE]

`antt nf` computes the headers, the table and the names. The code calls `_exit` or `write` by way of the table, so
it only works if macOS puts the segments and the pointers where the model says. The signature is made here: it's the
one part that the model leaves open. The last runs are of files with one thing wrong."""
import hashlib, os, re, resource, shutil, struct, subprocess, sys, tempfile
sys.dont_write_bytecode = True
import project
PAGE = 16384
LOCALS = 3 * PAGE  # the first thread local, from the code

LIMIT = 450_000_000 * 1024  # of addresses for each program. macOS refuses less than about 436,000,000 KiB.

def limited(): resource.setrlimit(resource.RLIMIT_AS, (LIMIT, LIMIT))

def signature(data, name=b"small"):
    """From roscopeco/rattle da0d20e22, `macho.rt`: a directory with a hash of each 4 KiB."""
    pieces = [data[i:i + 4096] for i in range(0, len(data), 4096)]; hashes = 88 + len(name) + 1
    whole = 20 + hashes + 32 * len(pieces)
    out = struct.pack(">5I", 0xFADE0CC0, whole, 1, 0, 20)
    out += struct.pack(">9I", 0xFADE0C02, whole - 20, 0x20400, 0x20002, hashes, 88, 0, len(pieces), len(data))
    out += bytes([32, 2, 0, 12]) + bytes(16) + struct.pack(">4Q", 0, 0, PAGE, 1) + name + b"\0"
    return out + b"".join(hashlib.sha256(p).digest() for p in pieces)

def normal(text, names, copies):
    """What these lists of numbers are, by AnTT."""
    with tempfile.TemporaryDirectory() as at:
        module = project.lay(at, "Small", text, *copies); out = []
        for name in names:
            good, said = project.normal(module, name)
            if not good: sys.exit(said)
            out.append([int(n) for n in re.findall(r"\b\d+\b", said)])
        return out

def start_words(settings, table, room, main, entries=0):
    """The start code of `lemmas/Words.antt`. Each place counts from the code's first byte. The list of pointers is what the
    page before the code begins with."""
    first, end, base = (n % 2**32 for n in (-PAGE - 20, -PAGE + 24 * entries - 44, -2 * PAGE - 68))
    return normal(f"""from Prim.Native.Nat use ℕ
from Rattle.arm64_darwin.specs.Lemmas.Words use all_tables, enter_words, fill_words, start_words
from std.List use List

there : List ℕ
there = fill_words {first} {end} {base}
    (start_words all_tables {settings - 120} (enter_words {table - 164} {room - 188} {LOCALS - 232} {main - 264}))
""", ["there"], project.WORDS)[0]

SIZE, RESERVE = 2**23, 4112  # the stack that `main` gets, and how far from its end the limit is
BOUNDS = 3 * PAGE + 8192  # where the start says what the program is given, from the code

def open_words(settings, table, main):
    """Any program's start, from `lemmas/Words.antt`. Its list of pointers is empty."""
    inputs = 108  # The words that look at what the program is given come first.
    first, end, base = (n % 2**32 for n in (-PAGE - 20 - inputs, -PAGE - 44 - inputs, -2 * PAGE - 68 - inputs))
    return normal(f"""from Prim.Native.Nat use ℕ
from Rattle.arm64_darwin.specs.Lemmas.Words use all_tables, fill_words, input_words, open_words, start_words
from std.List use List

there : List ℕ
there = input_words {BOUNDS - 84} (fill_words {first} {end} {base}
    (start_words all_tables {settings - 120 - inputs} (open_words {table - 160 - inputs} {main - 292 - inputs} {SIZE} {RESERVE})))
""", ["there"], project.WORDS)[0]

def opened():
    """Trials of any program's start. `main` is 444 bytes after the start's first byte."""
    table, begin = 8 * PAGE, 444
    start = open_words(3 * PAGE, table, begin)
    if len(start) != 108: sys.exit(f"the start has {len(start)} words")
    back = [0xF8408490, 0xD65F0200]  # LDR X16, [X4], #8; RET X16
    def file(main, changes=()):
        code = list(start)
        for i, old, new in changes:
            if code[i] != old: sys.exit(f"word {i} is {code[i]:x}")
            code[i] = new
        return words(*code, 0, 0, 0, *main)
    # C keeps X19 to X28: raise(SIGPIPE) between, and then 42.
    pipe = [0xAA0403F5, 0xAA0C03F6, 0xAA0D03F7, adr(16, table - begin - 12), 0xF9400A10, 0xD28001A0, 0xD63F0200,
            0xAA1503E4, 0xAA1603EC, 0xAA1703ED, 0xD2800540, *back]
    # It writes to each word from X4 down to X15, and gives 44.
    deep = [0xAA0403E9, 0xF81F8D3F, 0xEB0F013F, 0x54FFFFC8, 0xD2800580, *back]
    # (SP - X4 is 65544) + 2 * (X4 + 8 - X15 is the size - the reserve) + 4 * (X14 is 0) + 8 * (X12 is SP)
    given = [0x910003E9, 0xCB04012A, 0xD280010B, 0xF2A0002B, 0xEB0B015F, 0x9A9F17E0,
             0x9100208A, 0xCB0F014A, 0xD29DFE0B, 0xF2A00FEB, 0xEB0B015F, 0x9A9F17EB, 0x8B0B0400,
             0xF10001DF, 0x9A9F17EB, 0x8B0B0800, 0xEB09019F, 0x9A9F17EB, 0x8B0B0C00, *back]
    signal, less = 62 + 8, 62 + 18
    full = {str(i): "x" * 1000 for i in range(1000)}
    # What the start code found: the variables' bytes + twice the lists' + the first byte of a variable and of an argument.
    found = [adr(9, BOUNDS - begin), 0xF940052A, 0xF940092B, 0xCB0A0160, 0xF9400D21, 0xF9401522, 0xCB010042, 0x8B020400,
             0x3940014A, 0x8B0A0000, 0xF940012B, 0x3940016B, 0x8B0B0000, *back]
    def sum_of(arguments, variables):
        return (sum(len(f"{k}={v}") + 1 for k, v in variables.items()) + 16 * (1 + len(arguments) + len(variables) + 2)
                + ord(next(iter(variables))[0]) + ord("/")) % 256
    many = ["", "b" * 5000, "", *map(str, range(2000)), ""]
    lists = [("start, one variable", [], {"A": "1"}), ("start, two arguments", ["", "xyz"], {"B": ""}), ("start, many of both", many, full)]
    return [*[(name, file(found), variables, sum_of(arguments, variables), arguments) for name, arguments, variables in lists],
            ("start, main", file([0xD2800540, *back]), None, 42), ("start, SIGPIPE", file(pipe), None, 42),
            ("start, all the stack", file(deep), None, 44), ("start, all the stack below a full environment", file(deep), full, 44),
            ("start, what main is given", file(given), None, 15),
            ("start, another signal ignored", file(pipe, [(signal, 0xD28001A0, 0xD28001C0)]), None, -13),
            ("start, a signal that can't be ignored", file(pipe, [(signal, 0xD28001A0, 0xD2800120)]), None, -5),
            ("start, a stack that isn't above", file(pipe, [(less, 0xCB140091, 0xCB040291)]), None, -5)]

def computed(imports, code, plan):
    """The three parts of the file."""
    names = ", ".join("[ " + ", ".join(map(str, n.encode())) + " ]" for n in imports)
    text = f"""from Rattle.arm64_darwin.specs.Writing use Plan, headers_of, links_of, longs, table_words
from Rattle.base.specs.Text use Bytes
from std.List use [], ◌∷◌

abbrev plan : Plan
plan = record {{ {' '.join(f'{k} = {v};' for k, v in plan.items())} imports = [ {names} ]; }}

headers : Bytes
headers = headers_of plan

links : Bytes
links = links_of plan

table : Bytes
table = longs (table_words 0 plan.imports)
"""
    return [bytes(part) for part in normal(text, ("headers", "links", "table"), project.WRITING)]

def make(at, name, code, imports, changes=(), end=6 * PAGE):
    text, variables, zeros = 2 * PAGE, 3 * PAGE, 4 * PAGE
    plan = dict(text=text, variables=variables, zeros=zeros, end=end, entry=text, signature=0, signature_size=0, links_size=PAGE)
    links = len(computed(imports, code, plan)[1])
    plan["signature"] = zeros + PAGE + (links + 15) // 16 * 16
    plan["signature_size"] = len(signature(bytes(plan["signature"])))
    headers, links, table = computed(imports, code, plan)
    data = bytearray(plan["signature"])
    for where, part in ((0, headers), (text, code), (variables, b"variable"), (zeros, table), (zeros + PAGE, links)):
        data[where:where + len(part)] = part
    for where, part in changes: data[where:where + len(part)] = part
    data += signature(bytes(data)); path = f"{at}/{name}"; open(path, "wb").write(data); os.chmod(path, 0o755)
    return path

def words(*all): return struct.pack(f"<{len(all)}I", *all)
def adr(d, distance): return 0x10000000 | (distance & 3) << 29 | (distance >> 2 & 0x7FFFF) << 5 | d

def main():
    table = 4 * PAGE  # from the code
    leave = words(adr(16, table), 0xF9400210, 0xD2800540, 0xD61F0200)  # ADR X16; LDR X16, [X16]; MOV X0, #42; BR X16
    say = words(adr(16, table), 0xF9400610, adr(1, PAGE - 8), 0xD2800020, 0xD2800102, 0xD63F0200,  # write(1, variables, 8)
                0xAA0003F3, adr(16, table - 28), 0xF9400210, adr(9, 3 * PAGE - 36), 0xF9400129, 0x8B090260, 0xD61F0200)
    # The last part: _exit(the count + a word past the file's bytes, which has to be 0).
    # `main` by the compiler's convention: X4 has the address to return to, and the result goes in X0. The room is the
    # first of the zeros, 4 pages after the code, and there the files with a `main` have 6 more pages of them.
    room, settings, begin = 4 * PAGE, 3 * PAGE, 272
    def started(main, entries=0): return words(*start_words(settings, 8 * PAGE, room, begin, entries), *main)
    back = [0xF8408490, 0xD65F0200]  # LDR X16, [X4], #8; RET X16
    plain = started([0xD2800540, *back])  # MOV X0, #42
    # It uses its stack down to the limit in X15, fills the registers that it needn't keep, and gives 300 % 256.
    busy = started([0xAA0403E9, 0xF81F8D3F, 0xEB0F013F, 0x54FFFFC8, *[0xAA3F03E0 | r for r in (1, 2, 6, 7, 8, 10, 11, 17)], 0xD2802580, *back])
    # X15 - the room is 4112, X4 % 16 is 8, and X14 + the address of the first local is the room + 61440.
    given = started([adr(9, room - begin), 0xCB0901E0, 0xD344FC00, 0x92400C8A, 0x8B0A0000, adr(11, LOCALS - begin - 20),
                     0x8B0B01CB, 0xCB09016B, 0xD34CFD6B, 0x8B0B0000, *back])
    # The settings that the start code wrote: the first word - its address, and the second / 2^28.
    told = started([adr(9, settings - begin), 0xF9400120, 0xCB090000, 0xF9400521, 0xD35CFC21, 0x8B010000, *back])
    # Two constants with pointers, 256 bytes into the variables: to the code after `main`, and to the first variable. `main`
    # goes where the first says, and that code gives the byte that the second points to, a `v`.
    spot = 3 * PAGE + 256
    points = started([adr(9, PAGE + 256 - begin), 0xF9400129, 0xD61F0120,
                      adr(9, PAGE + 264 - begin - 12), 0xF9400129, 0xF9400120, *back], 2)
    listed = struct.pack("<6Q", spot, 8, 2 * PAGE + begin + 12, spot + 8, 8, 3 * PAGE)
    above = words(0x910003E9, 0x910083EA, 0xCB090140, 0x9100019F & ~0x3E0 | 9 << 5, adr(16, table - 16), 0xF9400210, 0xD61F0200)  # SP + 32 - SP
    bad = 0
    with tempfile.TemporaryDirectory() as at:
        cases = [("leave", leave, ["__exit"], (), (42, b"")), ("say", say, ["__exit", "_write"], (), (8, b"variable")),
                 ("the stack pointer", above, ["__exit"], (), (32, b"")),
                 ("main", plain, ["__exit"], (), (42, b"")), ("a busy main", busy, ["__exit"], (), (44, b"")),
                 ("what main is given", given, ["__exit"], (), ((257 + 8 + 15) % 256, b"")), ("what main is told", told, ["__exit"], (), (129, b"")),
                 ("pointers for main", points, ["__exit"], [(PAGE, listed)], (118, b"")),
                 ("changed code", leave, ["__exit"], [(2 * PAGE + 8, words(0xD2800560))], (43, b"")),
                 ("unknown function", leave, ["__exiu"], (), None), ("no pointers", leave, ["__exit"], [(4 * PAGE, bytes(8))], None)]
        for name, code, imports, changes, want in cases:
            path = make(at, name.replace(" ", "_"), code, imports, changes, 10 * PAGE if "main" in name else 6 * PAGE)
            r = subprocess.run([path], capture_output=True, timeout=20, preexec_fn=limited); got = (r.returncode, r.stdout)
            ok = got == want if want else r.returncode < 0
            print(f"{'as expected' if ok else 'WRONG'}: {name}: exit {r.returncode}, output {r.stdout!r}"); bad += not ok
            if not ok: print(r.stderr.decode()[:800])
            if name == "say" and sys.argv[1:2] == ["--keep"]: shutil.copy(path, sys.argv[2])
        for name, code, environment, want, *arguments in opened():
            path = make(at, "opened", code, ["__exit", "_sigaction", "_raise"], (), 10 * PAGE)
            r = subprocess.run([path, *(arguments or [[]])[0]], capture_output=True, timeout=20, preexec_fn=limited, env=environment)
            print(f"{'as expected' if r.returncode == want else 'WRONG'}: {name}: exit {r.returncode}"); bad += r.returncode != want
            os.remove(path)
    sys.exit(bad != 0)

if __name__ == "__main__": main()
