# SPDX-License-Identifier: Apache-2.0
"""Extract Rattle pointer runs and generate a standalone Entries.antt module."""
from pathlib import Path
import struct

HERE = Path(__file__).resolve().parent


def require(ok, message):
    if not ok:
        raise ValueError(message)


def commands(data):
    magic, cpu, _, kind, count, length = struct.unpack_from("<6I", data)
    require((magic, cpu, kind) == (0xfeedfacf, 0x100000c, 2), "arm64 executable required")
    p, limit = 32, 32 + length
    require(limit <= len(data), "short commands")
    segments = []
    info = None
    for _ in range(count):
        require(p + 8 <= limit, "truncated command")
        cmd, size = struct.unpack_from("<II", data, p)
        require(size >= 8 and size % 8 == 0 and p + size <= limit, "bad command")
        if cmd == 0x19:
            require(size >= 72, "short segment")
            name, vm, span, file, n, maximum, initial = struct.unpack_from("<16s4Q2I", data, p+8)
            require(n <= span and file+n <= len(data) and vm+span <= 2**64, "bad segment")
            segments.append((name.rstrip(b"\0"), vm, file, n, maximum, initial, span))
        elif cmd == 0x80000022:
            require(size == 48 and info is None, "invalid dyld info")
            info = struct.unpack_from("<II", data, p+8)
        elif cmd in (0x80000034, 0x22):
            raise ValueError("unsupported fixup format")
        p += size
    require(p == limit and info and [s[0] for s in segments] ==
            [b"__PAGEZERO", b"__TEXT", b"__DATA_CONST", b"__DATA", b"__LINKEDIT"], "unexpected layout")
    start, size = info
    _, _, file, n, *_ = segments[-1]
    require(file <= start < start+size <= file+n, "rebase outside linkedit")
    return segments, data[start:start+size]


def decode(stream, segments, data):
    p = 1
    require(stream[:1] == b"\x11", "pointer type required")
    _, text, _, length, maximum, initial, _ = segments[1]
    require(maximum == initial == 5, "expected RX text")
    end = text + length
    # A constant may also hold the address of a variable, whose bytes needn't be in the file.
    _, data_start, _, _, _, _, span = segments[3]
    data_end = data_start + span

    def uleb():
        nonlocal p
        result = 0
        for shift in range(0, 64, 7):
            require(p < len(stream), "short ULEB")
            byte = stream[p]
            p += 1
            result |= (byte & 127) << shift
            if byte < 128:
                require(result < 2**64 and (shift == 0 or byte), "invalid ULEB")
                return result
        raise ValueError("long ULEB")

    previous = end
    rows = []
    segment = None
    while p < len(stream):
        op = stream[p]
        p += 1
        if not op:
            require(len(stream) - p < 8 and not any(stream[p:]) and rows, "bad DONE")
            return rows
        if op in (0x22, 0x23):
            segment, off = segments[op & 15], uleb()
            continue
        require(segment, "missing segment")
        if op == 0x30:
            off += uleb()
            continue
        require(0x51 <= op <= 0x60, "unsupported opcode")
        count = uleb() if op == 0x60 else op & 15
        _, vm, file, n, maximum, initial, _ = segment
        require(maximum == initial == 3 and 0 < count and off + 8*count <= n, "invalid run")
        for i in range(count):
            slot = vm + off + 8*i
            pos = file + off + 8*i
            target, = struct.unpack_from("<Q", data, pos)
            low, high = (data_start, data_end) if target >= data_start else (text, end)
            require(slot >= previous and slot % 8 == 0 and low <= target < high, "invalid pointer")
            rows.append((slot, target, low, high, vm, n, file, off, count, i, pos, end))
            previous = slot + 8
        off += 8 * count
    raise ValueError("missing DONE")


def theorem(label, row):
    slot, target, text, end, vm, n, file, off, count, i, pos, code_end = row
    if end != code_end:
        args = f"{code_end} {text} {end} {vm} {n} {file}"
        return f"""
pub {label} : SafeData {args} {pos} {slot} {target}
{label} = safe-data {args} {off} {count} {i} {target} refl
"""
    args = f"{text} {end} {vm} {n} {file}"
    return f"""
pub {label} : Safe {args} {pos} {slot} {target}
{label} = safe-run {args} {off} {count} {i} {target} refl
"""


def fixup_source(data):
    """Generate both entry loads in a separate module with DarwinMemory mounted."""
    segments, stream = commands(data)
    rows = decode(stream, segments, data)
    entries = [row for row in rows if row[0] >= segments[3][1]]
    require([row[:2] for row in entries] == [
        (0x100028000, 0x100004010), (0x100028010, 0x100004070)], "unexpected __DATA entries")
    require(all(row[3] == row[11] for row in entries), "a __DATA entry outside the text")
    (a, x, text, end, vm, n, file, _, _, _, pa, _), (b, y, *_, pb, _) = entries
    return ((HERE/"Lib.antt").read_text()
            + theorem("child-slot", entries[0]) + theorem("caller-slot", entries[1]) + f"""
abbrev pub pointer-end : ℕ
pointer-end = {vm+segments[3][6]}

abbrev pub fixed-entries : Bytes → ℕ → Bytes
fixed-entries m z =
    let a = {a} + z in
    let b = {b} + z in
    adjust-pair (install m a b {x} {y}) a b z

pub entry-pointers : (m : Bytes) (z : ℕ) → pointer-end + z ≤ 2 ^ 64 → z % 8 ≡ 0 →
    (load 8 (fixed-entries m z) ({a} + z) ≡ {x} + z)
    × (load 8 (fixed-entries m z) ({b} + z) ≡ {y} + z)
entry-pointers m z fits aligned =
    pair-loaded m {text} {end} {vm} {n} {file} {pa} {pb} {a} {b} {x} {y} z
        child-slot caller-slot omega omega omega omega omega aligned

pub child-pointer : (m : Bytes) (z : ℕ) → pointer-end + z ≤ 2 ^ 64 → z % 8 ≡ 0 →
    load 8 (fixed-entries m z) ({a} + z) ≡ {x} + z
child-pointer m z fits aligned = (entry-pointers m z fits aligned).0

pub caller-pointer : (m : Bytes) (z : ℕ) → pointer-end + z ≤ 2 ^ 64 → z % 8 ≡ 0 →
    load 8 (fixed-entries m z) ({b} + z) ≡ {y} + z
caller-pointer m z fits aligned = (entry-pointers m z fits aligned).1
""")


def stream_source(data):
    """Optional full-stream extension of the small Entries module."""
    segments, stream = commands(data)
    rows = decode(stream, segments, data)
    start = segments[2][1]
    prefix = " ∷\n    ".join(f"ptr {row[0]} {row[1]}" for row in rows[:-2])
    require(prefix, "missing constant data")
    return ("from std.Path use sym\nfrom std.List use List, [], ◌∷◌\n" + fixup_source(data)
            + (HERE/"Stream.antt").read_text() + f"""
abbrev pub constants : List Pointer
constants =
    {prefix} ∷ []

abbrev pub entries-tail : List Pointer
entries-tail = ptr 0x100028000 0x100004010 ∷ ptr 0x100028010 0x100004070 ∷ []

abbrev pub pointers : List Pointer
pointers = followed constants entries-tail

pub in-order : ordered {start} pointer-end pointers ≡ true
in-order = refl

abbrev pub fixed-image : Bytes → ℕ → Bytes
fixed-image m z = perform shifted (perform raw m z pointers) z pointers

pub complete : (m : Bytes) (z : ℕ) → pointer-end + z ≤ 2 ^ 64 →
    Contents (fixed-image m z) z z pointers
complete m z fits =
    replay (perform raw m z pointers) {start} pointer-end z pointers in-order fits
        (initialize m {start} pointer-end z pointers in-order fits)

pub final-pointers : (m : Bytes) (z : ℕ) → pointer-end + z ≤ 2 ^ 64 →
    (load 8 (fixed-image m z) (0x100028000 + z) ≡ 0x100004010 + z)
    × (load 8 (fixed-image m z) (0x100028010 + z) ≡ 0x100004070 + z)
final-pointers m z fits =
    let tail = ending (fixed-image m z) z constants entries-tail (complete m z fits) in
    (tail.0, tail.1.0)

pub entry-agreement : (m : Bytes) (z : ℕ) → pointer-end + z ≤ 2 ^ 64 → z % 8 ≡ 0 →
    (load 8 (fixed-image m z) (0x100028000 + z) ≡ load 8 (fixed-entries m z) (0x100028000 + z))
    × (load 8 (fixed-image m z) (0x100028010 + z) ≡ load 8 (fixed-entries m z) (0x100028010 + z))
entry-agreement m z fits aligned =
    let full = final-pointers m z fits in
    (full.0 ∙ sym (child-pointer m z fits aligned),
     full.1 ∙ sym (caller-pointer m z fits aligned))

pub text-intact : (m : Bytes) (z k : ℕ) → k < {start} + z → fixed-image m z k ≡ m k
text-intact m z k low =
    protected shifted (perform raw m z pointers) {start} pointer-end z k pointers in-order low
    ∙ protected raw m {start} pointer-end z k pointers in-order low
""")
