# Darwin stack helper for a specific Clang layout

**Not checked today:** clang's helper has another layout, and [M7-validate](../M7-validate/) then assumes the full helper
contract.


This optional proof targets the suffix of `_rattle_darwin_start` seen on
two retained Apple Silicon builds. It depends on the register allocation,
branch distances and stub layout. A different SDK can require a different
certificate.

## Check one trusted fixture

Use the portable validator folder from an entry check. It needs the
staged Startup module and absolute mounts. No compiler rebuild is needed.

```sh
export ANTT=/path/to/antt
nice -n 10 python3 -B check.py /path/to/portable --negative
nice -n 10 python3 -B check.py /path/to/portable --native /path/to/trusted/app --negative
```

The second command also checks the executable against the retained image
bytes and report digest, verifies its signature and runs it. It expects
a literal-call program with the recorded exit byte. Five normal runs set
`RATTLE_STACK_BYTES` to 0, 16384, 28672, 28673 and 8388608. The two
middle sizes straddle a page boundary after adding the reserve.
A sixth run deliberately requests 2^40 + 1, checks the diagnostic and
expects SIGTRAP. Core dumps are disabled in this test. That rejection
occurs in the size parser, before mmap.

## Contract

The proof uses the helper PC reached by the actual wrapper BL. The
[code certificate](StartupHelper.antt) requires RX fetches after any
slide allowed by Startup.Fits, matching three instruction groups.

| Offset from helper | Words | Role |
| --- | ---: | --- |
| 0x350 | 6 | Thread stack slot and reserve check |
| 0x390 | 33 | Main stack size, external calls and output registers |
| 0x18c | 10 | Failure zeroing and shared return sequence |

The model specializes the arithmetic to the checked instructions. It
extracts the immediate fields and models the exact mask clearing 14 low
bits as division and multiplication by 16384. The main size in X21 is
clamped to at least one page. Adding the X28 reserve of 102400 and
rounding upward gives the RW extent. The mmap request adds a separate
16 KiB guard. The MOVN instruction uses immediate 0 for fd -1.

`SizeOK` requires that the unsigned additions cannot wrap. The explicit
environment setting is capped at 2^40. The soft limit in
[threads.c](../../../compiler/backend/runtime/darwin/threads.c) can
instead be selected directly when it fits physical memory. The theorem
therefore states its arithmetic bound independently.

`Mapping` requires a nonzero page-aligned mmap base and a mapping end
strictly below 2^63. Under these conditions X0 is the page-aligned end,
X1 is the first RW address plus the reserve, and at least the clamped
request fits above X1 with less than a page of slack. This implies room
for the 208-byte and 224-byte entry paths. The interval result describes
addresses within a successful mapping. Actual permissions rely on mmap
and mprotect.

`result` models the MAP_FAILED, low-32-bit protection status and null-base
tests. Both failing and normal branches are checked against the shared
epilogue. The failure pair is zero, which the wrapper proof connects to
the fetched BRK. The unit tests inject mapping and protection failures
into the model. They do not force real allocation failures.

## Remaining assumptions

* The helper prefix reaches the indicated block with the selected sizes,
  valid settings pointer, reserve in X28 and saved registers intact.
  Argument copying, signals, parsing and limit discovery are external.
* The pinned calls invoke the intended Darwin routines. mmap returns a
  fresh, disjoint region or MAP_FAILED. A successful mprotect makes the
  guard inaccessible and leaves the other pages RW. The outer calls
  preserve X19, X20 and X28 where live. Cleanup and diagnostics return.
* The epilogue restores the ABI state, preserves X0 and X1 and returns
  through the saved LR. The certificate pins its bytes and models the
  result pair. It does not prove the helper frame saves or every
  instruction of its control flow. Image loading and the C ABI remain
  trusted.

## Retained checks

The two applications have different helper PCs. All 49 pinned words
agreed. Each image passed eight positive claims and rejected eight
negative controls without holes.

| Signed image SHA-256 prefix | Entry | Normal exits | Oversized request |
| --- | --- | --- | --- |
| `db8852a32663665e` | `mylib::lower(172)` | 5 × 42 | SIGTRAP |
| `bdf21cde8870586e` | `logical::xor8(213, 118)` | 5 × 163 | SIGTRAP |

## Composing with a checked entry

For a retained portable entry project that includes
[Launch](../M7-validate/Launch.antt), run the additional check with

```sh
nice -n 10 python3 -B check_launch.py /path/to/portable --negative
```

[launch.py](launch.py) supplies `supports(binary, symbols)` as a selection
hint. Pass the same symbol reader used by the Startup generator. For a
mandatory helper check reject an unsupported image. For an optional check
report that no helper proof was attempted if selection fails.
`stage(src, lib, top)` copies StartupHelper and returns the extended Lib
source after Launch has been generated. `render(lib, top)` does the same
string transformation if the file was staged separately. Once selected,
all proof failures are fatal. The kernel checks the three blocks again.

[HelperLaunch](HelperLaunch.antt) requires an aligned C SP, bounded
registers, a valid byte store, a valid loaded DATA segment and a
disjoint, page-aligned stack allocation. Both the 224-byte C save area
and the complete allocation including its guard must lie above DATA.
Either order of the two areas is allowed. The allocation must end below
2^63. The stack theorem derives the SP alignment, nonzero top, required
headroom and separation of the active Rattle frame from the C save area.
Actual writable mappings, disjointness from other loader reservations and
the required space for external calls remain environmental conditions.

On a successful mprotect result, `through-helper` applies `through-launch`
to X0 and X1 from the suffix model. It retains the exact status byte,
C register restoration, initial zero-fill and the settings and bounds
postconditions. `through-error` handles MAP_FAILED, a failed mprotect
and an otherwise successful null mapping. It proves the zero result pair
and BRK fetch, without claiming a W0 status on these paths.

Both retained images above passed the composed launch proof. Each run
accepted 32 library declarations without holes and rejected all four
negative controls (C-stack overlap, DATA overlap, misclassified success
and wrong status). The selector also rejected a change at each of four
instruction offsets before the proof ran.
