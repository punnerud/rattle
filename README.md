<p align="center">
  <img src="rattle/docs/assets/rattle-mpe.webp" width="390" alt="Rattle MPE">
</p>

# Rattle MPE

**Rattle MPE is an independent project that builds on [Anthropic’s Rattle](https://github.com/anthropics/rattle)**. It runs natively on macOS
with Apple Silicon (M1 and newer). macOS and Linux from the same compiler are planned next, and Windows later.
A longer-term plan is [RMPE](rattle/docs/RMPE.md): programs that their users can change, with changes that can be shared and combined.

Rattle is a Rust-like language that lets you state what a function should do and prove that it does it.
On a Mac, you can build a program, check its proofs and run it natively. The [full compiler rebuilds itself byte for byte](rattle/tools/release/CHECK-FIXPOINT.md#local-result),
including all 210 crates and the signed executable.

## Try it on your Mac

You’ll need macOS 13 or later and Xcode Command Line Tools.
Install the compiler, standard library and build command with [Homebrew](https://github.com/punnerud/homebrew-rattle).

```sh
brew install punnerud/rattle/rattle-macos
echo 'fn main() -> u8 { println!("Hello from Rattle"); 0 }' > hello.rt
rattle-mac hello.rt -o hello
./hello
```

The [Homebrew package](https://github.com/punnerud/homebrew-rattle#run-your-first-program)
uses the prebuilt December 22 compiler and standard library. Single-file builds use Rattle’s own linker.
Homebrew installs Bash and Python for project builds and proofs. No checkout is needed.
For everyday builds, use the default baseline compiler. Quick targets shorter
build times. [Native ARM64 O3](rattle/tools/arm64-port/M6-native/) targets faster
programs. Both are experimental on macOS. Quick is in the prebuilt compiler, and O3 needs a source build.

**[Build your first program](rattle/tools/release/GETTING-STARTED.md)** · [Release notes](https://github.com/punnerud/rattle-mpe/releases/tag/rattle-native-aarch64-macos-2026-12-23b) · [How the port works](rattle/docs/ARM64-MACOS.md)

**What’s verified?** Rattle checks proofs against its intermediate representation
(MIR). For a supported function, you can also check the instructions in the
signed Mac executable. The experimental [ARM64 validator](rattle/tools/arm64-port/M7-validate/)
in this checkout stops the build if that check fails. Try [`--validate-typed`](rattle/tools/arm64-port/M7-validate/#native-mir-check)
to follow a call from `main` back to the Mac exit status, or
[`--validate-crate`](rattle/tools/arm64-port/M7-validate/#whole-libraries) to check a small library.
Ordinary builds still trust the ARM64 code
generator, linker and runtime.

**[Try live code updates](hotswap/README.md#try-a-live-upgrade)** · Build a new Rattle handler while
the old one serves requests, migrate sessions one at a time and roll back. This experimental
demo runs in a separate host. AnTT checks the [migration model](hotswap/README.md#the-theorems).

**[Call Rattle from Python](rattle/tools/python/README.md)** · Build a Rattle file and call it with typed
arguments. A panic becomes a Python exception. Risky calls can run in a separate process, or twice with
the answers compared. The package `rattle-native` is experimental, and proves nothing unless you ask for it.

**[Notice flipped bits](rattle/library/redundant/README.md)** · Run a computation two or three times with the
[`redundant`](rattle/library/redundant/README.md) library and compare the answers. The page lists what it can't catch.

[Compare Apple Silicon ports](rattle/docs/MACOS-PORTS.md#apple-silicon-comparison) · Side-by-side table of installation, code generation, libraries and proof coverage.

## Apple Silicon TODO

Work in this order. Add a baseline comparison for each new Quick operation.

- [x] Build and run the native compiler and MIR proof driver on Apple Silicon.
- [x] Emit Quick integer leaf functions and fixed-offset loads and stores for
  8-, 16-, 32- and 64-bit values. Keep C callbacks reachable during specialization.
- [x] Compare Quick and baseline on small programs and a 17-crate assembler build.
- [x] Emit scaled indexed loads and stores, integer comparisons, conditional
  branches and loop back edges for supported Quick leaf functions.
- [x] Test Quick frames, recursion, direct and indirect calls, constant shifts,
  scalar floating point and a first subset of integer NEON operations.
- [x] Compare variable register shifts and signed and unsigned comparisons
  of byte and halfword values against baseline.
- [x] Check signed and unsigned 64-bit register products, overflow,
  division and remainder. Keep the separate high word in long division.
- [x] Test atomic loads, stores, swap, fetch-add and compare-exchange against
  baseline, including concurrent increments and release/acquire publication.
- [x] Check population counts, leading and trailing zeros, byte reversal and spin hints.
- [x] **M5**. Implement the [Quick ARM64 development backend](rattle/tools/arm64-port/M5-quick/README.md#m5-checkpoint)
  and pass the local baseline comparisons without reported fallback.
  - [x] Test scaled stores, spill slots, conditional moves and long division.
  - [x] Emit jump tables, terminal symbol transfers and traps.
  - [x] Implement integer/float conversions, fused arithmetic and packed SIMD.
  - [x] Compare generated programs with baseline and inspect ARM64 instructions.
- [x] **Regression tests**. The [Quick matrix](https://github.com/punnerud/rattle-mpe/actions/runs/50853168833)
  passed on macOS 15 and 26. The workflow runs on relevant changes to main or by manual dispatch.
  Prioritize functional coverage. Keep clean and incremental build times,
  peak memory and executable size as secondary checks.
- [x] **Darwin**. [Compare proved and unproved builds](rattle/tests/rattle-mac/darwin/check.sh)
  for files, processes, threads and sockets, including errors. Check
  [native call fragments](rattle/tools/arm64-port/M7-darwin/README.md#native-mach-o-and-darwin-behavior)
  with AnTT and test register preservation and stack alignment.
- [x] **Libraries and FFI**. Build an [ARM64 static library](rattle/tools/rattle-mac/README.md#standalone-arm64-static-library-for-c-and-rust)
  with `library.sh`, test external C and Rust consumers and document foreign-call assumptions.
  The wrapper supports [multiple Rattle crates](rattle/tests/rattle-mac/library/multi/library.crates)
  in one archive. Direct library output from `rattle link` remains open.
- [x] **M6**. Extend optimized ARM64 code generation and compare results with
  baseline before enabling it by default. The [native regression suite](rattle/tools/arm64-port/M6-native/#regression-checkpoint)
  passed on 22 December. Baseline remains the default.
  - [x] Test [660 wrapping products](rattle/tools/arm64-port/M6-boundary/README.md) and
    [prove the arithmetic](rattle/tools/arm64-port/M6-proof/README.md) of the opt-in optimization.
  - [x] Reject unsupported native `-O3` output for `build`, `object` and `verdict`
    on macOS in [both flag orders and fallback modes](rattle/tools/arm64-port/M5-quick/target.sh).
  - [x] Check [223 CLI routes](rattle/tools/arm64-port/M6-native/modes.py) across
    the experimental native, MIR-only and guarded compilers, including
    rejected modes and fallback flags.
  - [x] Implement [native ARM64 O3](rattle/tools/arm64-port/M6/OPTIMIZING.md) through
    Mach-O linking in the opt-in, unproved compiler. Unsupported
    functions retain baseline code.
    - [x] Build the unmodified 17-crate assembler as a [signed executable](rattle/tools/arm64-port/M6-native/#direct-signed-mach-o-output).
      Rattle and Apple linking matched baseline. The selector replaced
      3 of 127 functions and [optimized parts of 84 more](rattle/tools/arm64-port/M6-forward/).
    - [x] Link [per-crate O3 objects](rattle/tools/arm64-port/M6-native/#separate-objects)
      and test [C callers and callbacks](rattle/tools/arm64-port/M6-object-ffi/).
    - [x] Merge multiple crates into [one O3 object](rattle/tools/arm64-port/M6-native/#separate-objects)
      and run it through both linkers. Reject duplicate crates.
    - [x] Run [direct O3 builds with C callbacks](rattle/tools/arm64-port/M6-object-ffi/)
      and reject missing definitions with `--check-imports`.
    - [x] Remove [multiplication by one](rattle/tools/arm64-port/M6-stride/)
      in byte indexing and [check address results and flags](rattle/tools/arm64-port/M7-stride/).
    - [x] Use [shifts for strides of 2 to 128 bytes](rattle/tools/arm64-port/M6-stride-power/)
      when the stride is a power of two. Check [the arithmetic and NZCV flags](rattle/tools/arm64-port/M7-stride-power/).
    - [x] Select [integer leaves with one to six register arguments](rattle/tools/arm64-port/M7-arguments/#mid-integer-argument-registers).
      Check 241 results against Rust and retain baseline for a seventh argument.
    - [x] Check [field packing with BFI](rattle/tools/arm64-port/M7-field-pack/).
      Three extracted assembler functions shrank from 27 to 17 instructions.
  - [x] Extend native selection beyond integer and stack patterns with
    [scalar floating-point arithmetic](rattle/tools/arm64-port/M6-scalar/).
    Eight leaves and two fallbacks matched baseline in 1,440 calls.
    See [coverage and limits](rattle/tools/arm64-port/M6-native/#selection-coverage).
  - [x] Check [transitive callbacks and unused C imports](rattle/tools/arm64-port/M6-object-ffi/#transitive-callbacks) with standard library dependencies.
  - [x] Check [zlib](rattle/tools/arm64-port/M6-zlib/) at all eleven compression levels.
    Compare 88 streams byte for byte and decode each independently.
  - [x] Compare [execution time and code size](rattle/tools/arm64-port/M6/OPTIMIZING.md#execution-and-size-comparison)
    on the assembler and two zlib programs. O3 stays opt-in. Assembler text roughly doubled.
- [ ] **M7**. Prove that the linked ARM64 program preserves the behavior of verified MIR.
  The [baseline validator](rattle/tools/arm64-port/M7-validate/) checked all 78 linked
  functions from six test libraries in one signed image. They cover arithmetic, bitwise operations,
  comparisons and [min/max branches](rattle/tools/arm64-port/M7-validate/Select.antt)
  at four unsigned widths. In the [two-call example](rattle/tools/arm64-port/M7-two-calls/),
  the first call turns 40 into 41 and the second returns 42. The validator checks
  both [return addresses and the intermediate value on the stack](rattle/tools/arm64-port/M7-validate-two/).
  The [typed check](rattle/tools/arm64-port/M7-validate/#native-mir-check) matches the
  [retained proof files](rattle/tools/arm64-port/M7-replay/), checks
  [branch relocations](rattle/tools/arm64-port/M7-rto-call/) and reproduces the signed file.
  A [fresh verdict replay](rattle/tools/arm64-port/M7-verdict-replay/) reproduced
  the exact MIR and all 76 generated proof modules in the six-library build.
  For supported direct calls, the validator exhibits a return and proves that
  [every successful MIR run](rattle/tools/arm64-port/M7-unique-return/) returns
  the same byte without emitting events. The [startup proof](rattle/tools/arm64-port/M7-validate/Final.antt)
  connects that byte to the Mac exit status under explicit loader, stack and Darwin assumptions.
  Stack exhaustion remains possible.
  A [proved ARM64 baseline](rattle/compiler/backend/arm64/README.md), adapted from
  [roscopeco/rattle](https://github.com/roscopeco/rattle), now sits beside the compiler. Its theorems cover what our
  baseline generator's specification asks for: such code does on ARM64 what its MIR says, with ARM64's own rules for the
  order of memory. **They don't cover what the compiler writes yet**, for two reasons. That the generator's functions
  meet their specification is proved for x86 but not for ARM64. And the last step, to ARM64 words, is
  roscopeco's encoder and not ours. Both have to be settled before the compiler can offer a proved ARM64 baseline.
  All eight areas have partial results. The general proof remains open.
  See the [proofs, remaining work and test commands](rattle/tools/arm64-port/M7/README.md).
  - [ ] **M7.1 — Instructions.** Define the semantics of every ARM64 instruction the
    backend emits and prove that its encoding implements those semantics. It's done when all three are:
    - [ ] **Baseline generator.** [One theorem](rattle/tools/arm64-port/M7-follows/README.md) shows that ARM64 words for the
      integer, float, vector, memory and call forms keep the original's processor contract. Their encoder is roscopeco's.
      The compiler's own encoder isn't covered, and writes other words for some forms.
    - [ ] **Quick.** Its own encoder isn't proved for ARM64 yet.
    - [ ] **O3.** Its own forms aren't proved for ARM64 yet.

    [Encoder inventory](rattle/tools/arm64-port/M7-inventory/) and [instruction proofs](rattle/tools/arm64-port/M7-steps/README.md)
  - [ ] **M7.2 — MIR lowering.** Prove that each MIR operation and control-flow edge
    preserves values, observable effects and traps when lowered to ARM64.
    `arm64_implements` proves it for the code that [our baseline generator's specification](rattle/compiler/backend/arm64/README.md#what-is-proved)
    asks for, with an example program that meets every premise. Still open for ARM64: that the generator's own functions write
    such code. The proof uses roscopeco's encoder. The encoder that our compiler uses isn't covered, and neither are Quick and O3.
  - [ ] **M7.3 — Registers and calls.** Prove register allocation, spills, stack alignment,
    argument passing, register preservation and return behavior.
    The theorem for our baseline generator's specification includes calls, the stack and its fixed registers, with the call sequence of
    roscopeco's encoder. Our compiler writes calls another way, which isn't covered. Nor is O3's register allocation.
    [Two linked calls](rattle/tools/arm64-port/M7-arguments/) exercise integer
    and mixed arguments across registers and the stack.
  - [ ] **M7.4 — Memory and concurrency.** Prove loads, stores and bounds checks.
    Relate atomic operations and thread synchronization to the ARM64 memory model.
    In [the proved baseline](rattle/compiler/backend/arm64/README.md#what-is-assumed), each access that the proofs count
    as atomic is an instruction that ARM64 orders, such as LDAR or STLR. The order that those give is assumed as a part
    of the CPU model, which itself runs one thread. Still open: that a thread sees the fixed words of a shared table
    in order, and the runtime's locks.
    [Indexed loads and stores](rattle/tools/arm64-port/M7-addressing/) cover four addressing modes.
    [Exclusive access](rattle/tools/arm64-port/M7-exclusive/) models one address and width.
    [Atomic increments](rattle/tools/arm64-port/M7-fetch-add/) and
    [acquire/release visibility](rattle/tools/arm64-port/M7-rmw-sync/) cover selected operations.
  - [ ] **M7.5 — Linking.** Prove that [relocations](rattle/tools/arm64-port/M7-relocations/README.md)
    and Mach-O layout preserve code and resolve targets correctly at the loaded address.
    An [offline branch layout test](rattle/tools/arm64-port/M6-layout/) checks
    short and long jumps against exhaustive choices on small inputs.
    [Displacement proofs](rattle/tools/arm64-port/M7-relax/) cover simultaneous edits.
    [Object layout](rattle/tools/arm64-port/M7-rto-layout/) covers two text batches,
    including the function addresses after rebasing and binding.
    The [object format](rattle/compiler/backend/object/)'s and the [linker](rattle/compiler/backend/link/)'s own
    specifications now describe the ARM64 relocations, page sizes and reach. The linker's x86 theorem is accepted in full,
    and so are those of the baseline code generator, the runtime and programs that call C. The object format had no open goals in a trial
    run of its theorem. [What writes Mach-O files](rattle/compiler/backend/macho/README.md) is a crate of its own,
    and **nothing in it is proved yet**. The theorem of the crate `cli` is accepted too, but relies on that crate's promise never to panic. The theorem of `rattle`, the crate with `rattle build`, is refused: a function that the port added, `open_for`, isn't in its list of functions that may open files. The contracts of all 210 crates of the compiler are accepted. The proved ARM64 baseline still uses older versions of these files.
    The x86 theorems of `resolve` and of `adapters`, the code between C and Rattle, are accepted again after the port broke them.
    A run of every crate's x86 theorem is under way; those not named here may not have been run.
  - [ ] **M7.6 — Darwin and FFI.** Specify the [Darwin calls](rattle/tools/arm64-port/M7-darwin/README.md),
    error paths and foreign-call contracts. Prove the wrappers against those contracts
    and list the assumptions about external code and the OS.
    [Linked adapter proofs](rattle/tools/arm64-port/M7-hosted/) cover nine
    integer arguments and mixed-width stack slots. [Import pruning](rattle/tools/arm64-port/M7-crossings/)
    covers shared symbols and thread cleanup dependencies.
    [Startup calls](rattle/tools/arm64-port/M7-startup-stubs/) follow 27 call sites
    through library stubs to the named imports. The system supplies the addresses.
    A [model of macOS](rattle/compiler/backend/arm64/darwin/README.md) says what `dyld` and libSystem do, with its
    assumptions listed and numbered. The start code is proved from the file's entry point to `_exit`.
    So far a program can only end; other calls, C's calling convention and errors are left.
  - [ ] **M7.7 — Optimizations.** Prove that Quick and O3 rewrites, instruction selection
    and fallback paths preserve behavior. An [ARM64 target](rattle/tools/arm64-port/M7-o3-target/)
    for the original's O3 passes reuses their proofs unchanged, up to the checked register
    allocation, for integer sums, comparisons and branches. Two small functions are [proved down to their
    ARM64 words](rattle/tools/arm64-port/M7-o3-target/). Nothing proves the emitter yet.
    Extend the [arithmetic proofs](rattle/tools/arm64-port/M6-proof/README.md)
    to the emitted instructions. [Assembler examples](rattle/tools/arm64-port/M6-lookup/#finding-field-insertion-in-the-original-assembler)
    show how to find a candidate in Clang output and check the corresponding
    [bit insertion](rattle/tools/arm64-port/M7-insert/) or [bit clear](rattle/tools/arm64-port/M7-bic/) rule in AnTT.
  - [ ] **M7.8 — End-to-end proof.** Compose these results from the exact MIR accepted
    by the verifier to the linked bytes and their execution. State the trusted assumptions
    and identify which backends the theorem covers.
    [Two small programs](rattle/compiler/backend/arm64/darwin/README.md) are proved whole, with our baseline generator
    and roscopeco's encoder:
    from the bytes of the Mach-O file, through loading and start, to the exit status that their MIR gives.
    A script writes those files. Our own linker and encoder aren't in that proof yet.

### Before calling the Apple Silicon port complete

- [ ] **Upstream tests**. Run the [original suites](rattle/tests) on Apple Silicon.
  Publish pass, fail and skip counts by suite. Explain each Linux-only exclusion.
  Over all variants, 3,361 rows pass, 418 fail, 102 are skipped and 165 haven't run, each with a
  [count and reason](rattle/tools/arm64-port/upstream-tests/COUNTS.md).
  Of the 953 native program and crate tests, 902 pass with the baseline compiler and 902 with the dev compiler.
  19 fail and 28 are skipped with each, nearly all because they need Linux or more than 2 GiB of memory.
  Most of the other failures are one gap: the interpreter doesn't know macOS's system calls yet (365 rows).
  Native `-O3` hasn't been run.
- [x] **Everyday development**. [60 local checks](rattle/tests/rattle-mac/development/)
  covered clean, incremental and watch builds, dependency and contract edits,
  compiler changes, diagnostics and rejected proofs.
  A [live session](rattle/tools/arm64-port/M6-incremental/) reran one four-function
  MIR batch after an edit in a 1,024-function fixture. A separate
  [single-body experiment](rattle/tools/arm64-port/M6-patch/) reproduced
  clean MIR byte for byte after an edit and rollback.
  [Contract edits](rattle/tools/arm64-port/M7-proof-edit/) test proof reuse by crate.
- [ ] **Darwin and FFI**. Run the proved and unproved comparisons in CI. Cover process
  exit, socket data transfer and thread cleanup. Check both consumers of a multi-crate archive in CI.
- [ ] **Compatibility**. Check the oldest supported macOS and M1 hardware, plus current
  SDKs. Verify architecture, deployment target, linked libraries and code signatures.
- [ ] **Releases**. Reproduce the compiler from a clean bootstrap. Test the exact release
  and [Homebrew package](https://github.com/punnerud/homebrew-rattle) on a clean Mac,
  then upgrade from the previous version and rebuild a project with an existing cache.
- [ ] **Programs of 2 GiB or more**. Not started; it comes after M7. macOS can't start one, so the
  compiler refuses it. Several files of less than 2 GiB each are the choice for the largest programs.
  One file of almost 4 GiB may be possible with our own linker, a higher load address and the code
  between two halves of the data. That is [an idea](rattle/tests/rattle-mac/large-programs.md#if-larger-programs-are-wanted), and nothing of it is built.

[Mac release plan and completion criteria](rattle/docs/ARM64-MACOS.md#when-is-the-mac-port-complete)

The rest of this README is upstream's, unchanged. Its verified O3 backend
targets x86-64 Linux. The experimental ARM64 O3 path on macOS runs
unproved builds only.

---

# Rattle

Research preview. Not maintained and not accepting contributions.

> [!WARNING]
> Rattle is not security audited, so it should not be used for deployment or verification of untrusted or malicious code.

Rattle is a Rust-like, dependently-typed language with the following goals:

- **Correctness**: Rattle enables end-to-end verification of general-purpose programs, all the way down to their executable's bytes running on the target processor. It includes memory safety by default but scales up to functional correctness proofs of large systems, and it clearly states its assumptions on its environment.
- **Fast compilation**: Rattle aims for 10x faster debug builds than Rust and fast incremental builds, with less than 100ms from an edit to a binary in incremental mode.
- **Fast binaries**: Rattle is as expressive as Rust and is suitable for low-level systems programming, from OS kernels and drivers to language runtimes to distributed systems. It has a fully verified, self-hosted O3 backend that is competitive with LLVM O3.

We built Rattle to enable the development of high-performance, general-purpose programs with strong correctness guarantees and a relatively small trusted codebase. Our design of Rattle is intended to scale to large codebases and with increasing model intelligence, where smarter models can assist with mechanizing the proofs for increasingly complex implementations. We believe formal verification of programs is a critical technology for enabling the correct and secure development of software when LLMs write most code.

This repository contains several major artifacts:

| Folder | Contents |
|---|---|
| [`rattle/`](rattle/README.md) | The Rattle language: its compiler, program logic, standard library and examples |
| [`antt/`](antt/README.md) | AnTT, the dependent type theory and proof assistant in which contracts and proofs are written |
| [`x86-model/`](x86-model/README.md) | A formal model of x86 processors and Linux processes, in both Lean and AnTT |

## Overview

Rattle functions are annotated with `requires` and `ensures` contracts, which are expressed in AnTT. For example, this accessor of [a `Vec`](rattle/tests/programs/vec/vec/src/lib.rt) has no bounds check, since each caller proves that the index is in bounds.

```rattle
#[total]
pub fn at(&self, index: usize) -> &T
    requires { index < length self.now }
    ensures { specs.IsAt self.now index result.now }
{
    unsafe { &*self.buffer.as_ptr().add(index) }
}
```

Rattle has fully defined formal semantics on its MIR, the compiler's intermediate representation, and a function's contracts are lifted into proof obligations over its MIR. The compiler then lowers MIR into an x86 Linux executable via its verified backends, and each backend has to prove that it preserves the original program's semantics. Because the surface language does not currently have defined semantics, the frontend's compilation of Rattle source to MIR is trusted. 

The compiler itself is [bootstrapped directly from AnTT](rattle/README.md#bootstrapping). See [the threat model](rattle/docs/THREAT_MODEL.md) for more details.

## Demos

### Rattle

- [A verified compiler](rattle/examples/exprc/README.md) from a small expression language to x86 executables. Its specification is just an interpreter, and its theorem is one line: when Linux loads and runs the bytes it emits, they print what the interpreter returns.
- [A verified zlib](rattle/examples/zlib/README.md) that decompresses whole files about 1.5x as fast as libdeflate, the fastest unverified library in our preliminary benchmark. Three implementations meet the same 500-line specification, and even the inline AVX-512 assembly is proved.
- [A verified ray tracer](rattle/examples/ray_tracer/README.md), proved from the physics over real numbers down to floating point, SIMD and threads. Its specification is proven to converge to the rendering equation, and the implementation is competitive with industry ray tracers on millions of shapes (preliminary).

### AnTT

- [Nearly all of Lean's Mathlib](antt/mathlib/README.md), as an AnTT library: over 230,000 theorems, translated and checked.
- [An existing Lean proof of the Generalized Riemann Hypothesis](antt/mathlib/README.md), based on Levent Alpöge's proof with Claude, and translated into 1.4 GB of AnTT proof terms and checked. The same checker that verifies your Rattle programs scales to research mathematics. Note that this proof has not been peer-reviewed yet.

### The formal x86 processor model

- [Linux boots on the model](x86-model/x86-examples/README.md), from reset to a shell on four processors. It can also boot a second Linux inside a virtual machine. The model is executable (in Lean) and complete enough to run a real kernel.
- [Full user-space applications](x86-model/x86-examples/README.md), such as GCC, Python, Java with its JIT, nginx and Doom run. Even Lean runs on the model, where it checks a proof about the model while running on the model.
- [A verified compiler for a small expression language in Lean](x86-model/x86-demo/README.md), the counterpart of the Rattle one, shows how to prove programs against the model.

## Getting Started

- To write Rattle programs, [build the compiler](rattle/README.md#building-from-source) and read [the guide](rattle/docs/GUIDE.md).
- To learn AnTT, read [the primer](antt/docs/primer.md).
- To work with an AI model, give it [the two skills](skills). They follow the Agent Skills format, so you can copy them into your tool's folder of skills.
- To run binaries on the x86 processor model, follow [its build instructions](x86-model/README.md#building) and look at [the demo applications](x86-model/x86-examples/README.md).

## Security considerations

[The threat model](rattle/docs/THREAT_MODEL.md) enumerates the trusted base, and lists known holes. [AnTT's README](antt/README.md#trusted-base) describes the proof checker's trusted base.

- AnTT and Rattle both have known holes, and there may be more. Please do not use either for production use cases.
- Bootstrapping the Rattle toolchain depends on AnTT, which is currently unverified, which then uses the Rust toolchain. Theorems about Rattle's compiler do not strictly carry over to the `rattle` executable since it statically links AnTT and musl.
- Our proofs end at a model of x86 and Linux, whose match with the real ones is tested, not proved. It makes assumptions about its environment, and nothing checks them at run time. For example, it assumes the processor and kernel have no bugs, no debugger is attached, and nobody (including the program itself) writes to its memory through `/proc`. See [the threat model summary](rattle/docs/THREAT_MODEL.md#the-machine) and the full lists of assumptions for [Linux](x86-model/x86-user/docs/CLAIM.md) and [the processor](x86-model/x86/docs/CLAIM.md).
- A check does not defend against hostile build files or forged caches. Do not share AnTT's or Bazel's cache with people or jobs that you do not trust.
- Rattle makes no guarantees for a program that's built without proofs.
- The scripts under `tools` and `tests` folders are for trusted input only.

## Open questions

- **Effects**: Contracts can say which system calls a function makes and whether it may panic or fail to terminate, but each statement has its own mechanism. Can we unify these with an effect system in the surface language?
- **Contract legibility**: How can we make contracts legible to human readers that aren't familiar with AnTT? And how can we design the "pit of success" for adopting formal methods?
- **Proving abort-freedom with stack and heap overflows**: Rattle's semantics model stack and heap overflows but currently don't provide a mechanism to rule them out. How should resource bounds look in contracts and get passed to the optimizing backend?
- **Proving liveness and constant time**: We can prove termination but can't show liveness or security properties around timing or side channels.
- **Proving FFI**: Calls to C take their declared contract as an axiom, and no theorem covers the resulting executable. Is there a way we can easily compose theorems across languages?
- **Rattle for kernel development**: Rattle is ideal for high assurance kernel development but needs a freestanding target, model of the hardware, and assembly stubs that don't conform to the calling convention.
- **More targets**: How should library crates be proven across multiple target architectures and operating systems? We currently only support x86-64 Linux with no glibc.
- **Scaling verification**: Rattle currently verifies a single userspace Linux process. How can it scale up to theorems for large distributed systems?
- **Incremental adoption**: How can we make it easy to incrementally adopt Rattle within an existing Rust crate graph as well as from other language ecosystems, like JavaScript, the JVM, and .NET?
- **Toolchain and package management**: Rattle currently assumes a monorepo-like setup driven by Bazel and doesn't provide any package registry.

## Acknowledgments

Rattle builds on decades of work from the programming languages community. We owe the most to:

- **Rust**: Rattle's syntax, type system, MIR, and standard library all follow Rust's, and our borrow checker follows Polonius. Our design for pinning comes from withoutboats's articles, especially Pinned Places (withoutboats, 2024).
- **RustBelt and its successors**: Our program logic builds on Iris (Jung et al., JFP 2018), RustBelt (Jung et al., POPL 2018), RustBelt Meets Relaxed Memory (Dang et al., POPL 2020), RustHornBelt (Matsushita et al., PLDI 2022), RefinedRust (Gäher et al., PLDI 2024) and its follow-up (Gäher et al., OOPSLA 2026), and Nola (Matsushita et al., PLDI 2025).
- **Semantics**: MIR's semantics draw on MiniRust, Miri (Jung et al., POPL 2026), Interaction Trees (Xia et al., POPL 2020), Choice Trees (Chappe et al., POPL 2023), and VIP (Lepigre et al., POPL 2022).
- **Termination and deadlock freedom**: We follow Deadlock-Free Channels and Locks (Leino et al., ESOP 2010), Modular Termination Verification (Jacobs et al., ECOOP 2015), and Ghost Signals (Reinhard et al., CAV 2021).
- **Verified compilation**: Our backend's proofs follow the papers on CompCert (Leroy, CACM 2009) and Concurrent CompCert (Cuellar et al., Princeton TR 2020), along with Sequential Reasoning for Optimizing Compilers under Weak Memory Concurrency (Cho et al., PLDI 2022).
- **Compilers and runtimes**: We take our approach to generics from Swift, many optimizations from LLVM, our compiler's data-oriented design from Zig, and our allocator's design from Mimalloc (Leijen et al., APLAS 2019).
- **Type theory**: AnTT implements Cartesian cubical type theory (Angiuli et al., MSCS 2021) with higher inductive types (Cavallo et al., POPL 2019). It draws on cooltt, redtt, Agda, and András Kovács's cctt and smalltt, and its libraries follow Lean and Mathlib.
- **Processor and memory modeling**: We implement a standard non-deterministic operational semantics that describe x86 processors. The instruction semantics are based on the Intel and AMD manuals, as well as on synthesis of observed experimental data, similar to Stratified Synthesis (Heule et al., PLDI 2016). We implement an x86-TSO memory model (Sewell et al., CACM 2010).

See [Rattle's related work](rattle/RELATED_WORK.md), [AnTT's sources](antt/docs/sources.md), and [the notices](NOTICE) for the full lists.

## License

Copyright 2026 Anthropic PBC

The code is under the [Apache License 2.0](LICENSE), except where a folder's `NOTICE` or license file says otherwise. [`NOTICE`](NOTICE) lists the notices for the work of others.

## The name

MPE stands for Morten Punnerud-Engelstad, who started this project and maintains it.
