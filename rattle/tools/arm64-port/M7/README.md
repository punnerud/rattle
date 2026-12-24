# Checking the Apple Silicon backend

Run the following from the inner `rattle/` directory on Apple Silicon with
[generated mounts](../M7-branches/README.md), the generated `build/call-table`,
Python 3.10+, Xcode Command Line Tools and Homebrew Bash. Set `ANTT` to an
absolute path if the checker is outside `build/cargo-mac/release/`.

    tools/arm64-port/M7/check.sh

Run `tools/arm64-port/M7/ci.sh` for the same subset as the macOS CI job.
It needs the generated mounts but skips the generated call table.
The default run checks the models, mutation tests and local C harnesses.
Run `tools/arm64-port/M7/encoders.sh` with `RATTLE_BIN` to compile just
the [native encoder probes](../M7-inventory/). These use Rattle's own
linker. Each probe must pass signature verification and execute successfully.
The CI subset runs the corresponding Python and AnTT checks with Apple
assembly fixtures. The longer native loop is included in `--native`.
To include the extracted Rattle proofs and build a signed baseline program,
set `RATTLE_BIN` to an absolute native compiler path and run

    tools/arm64-port/M7/check.sh --native

Use a trusted compiler, checkout and proof cache. The first standard library
proof can take a while. The checks stop on failure. The trace pins a specific
layout, so review any changed instructions before updating its expectations.

## Validate code from a build

The [translation validator](../M7-validate/) checks named functions in a
signed baseline executable against the packed MIR from that build.
Use `--validate-entry` to check a supported call from the MIR entry,
`--validate-leaf mylib::medium` for one function or
[`--validate-crate mylib`](../M7-validate/#whole-libraries) to check every
function of a library in the verdict.
Use [`--validate-sequence`](../M7-validate/#a-sequence-of-calls) for a `main`
that compares the results of many direct calls. Each requires an AnTT
proof before the build publishes its output. Each requested function must match a
supported instruction sequence and the proof must cover all allowed inputs.
See the [model of linked functions](../M7-validate-leaf/) and the
[symbol table lookup](../M7-symbols/) for the scope of this check.

The [entry proof](../M7-validate/Exit.antt) connects the [Mach-O startup
wrapper](../M7-startup/) to the caller and callee. It follows X6 into
the status byte in W0, verifies the saved registers on the C stack and
checks the [writable data ranges](../M7-startup-data/). A recognized
[Darwin helper suffix](../M7-startup-helper/) supplies the stack top and
limit under explicit mapping and protection assumptions. Today's clang
writes another sequence, so the helper's full contract is assumed. The [launch
proof](../M7-validate/Joined.antt) includes the retained
[object indexes and branch relocations](../M7-rto-call/).

The [call semantics](../M7-denotation/) describe a request and its
continuation. A [two-call program](../M7-two-calls/) also passes the
first result into the next call using the [same stack](../M7-validate-two/).
The [program witness](../M7-resolve/) follows both function
lookups through thread steps to a possible return or stack exhaustion.
The [entry validator](../M7-validate/Program.antt) resolves both IDs in the
complete verdict directory given a matching decoder and initial memory placement.
The [native MIR check](../M7-validate/#native-mir-check) uses the generated
decoder, [matches the retained proof units](../M7-replay/) and constructs
an initial placement for the decoded statics in an explicit target model.
The [combined proof](../M7-validate/Final.antt) checks the loaded image and
the startup helper together on the supported profile. It tracks the
[named imports and data pointers](../M7-bound-world/) before and after
the [register saves](../M7-startup-saves/), input copies and settings writes.
The loader, external services and the actual mapping of memory remain assumptions.
This profile isn't checked today, since clang's helper has another layout.
The [text slide proof](../M7-validate-leaf/FetchSlide.antt) checks both
function bodies and the trap on the ARM64 side.

### Cross-checks for a signed example

* [Replay the verdict](../M7-verdict-replay/) in an empty output cache. The
  two-call example, the single addition and the two-argument subtraction
  each reproduced the original MIR and 71 byte-identical proof modules.
  The six-library example reproduced 76 modules. The
  [object placement proof](../M7-rto-many/) follows seven objects into
  that image and connects each selected function to its loaded words.
  [Dependency checks](../M7-verdict-link/) reject a stale program proof
  even if the entry has the same name. The checked logic and individual
  crate proofs remain inputs to this replay.
* [Unique returns](../M7-unique-return/) cover every finite successful
  run of the supported call patterns in the Rattle machine. They fix the
  value and the empty event trace. Stack exhaustion is still possible.
* [Text placement and pointer rebasing](../M7-rto-layout/) connect two
  object batches to the loaded addresses. [Startup calls](../M7-startup-stubs/)
  follow the loaded stubs and check the registers at entry to imported
  routines. Their behavior and the loader remain assumptions.
* The [startup policy](../M7-startup-policy/) computes stack bounds from
  service results. [Byte-level input copying](../M7-startup-copy/) checks
  both pointer lists and the strings after the settings writes. It assumes
  readable sources, separate destination ranges and the specified copy effect.
  Neither is checked today, and the startup calls above aren't: clang's helper has another layout.

The [native trace](../M7-path/) also checks that 33 instruction words
agree before and after linking. The [execution proof](../M7-execution/)
checks the 30-step return and two trap paths. The
[literal argument check](../M7-execution/#changing-the-literal-argument)
uses separate builds for 0, 1, 17 and 41. The verifier rejects 42 at
that call site. The [range proof](../M7-execution/Range.antt) covers
every input from 0 through 41 in the same layout.

## What the checks cover

| Task | Evidence | Remaining work |
| --- | --- | --- |
| M7.1 | [CBZ, CBNZ, TBZ and TBNZ](../M7-test-branch/), [CMP flags and ten integer conditions](../M7-flags/), [UBFX and SBFX](../M7-bitfield/), [BFI](../M7-insert/), [register refinement against upstream](../M7-refinement/), [scalar FMOV](../M7-fp/), [binary32 FMUL/FADD and binary64 FSUB/FDIV](../M7-fp-arith/), [SIMD EOR](../M7-simd/), [lane transfers and vector OR](../M7-lanes/), [FP immediates](../M7-fp-imm/), [FP comparison and selection](../M7-fp-cond/), [unary and fused FP](../M7-fp-ops/), [branch bytes](../M7-branches/), [instruction steps](../M7-steps/) and [W immediates](../M7-instruction-step/) | Decode and prove the full emitted instruction set, including flags and exceptions. |
| M7.2 | [Strict byte addition](../M7-mir-step/) matched to one verdict fragment, [u32, u64 and i64 comparison edges](../M7-mir-edge/), [finite comparison paths](../M7-blocks/) and a [counted loop](../M7-loop/) | Relate every emitter input and control-flow edge to verified MIR. |
| M7.3 | [Integer, mixed and aggregate argument calls](../M7-arguments/), [register saves](../M7-frame-preservation/) refined to [byte transfers](../M7-frame-bytes/), [variable frame slots](../M7-slots/) and [finite spill plans](../M7-spill-set/) with a [plan validator](../M7-plan-check/) and [nested frame depths, live values and three spill phases](../M7-allocation/) | Prove arbitrary allocation and spill layouts. |
| M7.4 | [Indexed memory](../M7-addressing/), [literal loads](../M7-literal/), [exclusive access](../M7-exclusive/), [LSE operations](../M7-lse/), [checked array reads and writes](../M7-bounds/), [memory](../M7-memory/), [32-bit fetch-add](../M7-fetch-add/), [64-bit CAS with retries](../M7-cas/) and [atomics](../M7-atomic/) with [finite release/acquire chains](../M7-order/), [Quick thread startup and Darwin callbacks](../M7-arm-events/), [RMW visibility](../M7-rmw-sync/) and a [subset of ARM ordering rules](../M7-arm-ob/). [`order`](../../../compiler/backend/arm64/order/README.md) replaces the ordering rules of the last three | Justify ordering assumptions and cover arbitrary threads, bounds and faults. |
| M7.5 | [ADR and ADRP](../M7-pc-relative/), [executable segments and instruction fetches](../M7-layout/), [Darwin rebases](../M7-fixups/), [writes](../M7-writes/), [relocations](../M7-relocations/) and [branch targets](../M7-reloc-compose/) with [signed addends](../M7-addends/), [PAGE21 and PAGEOFF12](../M7-pages/) and [indirect calls](../M7-long-call/) | Cover all relocation types and image loading. |
| M7.6 | [Linked C adapter](../M7-hosted/), [Darwin wrappers](../M7-darwin/), [foreign calls](../M7-ffi-contract/) and [read and write results](../M7-ffi-result/) | Discharge foreign preconditions at each call site and specify external effects. |
| M7.7 | [One theorem for leaves on bool and all 64-bit and narrower integers with branches, loops, division, casts and stack slots, with and without O3](../M7-straightline/), [field packing](../M7-field-pack/), [typed absorption](../M7-absorb/), [BIC](../M7-bic/), [scalar FP](../M7-scalar/), [population count](../M7-count/), [byte strides](../M7-stride/), [power-of-two strides](../M7-stride-power/), [Boolean result selection](../M7-bool/), [byte packing replay](../M7-pack/), [immediate ADD and SUB selection](../M7-immediate/), [shifts from emitted O3 objects](../M7-shifts/), [signed factor selection and shifted products](../M7-products/), [offset rewrite](../M7-offset/) and [32-bit ADD and SUB instructions](../M7-instruction-step/) | Prove the complete Quick and O3 pipelines. |
| M7.8 | [Translation validation](../M7-validate/), [full verdict and typed call](../M7-grammar/), [decoded verdict prefix](../M7-execution/#from-the-verdict-to-the-call), [symbolic input range](../M7-execution/Range.antt), [Native trace](../M7-path/), [30 fetched instructions](../M7-execution/) and [decoded verdict literals and nested return](../M7-compose/) | Generalize beyond one nested trace and compose the proofs for whole programs. |

For separately built objects, follow the individual instructions for
[Quick FMOV](../M7-fp/), [Quick SIMD](../M7-simd/), [Quick atomics](../M7-atomic/), [optimized offsets](../M7-instruction-step/),
[shifted products](../M7-products/) and [Darwin wrappers](../M7-darwin/). The commands above do not build
those optional object fixtures. Passing checks give evidence within the
stated models. The ARM64 backend, linker and runtime remain trusted.
