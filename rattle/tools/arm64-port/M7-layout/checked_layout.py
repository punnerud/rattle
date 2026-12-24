# SPDX-License-Identifier: Apache-2.0
"""Generate a Loaded.antt module for the exact M7-execution instruction set."""
from pathlib import Path

from macho_facts import facts

HERE = Path(__file__).resolve().parent
CHILD = 0x100004010
PARENT = 0x100004070
TRAP = 0x1000041C0
PCS = (*range(CHILD, CHILD+17*4, 4), *range(PARENT, PARENT+15*4, 4), TRAP)


def _bridge(index, fields, permission):
    file, size, vm, _, _, _, _ = fields
    maximum, initial = permission
    args = " ".join(map(str, fields))
    yield f"""
abbrev pub read-rx : ℕ → ℕ → Option ℕ
read-rx z pc = checked-word image {file} {size} {vm} {initial} {maximum} z pc

abbrev pub trace-pc : ℕ → Bool
trace-pc p = eqb (p % 4) 0 &&
    ((leb {CHILD} p && leb p {CHILD+64}) ||
     (leb {PARENT} p && leb p {PARENT+56}) || eqb p {TRAP})

pub rx-fetch : (z p : ℕ) → text-end + z ≤ 2 ^ 64 → z % 4 ≡ 0 →
    trace-pc p ≡ true →
    read-rx z (p + z) ≡ some (read-image z (p + z))
rx-fetch z p fits aligned member =
    checked-fetch image {args} p (read-image z (p + z)) {initial} {maximum}
        mapped-{index} refl refl grind grind grind z fits aligned refl
"""
    for i, p in enumerate(PCS):
        yield f"""
pub rx-{i} : (z : ℕ) → text-end + z ≤ 2 ^ 64 → z % 4 ≡ 0 →
    read-rx z ({p} + z) ≡ some (read-image z ({p} + z))
rx-{i} z fits aligned = rx-fetch z {p} fits aligned refl
"""


def execution_layout(data, expected):
    """Return the checked module, keeping the existing 33 raw fetch indices."""
    if tuple(sorted(expected)) != PCS:
        raise ValueError("expected the exact 17 child, 15 caller and one overflow PCs")
    imports = """from std.Option use Option, some, none
from Prim.Native.Nat use ◌%◌
from native.Bool use ltb, leb
from std.Bool use Bool, true, false, ◌&&◌, ◌||◌
"""
    return "\n".join((imports, (HERE/"Lib.antt").read_text(), (HERE/"Segment.antt").read_text(),
                      facts(data, expected, None, emit_rx=_bridge), ""))
