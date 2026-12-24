#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""opcodes.py [--wrong] EXECUTABLE...: `specs/Opcodes.antt` against Apple's `dyld_info`.

    ANTT=... opcodes.py FILE...

The files are executables that `macho`'s `write` linked: tests/rattle-mac/macho_link.py leaves its own in the folder that it's
given, each with the name `ours`. `antt nf` computes the pointers that the model reads from a file's bytes. They have to be those
that `dyld_info -fixups` prints, in the same order: the address, the kind, and the target, or the library, the symbol and the addend.

Then the smallest file with both kinds gets other lists of opcodes. Some are right, and are compared with `dyld_info` too. The model has to
refuse the others (`refused`).

--wrong instead gives an opcode of the model another meaning (WRONG). Each has to be seen as a difference to `dyld_info`, or as a list
of `refused` that's taken."""
import os, re, struct, subprocess, sys, tempfile
sys.dont_write_bytecode = True
import compare, project

OPCODES = ("arm64_darwin", "specs/Opcodes", f"{project.darwin}/specs/Opcodes.antt")
PLAIN = [0, 1, 2, 3, 4, 5, 6, 8, 0xe]  # `are_plain` in MachO.antt
HEAD = """from Rattle.arm64_darwin.specs.MachO use Fixup, Segment, commands, only_one, segments_at, with_kind
from Rattle.arm64_darwin.specs.Opcodes use opcodes_at
from RattleLanguage.Options use ◌>>=◌
from native.List use drop
from std.Option use some
"""

def segments_of(data):
    """Without the first, which is `__PAGEZERO`: the eight fields of a `Segment`, and the types of the sections."""
    out = []; at = 32
    for _ in range(struct.unpack_from("<I", data, 16)[0]):
        kind, size = struct.unpack_from("<2I", data, at)
        if kind == 0x19:
            fields = struct.unpack_from("<4Q4I", data, at + 24)
            out.append((fields, [(data[s:s + 16].rstrip(b"\0").decode(), data[s + 64]) for s in range(at + 72, at + 72 + 80 * fields[6], 80)]))
        at += size
    return out[1:]

def module(files):
    """`NAME` is the pointers. `parse` finds the command in the same way, but it refuses some types of sections, so for that the
    segments come from this script. `NAME_parsed` is the segments that the model finds."""
    text = HEAD + compare.module(files); names = "address size offset stored most first sections flags".split()
    for name, path in files:
        rows = ",\n    ".join("record { " + "; ".join(f"{n} = {v}" for n, v in zip(names, fields)) + " }" for fields, _ in segments_of(open(path, "rb").read()))
        old = f"{name} : Option MachO\n{name} = parse ("; assert text.count(old) == 1
        start = text.index(old); end = text.index("\n", start + len(old) + 1); file = text[start + len(old):end].strip().removesuffix(")")
        text = text[:start] + f"""{name}_file : File
{name}_file = {file}

abbrev {name}_segments : List Segment
{name}_segments = [
    {rows} ]

abbrev {name} : Option (List Fixup)
{name} = do
  let word = number 4 {name}_file.byte
  all ← commands {name}_file (word 16) 32 (32 + word 20)
  c ← only_one {name}_file (with_kind {name}_file 0x80000022 all) 48
  opcodes_at {name}_file c {name}_segments

abbrev {name}_parsed : Option (List Segment)
{name}_parsed = do
  let word = number 4 {name}_file.byte
  all ← commands {name}_file (word 16) 32 (32 + word 20)
  listed ← segments_at {name}_file (with_kind {name}_file 0x19 all)
  some (drop 1 listed)""" + text[end:]
    return text.replace("File, MachO, parse", "File, number")

def expected(path):
    """From `dyld_info`: the pointers, or None if there's a weak import, which the model has to refuse."""
    out = compare.run("xcrun", "dyld_info", "-fixups", path); base = 1 << 32; fixups = []
    for line in out.splitlines():
        m = re.match(r"\s+(\S+)\s+(\S+)\s+(0x[0-9A-F]+)\s+(\S+)\s+(\S+)(.*)$", line)
        if not m: continue
        place, kind, target, more = int(m[3], 16) - base, m[4], m[5], m[6].strip()
        if kind == "rebase" and not more: fixups.append(("rebases", place, int(target, 16) - base, 0))
        elif kind == "bind" and more == "[weak-import]": return None
        elif kind == "bind":
            library, symbol = target.split("/", 1); plus = re.fullmatch(r"(?:([+-])\s*(0x[0-9A-Fa-f]+|\d+))?", more)
            if library != "libSystem" or not plus: raise SystemExit(f"{path}: dyld_info prints a line that this can't read: {line}")
            addend = int(plus[2], 0) * (-1 if plus[1] == "-" else 1) if plus[2] else 0
            fixups.append(("binds", place, symbol, addend % 2**64))
        else: raise SystemExit(f"{path}: dyld_info prints a line that this can't read: {line}")
    return fixups

def found(text):
    """The list, or None if the model refuses the file."""
    body = text.split("=", 1)[-1]
    if re.search(r"\bnone\b", body) and not re.search(r"\bsome\b", body): return None
    numbers = lambda s: [int(n, 0) for n in re.findall(r"\b(?:0x[0-9a-fA-F]+|\d+)\b", s)]; fixups = []
    for m in re.finditer(r"binds (\d+)\s+(\([^)]*\)|\[[^\]]*\])\s+(\d+)|rebases (\d+)\s+(\d+)\s+(\d+)", body):
        if m[1]: fixups.append(("binds", int(m[1]), bytes(numbers(m[2])).decode(), int(m[3])))
        else: fixups.append(("rebases", int(m[4]), int(m[5]), int(m[6])))
    if len(fixups) != len(re.findall(r"\b(?:binds|rebases)\b", body)) or not (fixups or re.search(r"some\s*\[\s*\]", body)):
        raise SystemExit(f"antt nf prints what this can't read: {body[:2000]}")
    return fixups

def segments_found(text):
    """The segments, or None if the model refuses one."""
    if "none" in text and "some" not in text: return None
    fields = "address size offset stored most first sections flags".split()
    return [tuple(int(re.search(rf"\b{n} = (\w+)", m)[1], 0) for n in fields) for m in re.findall(r"record\s*\{([^{}]*)\}", text)]

def uleb(n): return bytes([n]) if n < 128 else bytes([n % 128 + 128]) + uleb(n // 128)
def info_at(data):
    at = 32
    for _ in range(struct.unpack_from("<I", data, 16)[0]):
        kind, size = struct.unpack_from("<2I", data, at)
        if kind == 0x80000022: return at
        at += size
    raise SystemExit("no LC_DYLD_INFO_ONLY")

def with_lists(data, rebase, bind, more=()):
    """The same file with other lists, at its end and so in `__LINKEDIT`. `more` has fields of the command, by their place in it."""
    data += bytes(-len(data) % 8); rebase_at = len(data); padded = rebase + bytes(-len(rebase) % 8); end = rebase_at + len(padded) + len(bind)
    out = bytearray(data); at = info_at(data)
    struct.pack_into("<4I", out, at + 8, rebase_at, len(rebase), rebase_at + len(padded), len(bind))
    for field, value in more: struct.pack_into("<I", out, at + field, value)
    last = data.index(b"__LINKEDIT\0"); start, = struct.unpack_from("<Q", data, last + 32)
    struct.pack_into("<Q", out, last + 24, (end - start) // 0x4000 * 0x4000 + 0x4000); struct.pack_into("<Q", out, last + 40, end - start)
    return bytes(out) + padded + bind

def lists(data, fixups):
    """Lists that are right for this file, and those that `opcodes_at` has to refuse. The place is that of the first bind."""
    segments = []; at = 32
    for _ in range(struct.unpack_from("<I", data, 16)[0]):
        kind, size = struct.unpack_from("<2I", data, at)
        if kind == 0x19: segments.append(struct.unpack_from("<4Q2I", data, at + 24))
        at += size
    def split(place):
        for k, s in enumerate(segments):
            if s[0] <= place + 2**32 < s[0] + s[3]: return k, place + 2**32 - s[0], s
    moved = next(f for f in fixups if f[0] == "rebases"); bound = next(f for f in fixups if f[0] == "binds")
    (mk, mo, ms), (bk, bo, bs) = split(moved[1]), split(bound[1]); name = bytes([0x40]) + bound[2].encode() + b"\0"
    to = lambda k, o: bytes([0x70 + k]) + uleb(o); seg = lambda k, o: bytes([0x20 + k]) + uleb(o)
    R = b"\x11" + seg(mk, mo) + b"\x51\0"; B = b"\x11" + name + b"\x51" + to(bk, bo) + b"\x90\0"
    r = lambda *parts: (b"".join(parts), B, ()); b = lambda *parts: (R, b"".join(parts), ())
    right = {"as `write` has them": (R, B, ()), "no list": (b"", b"", ()), "15 zeros after DONE": r(R, bytes(15)),
             "an addend that two pointers share": b(b"\x11", name, b"\x51\x60\x10", to(mk, mo + 8), b"\x90\x90\0"),  # `dyld_info` crashes if one is in no section
             "a ULEB that is longer than it has to be": r(b"\x11", bytes([0x20 + mk]), bytes([mo % 128 + 128, mo // 128 % 128 + 128, mo // 16384 % 128 + 128, 0]), b"\x51\0")}
    refused = {
        "rebase: no DONE": r(R[:-1]), "rebase: 16 zeros after DONE": r(R, bytes(16)), "rebase: a byte after DONE": r(R, b"\x51"),
        "rebase: no type": r(R[1:]), "rebase: another type": r(b"\x12", R[1:]), "rebase: no segment": r(b"\x11\x51\0"),
        "rebase: a run of none": r(R[:-2], b"\x50\0"), "rebase: DONE with a number": r(R[:-1], b"\x01"),
        "rebase: __PAGEZERO": r(b"\x11", seg(0, 0), b"\x51\0"), "rebase: __TEXT": r(b"\x11", seg(1, 0), b"\x51\0"),
        "rebase: no such segment": r(b"\x11", seg(15, 0), b"\x51\0"), "rebase: past the segment": r(b"\x11", seg(mk, ms[3] - 7), b"\x51\0"),
        "rebase: a run past the segment": r(b"\x11", seg(mk, mo), b"\x60", uleb(ms[3] // 8 + 1), b"\0"),
        "rebase: an address below the image": r(b"\x11", seg(bk, bo), b"\x51\0"),
        "rebase: the same pointer twice": r(R[:-1], seg(mk, mo), b"\x51\0"), "rebase: two that overlap": r(R[:-1], seg(mk, mo + 4), b"\x51\0"),
        "rebase: a ULEB of 11 bytes": r(b"\x11", bytes([0x20 + mk]), bytes([mo % 128 + 128, mo // 128 + 128] + [128] * 8 + [0]), b"\x51\0"),
        "rebase: a ULEB cut short": r(b"\x11", bytes([0x20 + mk, 0x80])),
        **{f"rebase: opcode {op:#x}": r(R[:-1], bytes([op]), b"\1\1\0") for op in (0x31, 0x41, 0x61, 0x70, 0x80, 0x90, 0xf0)},
        "bind: no DONE": b(B[:-1]), "bind: 16 zeros after DONE": b(B, bytes(16)), "bind: a byte after DONE": b(B, b"\x90"),
        "bind: no library": b(B[1:]), "bind: the second library": b(b"\x12", B[1:]), "bind: itself": b(b"\x10", B[1:]),
        "bind: no symbol": b(b"\x11\x51", to(bk, bo), b"\x90\0"), "bind: a weak import": b(b"\x11\x41", name[1:], b"\x51", to(bk, bo), b"\x90\0"),
        "bind: a name with no end": b(b"\x11", name[:-1]), "bind: no type": b(b"\x11", name, to(bk, bo), b"\x90\0"),
        "bind: another type": b(b"\x11", name, b"\x52", to(bk, bo), b"\x90\0"), "bind: no segment": b(b"\x11", name, b"\x51\x90\0"),
        "bind: __TEXT": b(b"\x11", name, b"\x51", to(1, 0), b"\x90\0"), "bind: past the segment": b(b"\x11", name, b"\x51", to(bk, bs[3] - 7), b"\x90\0"),
        "bind: where a rebase is": b(b"\x11", name, b"\x51", to(mk, mo), b"\x90\0"),
        **{f"bind: opcode {op:#x}": b(B[:-1], bytes([op]), b"\1\1\0") for op in (0x20, 0x31, 0x61, 0x80, 0x91, 0xa0, 0xb1, 0xc0, 0xd0, 0xe0, 0xf0)},
        "a weak list": (R, B, ((28, 8),)), "a lazy list": (R, B, ((36, 8),)), "a command of another size": (R, B, ((4, 56),)),
        "a list past the file": (R, B, ((20, len(B) + 1),)),
    }
    return right, refused

# The name, the right text, the wrong one, and where it shows: in the FILES, in a list that is right, or in one of `refused`.
WRONG = [
    ("a rebase's pointers 4 bytes apart", "rest ← run count index (offset + 8)", "rest ← run count index (offset + 4)", "files"),
    ("a run that is one longer", "own ← run_of n index offset", "own ← run_of (n + 1) index offset", "files"),
    ("a long run that is one longer", "own ← run_of it.value index offset", "own ← run_of (it.value + 1) index offset", "files"),
    ("a run after which the place hasn't moved", "is_pointer index (offset + 8 * n)", "is_pointer index offset", "files"),
    ("a long run after which the place hasn't moved", "is_pointer index (offset + 8 * it.value)", "is_pointer index offset", "files"),
    ("ADD_ADDR from the segment's start", "is_pointer index (offset + it.value))\n            -- REBASE_OPCODE_DO", "is_pointer index it.value)\n            -- REBASE_OPCODE_DO", "files"),
    ("segments counted without __PAGEZERO", "s ← get_elem? segments (index - 1)", "s ← get_elem? segments index", "files"),
    ("a number's bytes with the high one first", "byte at - 128 + 128 * rest.value", "(byte at - 128) * 128 + rest.value", "files"),
    ("no number is negative", "cond is_negative raised it.value", "it.value", "files"),
    ("an addend that is forgotten", "binds it.place name next.addend", "binds it.place name 0", "files"),
    ("an addend for the next pointer alone", "offset = next.offset + 8 }", "offset = next.offset + 8; addend = 0 }", "right"),
    ("a target that counts from 0", "rebases it.place (address - base) 0", "rebases it.place address 0", "files"),
    ("no DONE is asked for", "rebases_from (suc fuel) at end is_pointer index offset = do\n    _ ← only_if (ltb at end) tt",
     "rebases_from (suc fuel) at end is_pointer index offset = cond (leb end at) (some []) do", "refused"),
    ("pointers that overlap", "_ ← only_if (all_apart (moved ++ found)) tt", "_ ← only_if true tt", "refused"),
    ("a weak import as any other", "eqb (byte at) 0x40", "eqb code 4", "refused"),
    ("a segment that isn't writable", " && eqb s.first 3) tt", ") tt", "refused"),
]

def model(at, files, text=None, machO=None, what="", read=found):
    """What the model reads from each file: (name, bytes). The texts take the place of the two files of the model."""
    paths = []
    for k, (_, data) in enumerate(files):
        paths.append(f"{at}/file{k}"); open(paths[-1], "wb").write(data)
    source = open(f"{project.rattle}/{OPCODES[2]}").read()
    lib = project.lay(at, "Files", module([(f"file{k}", p) for k, p in enumerate(paths)]), project.MACHO, OPCODES)
    if text is not None:
        assert text != source; open(f"{at}/arm64_darwin/src/specs/Opcodes.antt", "w").write(text)
    if machO is not None: open(f"{at}/arm64_darwin/src/specs/MachO.antt", "w").write(machO)
    out = []
    for k, (name, _) in enumerate(files):
        good, said = project.normal(lib, f"file{k}{what}", "--whole", "--step-limit", "20000000000")  # `all_apart` compares each two pointers
        if not good:
            why = [subprocess.run([project.antt, "check", f], capture_output=True, text=True).stdout for f in (f"{at}/arm64_darwin/src/specs/Opcodes.antt", lib)]
            raise SystemExit(f"{name}: antt nf failed\n{said[:1000]}\n{why[0][:3000]}\n{why[1][:3000]}")
        out.append(read(said))
    return out

def apple(at, files):
    """What `dyld_info` reads from each of (name, bytes)."""
    out = []
    for _, data in files:
        open(f"{at}/list", "wb").write(data); out.append(expected(f"{at}/list"))
    return out

# In MachO.antt: files with such a section have to show it.
WRONG_TYPES = [("a constructor as plain bytes", "8, 0xe ] && are_plain", "8, 0xe, 0x9 ] && are_plain", 0x9),
               ("16-byte literals that are refused", "8, 0xe ] && are_plain", "8 ] && are_plain", 0xe)]

def main():
    wrong = sys.argv[1:2] == ["--wrong"]; paths = sys.argv[1 + wrong:]
    if not paths: raise SystemExit("usage: opcodes.py [--wrong] EXECUTABLE...")
    files = [(p, open(p, "rb").read()) for p in paths]; want = [expected(p) for p in paths]; bad = 0
    kinds = [{f[0] for f in w or ()} for w in want]; both = min((k for k, s in enumerate(kinds) if len(s) == 2), key=lambda k: len(files[k][1]))
    right, refused = lists(files[both][1], want[both])
    makes = lambda which: [(n, with_lists(files[both][1], *w)) for n, w in which.items()]
    with tempfile.TemporaryDirectory() as at:
        if not wrong:
            os.mkdir(f"{at}/files"); have = model(f"{at}/files", files); os.mkdir(f"{at}/parsed"); parsed = model(f"{at}/parsed", files, what="_parsed", read=segments_found)
            taken = 0
            for (name, data), w, h, s in zip(files, want, have, parsed):
                bad += w != h; tell = "a weak import, refused" if w is None else f"{sum(f[0] == 'rebases' for f in w)} rebases, {sum(f[0] == 'binds' for f in w)} binds"
                own = segments_of(data); others = sorted({f"{n} ({t:#x})" for _, of in own for n, t in of if t not in PLAIN})
                right_segments = s is None if others else s == [f for f, _ in own]; bad += not right_segments; taken += s is not None and h is not None
                print(f"{'same' if w == h else 'DIFFERENT'}: {name}: {tell}" + (f"; its sections are refused: {', '.join(others)}" if others else ""), flush=True)
                if w != h: print("  dyld_info:", w and w[:20], "\n  model:", h and h[:20])
                if not right_segments: print("  WRONG SEGMENTS:", s)
            print(f"the pointers are dyld_info's in {sum(w == h for w, h in zip(want, have))} of {len(files)} files. Pointers and sections are both taken in {taken}")
            os.mkdir(f"{at}/right"); os.mkdir(f"{at}/refused")
            for name, w, h in zip(right, apple(at, makes(right)), model(f"{at}/right", makes(right))): bad += w != h; print(f"{'same' if w == h else 'DIFFERENT'}: {name}: {h}")
            for name, h in zip(refused, model(f"{at}/refused", makes(refused))): bad += h is not None; print(f"{'refused' if h is None else 'TAKEN'}: {name}")
        else:
            source = open(f"{project.rattle}/{OPCODES[2]}").read()
            for k, (name, old, new, where) in enumerate(WRONG):
                if source.count(old) != 1: raise SystemExit(f"{name}: the model has the text {source.count(old)} times")
                os.mkdir(f"{at}/{k}"); text = source.replace(old, new)
                if where == "files":  # one at a time, since a big file takes minutes
                    seen = []
                    for j, (file, w) in enumerate(zip(files, want)):
                        os.mkdir(f"{at}/{k}/{j}")
                        if model(f"{at}/{k}/{j}", [file], text) != [w]: seen = [file[0]]; break
                elif where == "right": seen = [n for n, w, h in zip(right, apple(at, makes(right)), model(f"{at}/{k}", makes(right), text)) if w != h]
                else: seen = [n for n, h in zip(refused, model(f"{at}/{k}", makes(refused), text)) if h is not None]
                bad += not seen; print(f"{'seen' if seen else 'NOT SEEN'}: {name}: {'in ' + seen[0] if seen else 'in none'}", flush=True)
            source = open(f"{project.rattle}/{project.MACHO[2]}").read()
            for k, (name, old, new, kind) in enumerate(WRONG_TYPES):
                assert source.count(old) == 1; os.mkdir(f"{at}/type{k}"); of = [{t for _, s in segments_of(d) for _, t in s} for _, d in files]
                some = [f for f, types in zip(files, of) if types - set(PLAIN) <= {kind} and kind in types]  # nothing else is refused in these
                have = model(f"{at}/type{k}", some, None, source.replace(old, new), "_parsed", segments_found)
                seen = [n for (n, _), s in zip(some, have) if (s is None) != (kind not in PLAIN)]
                bad += not seen; print(f"{'seen' if seen else 'NOT SEEN'}: {name}: {'in ' + seen[0] if seen else 'in none'}", flush=True)
    print(f"{bad} faults"); sys.exit(bad != 0)

if __name__ == "__main__": main()
