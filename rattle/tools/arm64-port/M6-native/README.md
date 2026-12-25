# Experimental ARM64 selection inside the compiler

**Retired.** The M6 experimental builds (`--m6-mir-arm64`, `--m6-native-arm64`) patched the compiler before it had `-O3` for ARM64. It has had it since 5d8158263, so the scripts no longer mean anything and are not checked. `build-native.sh` refuses both options. The rest of this page is a record of what was done, not instructions to follow.

From the repository root, choose a fresh work directory and the native
bootstrap compiler. Use the same release cache as for other native builds.

```sh
port=rattle/tools/arm64-port
work=$(mktemp -d)
bash rattle/tools/release/build-native.sh --work "$work" --compiler "$STAGE1B" \
  --m6-native-arm64 --no-bundle
export RATTLE_BIN="$work/dist/rattle-aarch64-macos"
python3 -B "$port/M6-native/archive.py" "$work"
python3 -B "$port/M6-native/check.py"
python3 -B "$port/M6-mir/check.py"
```

Run `python3 -B "$port/M6-native/regression.py" "$work" --assembler`
to check the archive, compiler modes, selection reports, integer and scalar
floating-point results, C callbacks, constants and the signed assembler.
The longer run also exercises live and unused imports with the standard library. Omit `--assembler` for the
smaller programs. The tests need rustc and Xcode Command Line Tools.
Add `--proofs` with `ANTT` and the generated mounts available to check
the native population counts, Mid objects and indexing rules.
Set `M6_NATIVE_OBJECT` to a new file to keep the tested native object.

## Regression checkpoint

On 22 December 2026 the archived compiler with source ID
`e7863489b0fc0753` passed the complete native regression command on
Apple Silicon. This is the experimental compiler with 212 crates.

```sh
python3 -B "$port/M6-native/regression.py" "$work" --assembler --proofs
```

The run checked 74 command combinations for that compiler, 22 signed
executions and 32 refusals with real inputs. It compared 37 selected
functions and four fallbacks with Rust in 241 cases. The direct signed
assembler matched the Apple-linked version and baseline. Three whole
functions were selected and 84 more had local rewrites. O3 emitted
713,776 bytes of text against 354,288 for baseline.

This completes the M6 comparison. O3 is still an opt-in, unproved build
mode. The [execution and size results](../M6/OPTIMIZING.md#execution-and-size-comparison)
give no reason to change the default. The [remaining release checks](../../../docs/ARM64-MACOS.md#when-is-the-mac-port-complete)
include broader error, trap, compiler rebuild and proof regression tests
before promoting a candidate.

## How selection works

The flag implies [M6-mir](../M6-mir/) and stages two additional crate
roots in the archive before source ID generation. The same graph drives
the bootstrap hash and selfbuild. The archive check recomputes the
source ID from the manifest and checks the generated constant, BUILDINFO
and binary. Pass a second path to an earlier MIR-only work directory to
compare codegen, compiler_source and rattle cache keys.

Only the copied archive changes. In this compiler,
`build --unproved --target aarch64-macos -O3 --whole-program --notes`
runs the M6-mir passes and builds baseline definitions with
[direct Boolean results](../M6-bool/) first. Before the
Mach-O link, the experimental path matches named functions by item ID
against those definitions. The integer selector accepts one or
two u32, u64, i32 or i64 parameters. Each must match the return type,
widen from i32 to i64 or use a pair of unsigned widths. A u64 input
can feed a u32 return. As in Rattle, an exact cast requires a
representable value. Truncation must be explicit. The integer path uses
the compiler's MIR-to-Mid translation, graph loader and constant evaluator,
the [selector](../M6-o3/) and the [X6 adapter](../M6-abi/). The adapter
keeps the original declaration, frame, overflow guard and relocation.
A declined candidate can still use direct Boolean results and
[local spill optimizations](../M6-forward/). The headline count tracks
whole-function replacements only. The trace reports local changes on
separate `native-local` lines.
Both body generation passes cost time.

The fixture exercises arithmetic, comparisons, nested branches and a
back edge. A Rust oracle covers signed limits, bitwise NOT, arithmetic
right shift, byte swapping, zero counts and mixed register/literal forms.
The zero-count cases include zero, the high bit and asymmetric words. For i32 results the adapter
uses SXTW X6, W0 to preserve the internal sign-extended representation.
The caller widens each i32 result to i64 before comparing it with rustc.
Because this also extends the sign at the caller, a separate check
removes the redundant extension after each call to `invert_signed` in a
disposable object. The raw X6 result must still agree. Replacing the
signed return with MOV W6, W0 must then fail specifically at i32::MAX.
The [population count selector](../M6-count/) uses V16 as scratch.
It accepts only a complete four-instruction group and prevents branches
into the middle. [AnTT checks](../M7-count/) cover the emitted groups
in three leaves, including negative i32 inputs. Division, a signedness
change and three arguments exercise fallback. The test checks the ARM64 object, the number of selected bodies and their X6 exits,
links each mode with Darwin shims and compares exit code and both streams.

The native compiler extends the M6-mir command gates to support
separate objects. It has no general O3 register allocator or end-to-end proof. It assumes
the internal calling convention, the graph loader's zeroed scratch
invariant and compatible bootstrap, image and shim inputs.

## Direct signed Mach-O output

The experimental native compiler also accepts `--executable` on
`build --unproved --target aarch64-macos -O3 --whole-program`.
Compile the Darwin shim and threads C files to arm64 objects and provide
each via `--native-object`. Rattle links and signs the result. The
compiler rejects missing runtime symbols. Without `--executable` the
compiler emits a Mach-O object for an external linker for closed programs.

With C imports or exports, direct executable builds use the merged
object path to retain functions reached only by C. Pass the C objects
via `--native-object`. On macOS, the remaining imports are checked
against the running Mac's libSystem, which does not verify the C ABI. [Callback tests](../M6-object-ffi/) cover
direct builds and separate links, including missing C definitions.

```sh
python3 -B "$port/M6-native/modes.py" "$RATTLE_BIN" --direct-o3
```

This checks both source and prebuilt dependencies, the selected scale
helper, fallback division, the signature, and missing runtime inputs.
On source ID `aebda444a5d3a341`, both input forms gave byte-identical
executables. The mode suite passed 74 CLI checks, 11 signed runs and
21 expected refusals. These are unproved builds.

To exercise direct output with the 17-crate assembler, use the directory
printed by the unmodified `compare-std.py` run below. Run once in that
directory with `python3 -B "$port/M6-native/direct.py" "$RATTLE_BIN" "$DIR"`.
It builds both Darwin objects, compares selection decisions with the
object build, verifies the signature and architecture, and compares
program output against Apple-linked O3 and baseline. All three passed
on the M3 Pro.

## Separate objects

The experimental compiler accepts `object -O3` with the crate's own
`.rtb` and its dependencies' body files. Link the resulting `.rto` files
using `link --unproved` and either the Apple linker or Rattle's
`--executable` with both runtime objects. Add `--whole-program` to the
object command to merge the bodies into one object. Duplicate crate
names are rejected before emission. Run
`python3 -B "$port/M6-native/modes.py" "$RATTLE_BIN" --direct-o3 --object-o3 --merged-o3`.
On source ID `be946d5abe8d94ee` the test passed 74 CLI checks, 22 signed
executions and 32 expected refusals. [Selection reports](report.py)
count whole replacements, local rewrites and unchanged functions after
the last successful attempt. [Integer ABI tests](../M6-object/) compare
265 results for each of baseline, mixed and O3 builds. An O3 caller built against a full
body requires its dependency's body version. A source-only baseline
object lacks that version. Both link routes reject this case and stale
bodies. A baseline caller can use an O3 library. See also the
[C export and callback tests](../M6-object-ffi/).

## Selection coverage

An [opt-in compiler](../M6-mir/) runs
whole-program MIR optimizations with baseline emission. It matched Rust
on [512 integer cases](../M6-differential/).
A [separate calling convention test](../M6-abi/)
ran 420 calls to [selected functions](../M6-o3/)
and 60 baseline fallback calls. The [experimental compiler](../M6-native/)
selected 37 functions in a test with 48 loop iterations and 241 Rust
comparisons. On the [unmodified 17-crate assembler](../M6-forward/),
it selected 3 of 127 whole functions and optimized parts of 84 others.
The linked code checks cover 1,032 adjacent loads, 2,584
[indexed loads](../M7-indexed/) and 44 [paired spills](../M7-pairs/).
[Direct signed O3 output](../M6-native/#direct-signed-mach-o-output)
matched Apple-linked O3 and baseline on the same program. Both O3
versions ran faster than baseline in [this workload](../M6-forward/#execution-on-one-m3-pro).
[Power-of-two products](../M7-power/) use a single
shift. [Execution tests](../M6-scale-runtime/) found
faster dependent calls on an M3 Pro, with no gain for independent calls.
[Arithmetic checks](../M7-immediate/) cover 30 direct
ADD/SUB sequences and 26 register fallbacks. [Byte packing checks](../M7-pack/)
compare 40 output bytes across six functions before and after selection.
Native O3 now emits one instruction instead of three for supported
[Boolean results](../M7-bool/). The standalone selector
passed 27,200 comparisons per linker, including [logical masks](../M7-logic-imm/).
[Native mask tests](../M6-logic/) check 12 shorter
functions and 12 unchanged fallbacks. The [constant tests](../M6-constants/)
compare MOVN, shifted MOVZ and logical immediates with Apple's assembler
in both the object and the linked image. Nine functions now need 14
instructions to load their constants, down from 26. This change alone
left the 17-crate assembler object byte-identical.
Broader native coverage remains open.
The additional indexed pass runs on 65 of the 84 functions.
The [cross-library scan](../M6-library/) measures candidate syntax
and MIR matches independently of these emitted instructions.

## Assembler diagnostics

Set `RATTLE_NATIVE_TRACE=1` to log the first refusal or successful
selection per named function after MIR optimization. The comparison
driver requests the trace for native O3 and records it in `native.log`
under the printed work directory. The two runs below have different
inlining policies and report their coverage separately.

```sh
python3 -B "$port/M5-quick/compare-std.py" "$RATTLE_BIN" --native-o3
python3 -B "$port/M5-quick/compare-std.py" "$RATTLE_BIN" --native-o3 --keep-encoders
```

The first run uses the original 17 crates. The second copies only the
ARM64 encoder crate and sets `#[inline(never)]` on `reg`, `field`, `ones`,
`low` and `half`. Both compiler modes see the same copy. These functions
would otherwise disappear into their callers before instruction selection.
The diagnostic checks for real call sites and X6 exits and corrupts the
return of `reg` in a disposable object to check that the caller notices.

Before byte selection, the run with source ID `b243e73d7a6fb981` selected 0 of 127
post-optimization functions. The first refusal was arity for 62,
result type for 52, parameter type for 2 and generic parameters for
11. Only `imm::materialize` and `imm::bitmask` remained from the
encoder crate. The former has five arguments including a mutable output
slice. The latter returns an option. The separate diagnostic run selected
all five retained encoder functions among 140 functions. Its 420 BL
sites count unique instruction locations.

With byte selection, source ID `ab9400afc2779b91` selected **3 of 127**
functions in the original 17 crates. All three are cold helpers in
`core::num::bits`. There were 138 direct BL sites for u32 scatter, one
for u64 scatter and nine for u32 gather. These counts describe static
call sites. They give no evidence of a speedup on Apple Silicon.
All 43 functions in `assembler` and both in `arm64_encode` still fell
back. Across all crates, the first refusal was arity for 62, result type
for 50, parameter type for one and generics for 11.

Both executables passed with identical output. Direct calls into each
object matched rustc on all 24 inputs per mode. The linked `__text`
sections were 739,808 bytes for native O3 and 354,288 bytes for baseline.
Whole-program O3 also changes inlining and the runtime, so these totals
do not isolate the effect of packing.

## One-register byte arrays

`pack.rt` is a separate late optimization over the emitted baseline body.
It accepts signatures converting between u32 and `[u8; 4]`, or u64 and
`[u8; 8]`. The MIR signature must be monomorphic. No symbol
names enter selection. Each input byte gets a distinct one-hot tag.
The pass follows byte-aligned shifts, zero extensions, bitwise OR and
frame-private loads and stores. A zero tag means a known zero, and an
all-ones tag marks an unknown. Any unsupported instruction, out-of-frame
access or unrecognized final byte order leaves the baseline body intact.
The adapter validates the guard and the sole relocation before replacing
the body. The new body transfers the result to X6, using REV for the
opposite byte order.

This relies on the little-endian Rattle ABI. X0 holds the argument.
An array uses only its low bytes, so a four-byte array result ignores
padding. A u32 result must have zero upper bits. X3, X17 and flags are
caller-clobbered. The frame is private and a successful guard permits
its accesses. The pass assumes the original backend and ABI are correct.

```sh
python3 -B "$port/M6-native/packing.py" "$RATTLE_BIN" --work "$work/packing"
python3 -B "$port/M5-quick/compare-std.py" "$RATTLE_BIN" --native-o3
# Use the directory printed by compare-std.py.
python3 -B "$port/M6-native/byte_calls.py" "$comparison/native.o"
```

The first command checks 48 generated byte conversions against rustc
in each mode. Six leaves cover packing at both widths and unpacking
at 32 bits in both byte orders. A 64-bit unpack is untested. It requires a duplicate-lane fallback and
checks that replacing REV with NOP breaks the program. Omit `--work`
for temporary output. To replay the input alongside the optimized code,
supply a second compiler built with only `--m6-mir-arm64` as shown below.

```sh
python3 -B "$port/M6-native/packing.py" "$RATTLE_BIN" --candidate "$MIR_BIN" --work "$work/replay"
python3 -B "$port/M7-pack/check.py" "$work/replay/native.o" "$work/replay/candidate.o"
```

The candidate uses the same generated source and whole-program O3 flags.
Its report must confirm zero machine replacements. It comes from a separate
compiler build, so the replay checks both objects and their matching guards.
It assumes both compilers apply the same MIR transformations. The ordinary
`--baseline` object skips those transformations.

Running the unmodified 17-crate program alone can miss all three cold
helpers. The `byte_calls.py` command links each original object
again with a separate entry point and checks the symbol offsets after
linking. It calls all three helpers directly via X0/X6, including a
nonzero padding test for the gather argument. This probes the actual
machine code even on a host that takes the fast little-endian path.

## CLI mode checks

Run `python3 -B "$port/M6-native/modes.py" "$RATTLE_BIN"` for the native
archive. Optionally pass `--mir "$MIR_BIN" --guarded "$CONTROL_BIN"`
to compare an MIR-only build and a compiler with the ARM64 O3 guard
but neither O3 experiment. Each binary runs independently. No cache
or build tree is needed.

The matrix checks build, object and verdict routing with explicit and
implicit host targets, both flag orders, retry and profile options,
incremental/watch conflicts, invalid levels and foreign target rejection.
It uses an absent input to distinguish early flag rejection from accepted
input routes, and a real source to check forced selection. Every failed
route must leave no object. The source-level comparisons above exercise
the actual successful native and baseline builds.

## Calls and callbacks

```sh
python3 -B "$port/M6-native/calls.py" "$RATTLE_BIN" --atomic --mixed-threads
```

The calls program uses the same function pointer caller with a selected
leaf and a fallback callee, a nine-argument call, live values across calls
and a recursive sum. Its exit status must be 42 with empty output. A
mutation replaces BLR X6 in `apply` with a zero result. Both direct calls
must still work and the first indirect call must fail with status 4.
Use `--mir "$MIR_BIN"` and `--guarded "$CONTROL_BIN"` to exercise the
MIR-only and Quick development routes on the same source.

`--atomic` runs the original thread and atomics program. `--mixed-threads`
makes both sides of its first join increment their loop index through a
selected function. The atomic counter itself stays on baseline. Each
program must pass three runs per mode. The baseline runtime calls
pthread_create directly. The O3 runtime delegates this to Darwin C.
A second O3 link with an instrumented temporary copy of `threads.c`
must record two pthread entries into Rattle, one per join.

The native compiler must also run the calls program in default dev mode.
On an archive built without `--quick-arm64`, add `--no-quick` to require
identical dev objects with default fuel, zero fuel and explicit fuel 1024.
Before the [dev configuration fix](../M5-quick/baseline.py), this route
reported a malformed `app::main` on source ID `b243e73d7a6fb981`.
