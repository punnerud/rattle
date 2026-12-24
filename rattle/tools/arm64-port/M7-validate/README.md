# Validate linked ARM64 functions against proved MIR

Does a function in the signed Mac executable do what Rattle proved?
This experimental validator compares its instructions with the **MIR
file written by the verdict**. It reads the code of the
older encoder, so it needs a compiler that `build-native.sh --quick-arm64` made, and
refuses the proved encoder's code, which [has proofs of its own](../../../compiler/backend/arm64/README.md). Run it during a baseline build in a source
checkout. A failed check stops publication of the executable.

| Build option | Supported code | What it checks |
| --- | --- | --- |
| `--validate-typed` | Any supported request below, with entry as the default | Native MIR decoding, fresh verdict and link, and the unique successful return for supported entry calls |
| `--validate-crate NAME` | A library whose entire function list in the verdict is supported and linked | Typed validation of every member in every matching MIR layer |
| `--validate-entry` | One call with one or two `u8` literals, or two calls to the same unary leaf | The entry ID, call sites, argument flow, stack checks, return addresses and exit byte |
| `--validate-leaf NAME` | Strict unsigned addition or subtraction with a constant or two parameters | All safe inputs, register result, frame and stack check |
| `--validate-leaf NAME` | Two unsigned inputs with `&`, `^` or `\|` | Bitwise result for all inputs and the flags used by this model |
| `--validate-leaf NAME` | `==`, `!=`, `<`, `<=`, `>`, `>=` on two unsigned inputs | Boolean result, including its representation in X6 |
| `--validate-leaf NAME` | `if x < y { x } else { y }` or the `>` version | Both arms, the jump to the common return and the larger stack frame |

All four options imply `--prove`. They can be combined. Inputs have the same
type, one of `u8`, `u16`, `u32` and `u64`. Comparisons return `bool`.
The other functions return the input type. The selected function must
match one of the supported MIR and ARM64 forms. Unsupported requests
stop the build. Ordinary builds are unchanged.

## Try it

Use an Apple Silicon source checkout with Xcode Command Line Tools, a
compatible native Rattle compiler, Python 3.10+ and Homebrew Bash.
If you need the AnTT checker, build it once with Rust and Cargo from the
top of this checkout. No generated bootstrap mounts are needed.

```sh
(cd antt && cargo build --release -p antt --target-dir ../rattle/build/cargo-mac)
```

From the top of the checkout, point `RATTLE_BIN` at your native Rattle
compiler. The first build can take a while to prove the standard library.
The proof cache may be reused on subsequent builds.

```sh
export RATTLE_BIN=/absolute/path/to/rattle-aarch64-macos
export ANTT="$PWD/rattle/build/cargo-mac/release/antt"
cd rattle
example=tools/arm64-port/M7-validate
work=$(mktemp -d)
/opt/homebrew/bin/bash tools/rattle-mac/build.sh "$example/entry.crates" --validate-entry -o "$work/entry"
code=0
"$work/entry" || code=$?
test "$code" -eq 42
```

This [entry function](entry/src/main.rt) calls [a library function](mylib/src/lib.rt)
that subtracts 130 from 172. The example returns 42 as its exit status.
The checker discovers the target from the verdict. It also works for the
[addition example](../../../tests/rattle-mac/prove-std.crates) with `41 + 1`.

To check a result passed from one call to the next, build the
[two-call example](../M7-two-calls/entry/src/main.rt). The first call
returns 41. The caller saves that value on the stack and reloads it as
the argument to the second call, which returns 42.

```sh
/opt/homebrew/bin/bash tools/rattle-mac/build.sh "$example/../M7-two-calls/entry.crates" \
  --validate-entry --validate-crate mylib -o "$work/twice"
code=0
"$work/twice" || code=$?
test "$code" -eq 42
```

## Native MIR check

For a stronger check, use the same compiler and checkout that made the
proved build. This runs the portable checks above, then checks the same
bytes with the generated MIR grammar inside the native compiler. Allow
time for the extra logic and compiler contracts to build.

```sh
/opt/homebrew/bin/bash tools/rattle-mac/build.sh "$example/entry.crates" --validate-typed -o "$work/typed"
code=0
"$work/typed" || code=$?
test "$code" -eq 42
```

The build records the checked logic, standard library and linker options. The
[replay check](../M7-replay/) matches **every verdict record** to the
corresponding function or declaration in the retained proof units.
It checks the layer, original order, ID, name and body, including
dependencies. This does not imply machine-code coverage of every record.

The validator then [runs the verdict again](../M7-verdict-replay/) with
an empty output cache. The MIR, compiled `Program` and all generated
quotation modules must match byte for byte. It pins the compiler, checked
logic and retained crate proofs across this step. It reuses those inputs.
For entry calls it also checks the [dependency chain](../M7-verdict-link/)
from the program proof to the two selected functions and their contracts.

The [framing proof](../M7-parse-all/) checks every function and declaration
with the compiler's parser. Appending an arbitrary suffix must leave the
parsed value unchanged and the suffix unread. The checker also verifies
the counts and byte boundaries of four top-level lists in each function.
Because the compiler can supply defaults for malformed fields, a separate
[recursive check](../M7-parse-all/canonical.py) checks tags, counts and
field lengths inside the same verdict pages. The report records the
checks and their input digest. [The typed proof](native.py) requires each selected body
to decode to the exact function used in its execution proof.

For an entry call the validator checks the [initial placement of the
statics](../M7-resolve/NativeLoad.antt) and reconstructs the program with
[Rattle's `program_of`](../M7-resolve/NativeBundle.antt). It constructs
a possible return and stack exhaustion in Rattle's thread model.
The [unique-return proof](../M7-unique-return/) quantifies over every finite
successful execution, including scheduler pauses. Two function lookups
suffice to establish the result byte and the empty event trace. This part
also works with extra statics and an arbitrary table of external calls.
It makes no termination claim.
The `signed-exit` theorem relates the modeled return to the status byte
in W0 after the startup wrapper has consumed the Rattle result in X6.

For an entry call, the [object proof](../M7-rto-call/) reads the retained
caller and callee objects. It checks block and index checksums, matches
the imported declaration with the callee and checks how each branch to
the callee or overflow trap resolves in the signed file.
[Checked](Joined.antt) brings these facts together with MIR framing,
replay, the modeled initial memory, the stack frames and the exit byte
for a valid load address. Both the object proof and the executable
comparison use the files from the current build.

When `entry.startup_stubs` is true, [Final.antt](Final.antt) combines
[text layout and pointer rebasing](../M7-rto-layout/), the
[27 calls through named stubs](../M7-startup-stubs/), the
[helper's saved registers](../M7-startup-saves/) and its
[input and settings writes](../M7-startup-live/). The proof reads
the descriptor and import pointers back from the same memory after
those writes. The resulting status agrees with every successful return
of the selected MIR functions. This requires a supported layout, valid
input and stack ranges, and the stated effects of external services.
Inspect the report before relying on an optional startup profile.
**Not checked today:** clang's helper has another layout, so `entry.startup_stubs` is false and Final.antt isn't part of
the check. It imports the proofs of [M7-startup-live](../M7-startup-live/), [-saves](../M7-startup-saves/) and
[M7-bound-world](../M7-bound-world/), which nothing checks either.

As a separate consistency check, the validator [rebuilds the Darwin
objects](relink.py) with Clang and repeats the link with the original
Rattle objects. The complete signed executable must match byte for byte.
This catches changes outside the selected instructions, including a
modified runtime helper with a fresh signature. The check assumes the
same toolchain and runtime sources. It cannot establish the semantics
of a C function or detect a systematic error in the linker.

The generated `VTyped.antt` and `report.json` are in the directory printed
by the build. The report includes the retained unit digests, offsets,
lengths, framing counts and link inputs. The [artifact check](artifacts.py)
reads AnTT's compiled declarations and requires each expected theorem,
including one per requested library. To exercise the relink checks
on the example built above, run the following command. The test changes
only temporary copies and never executes the altered image.

```sh
python3 -B "$example/check_relink.py" --compiler "$RATTLE_BIN" "$work/typed"
```

For repeated checks, set `RATTLE_VALIDATION_CACHE` to a trusted local
directory. This [optional cache](prelude.py) reuses the checked logic
and six fixed compiler dependencies after checking their inputs and
output digests. It always checks the current MIR and machine code anew.
Keep the directory private. A digest alone cannot authenticate a cache
supplied by somebody else.

To include a pair of literal arguments, generate the two small programs
using the same library. They compute `231 - 64` and `171 + 58`.

```sh
python3 -B "$example/../M7-validate-leaf/call_pair_fixture.py" "$work"
/opt/homebrew/bin/bash tools/rattle-mac/build.sh "$work/call-pair-diff/crates" --validate-typed -o "$work/diff"
code=0
"$work/diff" || code=$?
test "$code" -eq 167
```

## Whole libraries

Use the crate name from the build manifest. In this example, all eight
library functions appear in the signed program.

```sh
/opt/homebrew/bin/bash tools/rattle-mac/build.sh "$example/crates" --validate-crate mylib -o "$work/all"
"$work/all"
```

Repeat `--validate-crate` to cover several libraries. The [coverage proof](Crates.antt)
collects the function positions of every matching layer in verdict order.
Each position needs a complete parse, evidence from the linked symbol and
an execution proof. An empty request, an unsupported function or a function
present in MIR but removed by the linker fails validation. Functions omitted
before the verdict and other crates are outside this coverage. To exercise
all six sample libraries with one signed program, run
`python3 -B "$example/matrix.py" --work "$work/matrix" --typed`.

## A sequence of calls

`native.py --validate-sequence` checks a `main` that consists of direct calls
to validated functions, each compared with a literal, and a final literal
return. The [ARM64 proof](../M7-sequence-arm/) follows every spill, branch and
call at the loaded addresses. The [MIR proof](../M7-sequence-mir/) follows the
same calls in the retained verdict. [Result.antt](../M7-sequence/Result.antt)
joins them. With enough stack, the value in W0 after the return equals every
successful MIR result, and it satisfies each postcondition that the verdict
proves for `main`. Every call has to match its literal. A `main` that takes a
failure branch is refused.

## Named functions

To check individual functions in a larger program, name them explicitly.

```sh
/opt/homebrew/bin/bash tools/rattle-mac/build.sh "$example/crates" -o "$work/app" \
  --validate-leaf mylib::medium --validate-leaf mylib::bottom
"$work/app"
```

Repeat `--validate-leaf` for each function. The build prints the location of
`report.json`, which records the SHA-256 digests of the verdict and the
executable. The build rechecks both digests before publishing the file.
The portable AnTT project sits beside the report, or inside `portable/`
for a typed build. To run that part again on the same checkout, use
`"$ANTT" check --no-cache -j 1 DIR/src` where `DIR` holds `antt-project.json`.
To check other functions in the same
program, use the files already built.

```sh
python3 -B "$example/check.py" "$work/app" mylib::small mylib::high \
    --work "$work/evidence"
```

The [wider example](wide/src/lib.rt) includes all three larger widths.
The 18 functions use constants 7, 4095 and 4096 to exercise both forms of
the immediate instruction. Run the following in Bash or Zsh.

```sh
/opt/homebrew/bin/bash tools/rattle-mac/build.sh "$example/wide.crates" -o "$work/wide" \
  --validate-leaf wide::plus16 --validate-leaf wide::minus64_shift
"$work/wide"
python3 -B "$example/check.py" "$work/wide" wide::{plus,minus}{16,32,64}{,_edge,_shift} \
  --work "$work/wide-evidence"
```

The [two-argument example](pair/src/lib.rt) checks the input registers
independently. The [caller](pair-app/src/main.rt) also exercises a byte
constant and a shifted 64-bit constant in separate libraries.

```sh
/opt/homebrew/bin/bash tools/rattle-mac/build.sh "$example/pair.crates" -o "$work/pairs" \
  --validate-leaf mylib::medium --validate-leaf wide::minus64_shift \
  --validate-leaf pair::diff64 --validate-leaf pair::sum8
"$work/pairs"
python3 -B "$example/check.py" "$work/pairs" pair::{sum,diff}{8,16,32,64} \
  --work "$work/pair-evidence"
```

Use `--proof-dir BUILD/prove` if the build used a custom `--work BUILD`.
With `--mutations` the checker must also reject modified inputs. The
[wrapper tests](wrapper.py) exercise success, multiple names, an absent
verdict after a previous success, an unsupported function, duplicate
requests, missing checker output and incompatible build modes. Run
`python3 -B "$example/wrapper.py" --retained "$work/app"` to replay those
checks with the example's driver outputs. Include
`--retained-entry "$work/entry"` to replay the entry check with the leaf
also named explicitly.

The [combined test](matrix.py) builds six libraries together. It checks
the report against all 78 expected names and the executable, verifies
the code signature and runs the program. With `--typed` it requests
all six libraries by crate and checks 8, 18, 8, 12, 24 and 8 functions
respectively. The tested build contained 367 function records and 50
declarations in 20 retained units. The replay reproduced 76 generated
modules and checked all 79 application and library contract bindings.
The [object proof](../M7-rto-many/) covers the prefix of seven objects,
including `matrix::main`. It matches each selected row to the executable
words fetched after a slide. Only the 78 library functions have execution
proofs in this test.

```sh
python3 -B "$example/matrix.py" --typed --work "$work/matrix"
```

## What is proved

1. [Directory.antt](Directory.antt) reads an index over all functions and
   declarations from the verdict pages. It checks the counts, lengths,
   adjacent boundaries, distinct item IDs and trailer. The selected item
   must be in a function list and its name and path-derived ID must match.
   AnTT recomputes both the outer and nested checksums with the
   [upstream checksum operation](../../../compiler/encoding/specs/Checksum.antt).
   The negative tests recompute the outer checksum when they damage an
   internal field, so a stale checksum alone cannot explain the rejection.
2. [Bridge.antt](Bridge.antt), [Wide.antt](Wide.antt) and
   [Pair.antt](Pair.antt) compare the entire packed arithmetic body. The accepted
   shape fixes the argument and result types, locals, strict arithmetic,
   operand order, literal or second parameter and return. The proof uses Rattle's
   [function semantics](../M7-denotation/src/Leaves.antt) and [unsigned widths](../M7-denotation/src/Wide.antt).
   [Logical.antt](Logical.antt) checks the bitwise operators.
   [Compare.antt](Compare.antt) relates the Boolean value to the register.
   [Select.antt](Select.antt) checks the conditional and both assignments.
3. [Machine.antt](../M7-grammar/Machine.antt) reads the complete executable
   as pages and checks the supported Mach-O layout. The [symbol proof](../M7-symbols/)
   binds the requested name plus `.thunk` and the stack trap `_overflow`
   to unique symbol table entries. AnTT reads the instruction words
   from those addresses under the initial read and execute permissions.
4. The [ARM64 leaf model](../M7-validate-leaf/) checks every word
   including RET, and the breakpoint. The constant forms have 16 or 17
   words. Two-argument code ranges from 19 words for a 64-bit sum to 33
   for a narrow conditional. With sufficient stack space (128 bytes for
   the conditional, 112 otherwise) and safe operands, the return in X6
   agrees with `run_function` and SP, FP and LR are restored. The
   shortage case follows the branch to the breakpoint and checks the
   saved register state. It ends before Darwin handles the exception.

5. [Call.antt](Call.antt), [CallPair.antt](CallPair.antt),
   [CallValue.antt](CallValue.antt) and [Twice.antt](Twice.antt) link the MIR
   entry ID and the callee ID to their symbols and the signed displacement
   of each BL. They check all 15, 16 or 19 caller instructions and the entire callee. Rattle's
   [function semantics](../M7-denotation/src/Call.antt) produce a call
   request, the callee result and the caller's continuation. The result
   agrees with X6 for every admissible entry state with 208 bytes of
   stack for one arithmetic or bitwise call and 224 for min/max or two
   successive calls. The [two-call proof](../M7-validate-two/) tracks
   both return addresses and reuses the same stack memory. With the
   same stack limit, the second callee guard passes after the first returns.
   The [byte memory proof](../M7-validate-leaf/src/Bytes.antt)
   checks the stack writes, reloads and alignment for this path, plus
   the two defined stack shortage cases. The [load-address proof](../M7-validate-leaf/FetchSlide.antt)
   checks executable reads for both functions and the trap at every
   nonnegative 4-byte-aligned slide that keeps the whole `__TEXT` segment
   within 64 bits. The branches, return value and stack checks still agree.

6. [Program.antt](Program.antt), [ProgramPair.antt](ProgramPair.antt)
   and [ProgramTwice.antt](ProgramTwice.antt)
   use the [verdict directory](../M7-resolve/Lookup.antt)
   for both function lookups. Given a decoder that reads the two selected
   bodies as specified and a successful initial memory placement,
   `entry-outcomes` constructs a possible execution in Rattle's
   [thread model](../M7-resolve/). Its return value equals the ARM64
   result. It also constructs the model's stack-exhaustion alternative.
   The typed mode supplies the decoder and placement. These are `MayEnd`
   witnesses. The separate uniqueness theorem constrains every successful
   return. Neither establishes that every execution terminates or that
   Darwin allocates the required stack.

7. [Startup](../M7-startup/) follows `LC_MAIN`, the call to the Darwin
   helper and the handoff to Rattle. [Startup data](../M7-startup-data/)
   checks where the helper's arguments point in the writable zero-fill
   section. [Exit.antt](Exit.antt) follows the successful call back to C.
   It checks writes to X22 and reads the saved registers out of the C
   stack frame after the call. The C frame and the Rattle stack writes
   must be disjoint. [Launch.antt](Launch.antt) materializes the save
   area and the settings writes in the same byte store used by the caller.
   For the recognized [Darwin helper suffix](../M7-startup-helper/),
   [checked-helper](Helper.antt) uses its computed stack top and limit.
   The report records `entry.darwin_stack_suffix`. A different code
   sequence requires the helper's full stack contract as an assumption,
   and today's clang writes such a sequence.
   The OS mapping and protection calls and survival of the saved state
   remain assumptions.

## Trust and limits

The constant must fit in the result type and be encoded directly as a
12-bit immediate, optionally shifted left by 12. Functions that require
a separate register for the constant are outside this check.

This is translation validation for the requested functions. It does not
certify the compiler for arbitrary inputs. It assumes a trusted checkout,
compiler frontend, proof driver, verdict, cache, AnTT kernel and native
extensions. Python reads the files, performs its own checksum check and
stages the AnTT project. The proof matches exact supported MIR byte
templates to the corresponding semantic functions. The optional
[native decoder check](../M7-denotation/) uses the generated MIR grammar.
Python still selects the proof files and locates the packed units inside
their containers. The checker uses the native linker's current command order
and section layout. File authenticity and signature enforcement depend
on the host. The function table comes from the verdict. Portable mode
treats declarations and initial memory placement as parameters. Typed
entry checks use an explicit 64-bit little-endian model with 16 KiB pages
and no system-call implementations. A placement in that model says
nothing about the physical placement chosen by Darwin.

The ARM64 model uses logical stack cells, an entry-relative PC, a stack
limit in X27 and file addresses before relocation. The direct entry
check and the supported multi-object profile also cover instruction
fetches after a uniform slide of `__TEXT`. Execution assumes
a valid ABI entry state, aligned and writable stack memory, SP below
2^63, correct hardware semantics and a loader that preserves the checked
text. Standalone leaf checks assume safe arithmetic. The entry check verifies
that the actual argument is safe for the selected operation. The result
does not cover arbitrary source contracts, other call paths, unmodeled
registers, startup outside the checked wrapper blocks or concurrency. It excludes Quick,
O3, foreign code and arbitrary Darwin behavior.
