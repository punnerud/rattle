# Experimental Quick on Apple Silicon

**This is the older Quick, whose encoder isn't proved. The baseline gets the older encoder with it too.** It is kept to
compare with. Releases are built with --proved-quick, which has [the proved one](../../../compiler/backend/arm64/README.md).

Pass --quick-arm64 to tools/release/build-native.sh with a fresh work directory.
The compiler's BUILDINFO records quick_arm64 1. No change is made to the shared
x86 backend. Use this compiler only for unproved
development builds. The original x86 contracts do not verify these ARM64 bodies.

Without this flag, `baseline.py` stages a zero specialization budget for
ARM64 macOS dev builds, including explicit `--fuel` requests. This keeps
the dev artifact format and uses the baseline emitter. Otherwise the
upstream Quick encoder could produce x86 instructions and `Field::Near`
relocations for an ARM64 call. Other targets keep their original policy.
The [calls regression](../M6-native/README.md#calls-and-callbacks) checks
this route on a native O3 archive.

For an ARM64 Quick archive run

    ./regression.sh /absolute/path/to/dist/rattle-aarch64-macos

The regression command runs check.sh and both standard-library comparisons.
It fails on any reported fallback. Use check.sh alone for the core
programs. Apple clang assembles the extra packed operations once when
building the compiler. Tests also require Python 3, otool and AnTT.

The test invokes the full CLI's build step twice on each source, with the same
compiler and core. The default level requests Quick and --baseline requests
baseline. It compares exit status and both streams and checks for a direct
MOVZ X6,42 followed by RET in the Quick object. The separate rattle-mac
per-crate builder continues to pass --baseline.

## Coverage

Quick specializes, simplifies, allocates registers and selects operations.
enable.py substitutes the flat encoder's public operations inside a temporary
build archive. A marker per operation preserves the emitter's empty check.
Only the native assembler's result can escape finish. Unsupported operations,
unbound targets and unresolved external references decline the entire function.
Quick handles fixed and indexed accesses, selected integer arithmetic, register
moves and extension. It clears the high half on 32-bit assignment. Natural
scales can use a register-offset load or store directly. The other scales use
a shifted add with a reserved temporary.

Integer comparisons and zero tests enable conditional moves, byte results and
branches. Binding a label invalidates the remembered comparison. A forward
reference owns one binding token per target. Back edges reuse the bound label.
A conditional branch is one instruction. If its target is 1 MiB away or more,
the function falls back to baseline.
The tests check generated instructions as well as results, including a backward
conditional branch, signed overflow boundaries and adjacent memory guards.
Each generated program has a 30-second execution limit in check.sh.

words.rt checks constant shifts, rotation and multiplication. scalar-test.rt
covers scalar f32 and f64 operations, conversions, NaN and negative zero.
vectors.rt exercises selected integer NEON operations on 128-bit vectors.
check-neon.py compares 116 encodings with Apple clang. The object checks
use otool to distinguish Quick code from baseline fallback. These tests
do not establish a speedup or a machine-code proof.

Run the larger comparison with

    python3 compare-std.py /absolute/path/to/dist/rattle-aarch64-macos

It compiles the 17-crate assembler fixture, including std, through both CLI
levels. The test exercises a Quick root that only C calls, the thread-local
destructor. The rattle-mac wrapper now accepts --quick to opt into this
whole-source mode. It does not combine with --prove or --o3.

## Frames and calls

check.sh also requires the AnTT checker at build/cargo-mac/release/antt or
in ANTT. It checks the arithmetic model in src/Lib.antt without a cache.
The model proves 16-byte frame alignment, space for spills and up to three
saved registers, disjoint save slots, the frame bound and the incoming
argument equation. It does not prove that the compiler implements the model.

The archive reserves x29 for the frame pointer. A framed function checks its
full depth against x27 before writing the stack. The branch for too little
room goes to a B to _overflow after the last return. The saved x29/x30 pair sits
above the aligned local area, including any saves of x19, x20 and x21.
The incoming stack argument at index i is at new SP + total size + 8*i.
Outgoing stack arguments start at the current SP. Both direct calls and
calls through a descriptor invalidate the remembered comparison.

calls.rt exercises nested calls, 2048 recursive steps, a register swap,
spills, function pointers and nine arguments. check-frames.py inspects the
Quick object to detect accidental fallback. It also reruns both binaries
with a 16 KiB stack, where the runtime deliberately traps on overflow.
A guard-page fault is a test failure.

## Integer comparisons

words.rt compares wrapping left, logical right and arithmetic right shifts
at counts N-1, N and N+1 for N = 32 and 64. The object checks require
register shifts. Signed and unsigned byte and halfword tests check the
condition codes for register and immediate comparisons. Quick can widen
these inputs before comparing them. The 17-crate object also contains
direct narrow byte comparisons. Direct halfword lowering still needs a
fixture that bypasses widening.

A constant that CMP or CMN can hold needs no register. The others go
through x17. compare.rt compares registers with constants around each
limit, with junk above the operands, against two registers.

## 32-bit results

A 32-bit operation on registers uses W registers, which clears the high
half without an extension. narrow.rt checks each one with junk in the high
halves. Operations with a memory operand and 32-bit addresses still extend.

## Wide integer operations

wide.rt compares the low and high halves of unsigned register products,
signed overflow and the low result, plus signed and unsigned quotients and
remainders. check.sh requires the high multiply before the low multiply,
so a destination can alias an input. It also checks that MSUB uses the
original dividend and divisor with the temporary quotient.

The archive rewrite distinguishes ordinary division from DivideLong.
A 32-bit operation uses W registers. The 64-bit case reuses the baseline
assembler. DivideLong consumes the full high and low halves in a 64-step
loop. The Quick builder guarantees that the high word is below the divisor.
ADCS captures the extra bit when doubling the remainder. CCMP selects
subtraction whenever that bit is set. Tests include a divisor above 2^63,
a quotient that uses all 64 bits and the source-level case where the
quotient exceeds 64 bits.

## Atomic operations and bit counts

Run the separate thread comparison with

    python3 -B compare-std.py /absolute/path/to/dist/rattle-aarch64-macos --atomic

Quick must distinguish release stores from ordinary stores before the x86
emitter merges them. The archive maps release stores to STLR and loads to
LDAR. Sequentially consistent stores use the existing swap path. Swap,
fetch-add and compare-exchange use the baseline assembler's acquire-release
LSE instructions. The fixture checks the Quick objects for those opcodes,
compares two threads incrementing a shared counter, and tests a payload
published via a release flag. These executions do not prove memory ordering
for every interleaving.

counts.rt checks zero and high-bit inputs, byte reversal and spin hints.
The population count sequence uses v24 because v16 can be live in Quick.

## Constants and spill slots

memory.rt checks indexed constant stores at all four widths with adjacent
guards. Halfwords use a register source. The other widths form the address
in x17 before loading the literal into x16, since a large displacement can
use x16 as scratch. A 16-argument function forces spills. The object checks
require comparisons of stack values with both a constant and a register.

## Jump tables and packed operations

The archive preserves Quick's unsigned bounds check and removes the x86
five-byte scaling. ADR locates the first entry, ADD scales the index by
four and BR transfers to a single B per entry. table.rt exercises eight
keys and three out-of-range inputs. A terminal symbol transfer can jump
directly from a leaf. A framed path retains the frame and traps if a
non-returning call unexpectedly returns.

The common NEON operations use direct register encodings. packed.py
assembles less common operations at build time and embeds the instruction
words in the temporary ARM64 compiler tree. The fixed sequences snapshot
both inputs in v24 and v25 before writing v26. v27 and x16 are scratch.
The installed compiler does not run clang for these operations.

check-packed.py checks routing against the width masks in Program.antt
for 305 opcode/width combinations. It runs the 96 generated sequences
in a temporary native library against an independent Python reference.
These checks supplement the source-level comparisons with baseline.
They do not exercise every possible operand, register assignment or input
through the full compiler.

## M5 checkpoint

At 35f9731eb the nine core programs, the 17-crate assembler comparison and
the eight-crate atomic comparison all matched baseline with zero reported
fallbacks. The 17-crate comparison previously reported 16 at a62ab881f.
A diagnostic records the first operation that caused a function to be
declined. Zero notes apply only to the programs tested.

Quick remains opt-in. Unsupported inputs or unreachable branch targets
can still trigger baseline fallback. The native prologue and epilogue
replace the x86 push, pop and stack-check helpers. The frame arithmetic
model is the only formal result claimed here. The instructions, generated
sequences and linking path still need end-to-end verification under M7.
