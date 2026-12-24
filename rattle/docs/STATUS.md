# Status of the Apple Silicon port

What works, what is proved and what is left, in detail. [The README](../../README.md#status) has the short version.
A box is ticked only when all of it is done.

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
- [x] **M5**. Implement the [Quick ARM64 development backend](../tools/arm64-port/M5-quick/README.md#m5-checkpoint)
  and pass the local baseline comparisons without reported fallback.
  - [x] Test scaled stores, spill slots, conditional moves and long division.
  - [x] Emit jump tables, terminal symbol transfers and traps.
  - [x] Implement integer/float conversions, fused arithmetic and packed SIMD.
  - [x] Compare generated programs with baseline and inspect ARM64 instructions.
- [x] **Regression tests**. The [Quick matrix](https://github.com/punnerud/rattle-mpe/actions/runs/50853168833)
  passed on macOS 15 and 26. The workflow runs on relevant changes to main or by manual dispatch.
  Prioritize functional coverage. Keep clean and incremental build times,
  peak memory and executable size as secondary checks.
- [x] **Darwin**. [Compare proved and unproved builds](../tests/rattle-mac/darwin/check.sh)
  for files, processes, threads and sockets, including errors. Check
  [native call fragments](../tools/arm64-port/M7-darwin/README.md#native-mach-o-and-darwin-behavior)
  with AnTT and test register preservation and stack alignment.
- [x] **Libraries and FFI**. Build an [ARM64 static library](../tools/rattle-mac/README.md#standalone-arm64-static-library-for-c-and-rust)
  with `library.sh`, test external C and Rust consumers and document foreign-call assumptions.
  The wrapper supports [multiple Rattle crates](../tests/rattle-mac/library/multi/library.crates)
  in one archive. Direct library output from `rattle link` remains open.
- [x] **M6**. Extend optimized ARM64 code generation and compare results with
  baseline before enabling it by default. The [native regression suite](../tools/arm64-port/M6-native/#regression-checkpoint)
  passed on 22 December. Baseline remains the default.
  - [x] Test [660 wrapping products](../tools/arm64-port/M6-boundary/README.md) and
    [prove the arithmetic](../tools/arm64-port/M6-proof/README.md) of the opt-in optimization.
  - [x] Reject unsupported native `-O3` output for `build`, `object` and `verdict`
    on macOS in [both flag orders and fallback modes](../tools/arm64-port/M5-quick/target.sh).
  - [x] Check [223 CLI routes](../tools/arm64-port/M6-native/modes.py) across
    the experimental native, MIR-only and guarded compilers, including
    rejected modes and fallback flags.
  - [x] Implement [native ARM64 O3](../tools/arm64-port/M6/OPTIMIZING.md) through
    Mach-O linking in the opt-in, unproved compiler. Unsupported
    functions retain baseline code.
    - [x] Build the unmodified 17-crate assembler as a [signed executable](../tools/arm64-port/M6-native/#direct-signed-mach-o-output).
      Rattle and Apple linking matched baseline. The selector replaced
      3 of 127 functions and [optimized parts of 84 more](../tools/arm64-port/M6-forward/).
    - [x] Link [per-crate O3 objects](../tools/arm64-port/M6-native/#separate-objects)
      and test [C callers and callbacks](../tools/arm64-port/M6-object-ffi/).
    - [x] Merge multiple crates into [one O3 object](../tools/arm64-port/M6-native/#separate-objects)
      and run it through both linkers. Reject duplicate crates.
    - [x] Run [direct O3 builds with C callbacks](../tools/arm64-port/M6-object-ffi/)
      and reject missing definitions with `--check-imports`.
    - [x] Remove [multiplication by one](../tools/arm64-port/M6-stride/)
      in byte indexing and [check address results and flags](../tools/arm64-port/M7-stride/).
    - [x] Use [shifts for strides of 2 to 128 bytes](../tools/arm64-port/M6-stride-power/)
      when the stride is a power of two. Check [the arithmetic and NZCV flags](../tools/arm64-port/M7-stride-power/).
    - [x] Select [integer leaves with one to six register arguments](../tools/arm64-port/M7-arguments/#mid-integer-argument-registers).
      Check 241 results against Rust and retain baseline for a seventh argument.
    - [x] Check [field packing with BFI](../tools/arm64-port/M7-field-pack/).
      Three extracted assembler functions shrank from 27 to 17 instructions.
  - [x] Extend native selection beyond integer and stack patterns with
    [scalar floating-point arithmetic](../tools/arm64-port/M6-scalar/).
    Eight leaves and two fallbacks matched baseline in 1,440 calls.
    See [coverage and limits](../tools/arm64-port/M6-native/#selection-coverage).
  - [x] Check [transitive callbacks and unused C imports](../tools/arm64-port/M6-object-ffi/#transitive-callbacks) with standard library dependencies.
  - [x] Check [zlib](../tools/arm64-port/M6-zlib/) at all eleven compression levels.
    Compare 88 streams byte for byte and decode each independently.
  - [x] Compare [execution time and code size](../tools/arm64-port/M6/OPTIMIZING.md#execution-and-size-comparison)
    on the assembler and two zlib programs. O3 stays opt-in. Assembler text roughly doubled.
- [ ] **M7**. Prove that the linked ARM64 program preserves the behavior of verified MIR.
  The [baseline validator](../tools/arm64-port/M7-validate/) checked all 78 linked
  functions from six test libraries in one signed image. They cover arithmetic, bitwise operations,
  comparisons and [min/max branches](../tools/arm64-port/M7-validate/Select.antt)
  at four unsigned widths. In the [two-call example](../tools/arm64-port/M7-two-calls/),
  the first call turns 40 into 41 and the second returns 42. The validator checks
  both [return addresses and the intermediate value on the stack](../tools/arm64-port/M7-validate-two/).
  The [typed check](../tools/arm64-port/M7-validate/#native-mir-check) matches the
  [retained proof files](../tools/arm64-port/M7-replay/), checks
  [branch relocations](../tools/arm64-port/M7-rto-call/) and reproduces the signed file.
  A [fresh verdict replay](../tools/arm64-port/M7-verdict-replay/) reproduced
  the exact MIR and all 76 generated proof modules in the six-library build.
  For supported direct calls, the validator exhibits a return and proves that
  [every successful MIR run](../tools/arm64-port/M7-unique-return/) returns
  the same byte without emitting events. The [startup proof](../tools/arm64-port/M7-validate/Final.antt)
  connects that byte to the Mac exit status under explicit loader, stack and Darwin assumptions.
  Stack exhaustion remains possible.
  A [proved ARM64 baseline](../compiler/backend/arm64/README.md), adapted from
  [roscopeco/rattle](https://github.com/roscopeco/rattle), now sits beside the compiler. Its theorems cover what our
  baseline generator's specification asks for: such code does on ARM64 what its MIR says, as one thread sees it. ARM64's
  own rules for the order of memory between threads are assumed there, not proved (M7.4). That the generator's own functions, the runtime's and the tables' meet their specifications is proved for ARM64 too. The
  compiler now writes its code with the encoder that they cover, and each routine of the runtime is proved to be made of words that the
  model has a meaning for. `codegen`, which puts whole programs together, has an accepted theorem for ARM64 too, about each function in an
  image of less than 2 GiB, programs with real calls and the default table space included. It is about the file of the linker for Linux, and not yet about a
  Mac file. **It isn't a proved program yet** either way: what the runtime's routines do isn't proved (M7.6).
  Quick has a proved encoder too, in a build with `--proved-quick`. A build without options has no Quick: its development builds use the
  baseline. Native O3 in a build with `--proved-quick` has one as well. `--compact`, `--quick-arm64` and the older O3 builds (`--m6-…`) still use
  the older encoder, which isn't proved, and a compiler built with one of those has it for the baseline too.
  **A known fault in the older encoder, also in the release of 23 December:** it writes no barrier after a compare-exchange that fails. By Arm's
  rules another thread may then see an earlier load as if it came after what follows the exchange, which Rattle's memory model doesn't allow for a
  sequentially consistent exchange. We tried the case on an M1 and an M3 Pro and never saw it, which doesn't show that it can't happen. The
  repair is written and is being checked. The proved encoders write the barrier.
  **More to read than in the original:** there, a reader can skip every crate's `lemmas/`, and a test (`compiler/lemmas_test.sh`) checks that no spec
  or contract uses a definition from there. It passes in the original and fails on our port, for ARM64 and x86-64. No proof is wrong because of it. But some definitions
  under `lemmas/` are part of what our theorems and contracts say, for whole programs, O3, Quick and the assembler. Whoever reads the specs must read
  [these](../compiler/backend/arm64/README.md#definitions-to-read-under-lemmas) too, with the definitions that they use. It is to be fixed before the next release.
  All eight areas have partial results. The general proof remains open.
  See the [proofs, remaining work and test commands](../tools/arm64-port/M7/README.md).
  - [x] **M7.1 — Instructions.** Define the semantics of every ARM64 instruction the
    backend emits and prove that its encoding implements those semantics. It says nothing of whole programs, which is what M7.2 to
    M7.8 are about. All three generators are done:
    - [x] **Baseline generator.** Each ARM64 word that it writes comes from a proved encoder.
      [One theorem](../tools/arm64-port/M7-follows/README.md) shows that the words for the integer, float, vector, memory and call
      forms keep the original's processor contract. The compiler uses that encoder, which is roscopeco's with our changes, unless
      it is built with an option that needs the older one.
      - **Checked from nothing on GitHub**, 24 December, commit `1b04eb2c5`:
        [1349 steps in 29 jobs, none reused](https://github.com/punnerud/rattle-mpe/actions/runs/51511820075), for ARM64 and x86-64.
        The proofs refused 32 wrong versions of the code and 6 of the processor model, a Mac refused 27 of the model, and 8 controls
        were accepted. GitHub shows that run as failed, for two faults in our lists and none in a proof: the second checker lacked
        two rows, and the plan lacked 21 of the versions that the Mac refused.
        **Only 14 of the 32 refusals show that the version is wrong**, as the proofs are now, and 12 in that run: 9 at the changed function's
        contract, 4 at a claim and 1 at what the word means. The other 18 show nothing, most of them because a lemma still spells the old
        word. The refusals of the 6 processor models haven't been read by this rule yet. We found that on 24 December, after the box was
        ticked, from the same versions' texts on an M1, and are rewriting the 18.
        **Two of the rewritten ones are accepted, so these theorems don't catch them**: a plain load (`LDUR`) in the place of an atomic one
        (`LDAR`), and a barrier that runs when a compare-exchange succeeds instead of when it fails. We expect the same of a missing barrier
        there and of a plain store for `STLR`. For one thread they give the same values, and one thread is all that these theorems are about.
        The code has the right instructions. That they are needed is for M7.4 to prove, and until then a mistake there would get past the proof.
      - **AnTT's second checker**, which has no elaborator, then read those proofs again with two kernels: 42 theorems, and none of
        them rests on an axiom. GitHub's [run 51534220886](https://github.com/punnerud/rattle-mpe/actions/runs/51534220886) on
        `50a023d8d` accepted all the proofs and stopped at two rows of our list, since M7.1 had changed what `runtime` and `hosted`
        state. We compared both statements with the earlier ones, premise by premise, read each definition that had changed under
        the other rows, and corrected the two. The whole check then passed on an M3 Pro, on the proofs from GitHub, and it refused
        the wrong ones that it has to refuse.
      - **Tests.** The original's series gives the recorded result in all 949 baseline rows: 902 pass, 28 are skipped and 19 fail.
      - **Size and speed.** Finished programs are 1.6 to 1.9 times as large as with the older encoder of the release of 23 December,
        and took 15 to 52 % more cycles in seven programs. The next release waits until that is better.

      This box is about words with a meaning. Not in it: what the runtime's routines do with their words (M7.6), the order that other
      threads see (M7.4), that a linker's stub leads to its function (M7.7), and the runtime's C code. The model of the processor is
      trusted, and [compared with real chips](../compiler/backend/arm64/README.md#what-is-assumed).
    - [x] **Quick.** Each ARM64 word that it writes comes from its own proved encoder, in a compiler built with `--proved-quick`. A
      function with a form that has no proved words gets the baseline's code.
      **The released compiler of 23 December has the older Quick, which isn't proved.** The next release is built with `--proved-quick`.
      - **Checked from nothing in one piece**, on an Apple M1, 24 December, commit `f82b3df69`, with an empty store: contracts for 96
        crates, and theorem and typing for the 41 with code that ours reaches. x86-64's proofs of the four crates of Quick that we
        changed were accepted too, with a store of earlier results.
      - **Checked on GitHub too**, on the same commit, in [run 51555847911](https://github.com/punnerud/rattle-mpe/actions/runs/51555847911):
        accepted, 678 steps in 25 jobs and no faults. None of Quick's own steps was reused. The baseline's part took 219 steps from
        the baseline's run above, and the compiler and AnTT came from there too. GitHub shows it as failed, as it does each run of
        only some parts.
      - **Wrong variants: 35 were refused on GitHub, without reuse, but only 22 of those refusals show that the variant is wrong.** 13 are at a
        claim, 8 at the changed function's own promise and 1 at which instruction the word is. The other 13 show nothing: nine were refused
        only because a lemma still spells the old text, and four because a name in the proof was gone. We found that on 24 December, after
        the box was ticked, and have rewritten them. The latest check on GitHub, below, refused all 42 on the list at that time, and all count.
        None was accepted, and the theorems don't rest on them. A control was accepted, as it should be.
      - **AnTT's second checker** read the terms of the M1's check again with two kernels: 32 theorems, 23 of Quick's and 9 that it
        shares with O3. None of them rests on an axiom.
        It read the terms of GitHub's run too, on an M3 Pro, with the same result: both kernels accept all 32, and no statement differs.
      - **Tests.** With the compiler built from `98afe3731`, the original's series gives the recorded result in all 960 rows: 913 pass, 28 are skipped and 19 fail. Four of the 19
        fail for another reason than on record: three need more memory than macOS gives a program, and one, with over 2 GiB of code,
        wasn't compiled in 20 minutes. Two Macs at GitHub built the same compiler and library, byte for byte, as each other
        ([run 51550530888](https://github.com/punnerud/rattle-mpe/actions/runs/51550530888)).
      - **Size and speed: programs are larger and much slower than with the released Quick.** Measured with the same compiler. zlib's `compress` has 760,896 bytes of code
        against 204,576, and `decompress` 320,784 against 153,456. In two measurements `compress` took 8 and 11 times the cycles at level
        1, and 11 and 18 times at level 6. `decompress` took 8 and 11 times, and three small programs 1.3 to 3.1 times. All were faster
        than with the proved baseline, and the code is about half its size. Building takes the same time, within 2 %. The next release
        waits until this is better.
      - **Left to the baseline:** 35 functions of `compress`, which are four fifths of its difference in size and take nearly all of
        its time, and 16 to 20 of about 660 functions in two compiler tests. Among them are those with an atomic addition, since later
        code may read the flags that x86's addition sets, and `LDADDAL` sets none. The atomic forms that Quick writes are `LDAR`, `STLR`,
        `SWPAL`, and `CASAL` with a barrier where it fails.

      Not in this box:
      - 47 modules of 8 crates aren't read for ARM64, 11 of them among `flat`'s 1318. Each is
        [named, with what stands in for it](../compiler/backend/arm64/README.md#what-quick-leaves-out).
      - The theorems of five crates (`flat_ir`, `static_loads`, `mir_library`, `specializer` and `flat`) have premises about hidden fields of
        library types. Only a program's verdict supplies those. No verdict has been made for the compiler on ARM64, so there they
        are assumed.
      - That folding reads of constant statics keeps what a program does, and that the finished program joins the right functions (M7.8).
      - The order that other threads see (M7.4). Of an atomic access it's shown what it does for one thread. The processor's model is
        trusted, as for the baseline.
    - [x] **O3.** The original's O3 passes choose the instructions, and each ARM64 word that comes out of them is from a proved encoder: the
      words of an instruction do what the passes' own proofs take it to do. The pass that puts the function together is proved too: each
      branch, table entry and address reaches its place, and no flag that is read later is lost. This holds for native O3 (`object -O3` and
      `build -O3`) in a compiler built with `--proved-quick`. In `build.sh --o3` LLVM writes the code, and no proof here covers it.
      An instruction without proved words refuses its whole function, which then gets Quick's code, or the baseline's if Quick refuses it too.
      - **How much gets O3's code.** The library and zlib have about 35,650 functions. O3 writes about 33,000 of them, Quick 539 and the
        baseline 2,096. That says little of a finished program, as most of those functions aren't in it. zlib's `compress` has 658:
        16 are the baseline's and 25 Quick's. But the 16 are the large ones that do the compressing. They are **57 % of its code**, and at
        level 6 they take 98.6 % of its time (one profile, on an M3 Pro).
      - **Size: programs are much larger than with the released Quick.** `compress` has 752,176 bytes of code, against 204,576 from the
        released Quick, 760,896 from the proved one and 1,567,792 from the proved baseline.
      - **Speed: in most programs O3's are still much slower than the released Quick's**, which isn't proved. In `numbers` they are slower than the
        proved Quick's too. Millions of cycles on an Apple M1, the median of 15 rounds, with two or three other jobs
        beside ([measured](../compiler/backend/arm64/performs/o3-times.measured.json)):

        | Program | O3 | Proved Quick | Released Quick | O3 against the proved Quick | O3 against the released Quick |
        | --- | --- | --- | --- | --- | --- |
        | `numbers` | 2,642 | 1,069 | 545 | **2.47** | **4.8** |
        | `compress`, level 6 | 2,861 | 3,275 | 202 | 0.87 | **14.2** |
        | `decompress` | 251 | 312 | 37 | 0.80 | **6.8** |
        | `trees` | 341 | 474 | 148 | 0.72 | **2.3** |
        | `compress`, level 1 | 75.5 | 630 | 72.4 | 0.12 | 1.04 |
        | `atomics` | 1,772 | 1,773 | 1,774 | 1.00 | 1.00 |

        `atomics` takes the same time with each, so it says little. The cause: one instruction without proved words sends the whole function,
        with all that is inlined in it, to Quick or the baseline. In `numbers` that is all of `main`. The next release waits until this is better.
      - **Checked from nothing on GitHub**, 24 December, commit `5f1f21c37`, which has the baseline, Quick and O3 together, for ARM64 and x86-64:
        [run 51574876837](https://github.com/punnerud/rattle-mpe/actions/runs/51574876837). All 2013 steps in 46 jobs were accepted,
        and none was reused. 637 of them are O3's: contracts, the theorem and typing of its 15 crates, and what the next two points say.
        Seven of the 15 have code. The other eight are lemmas that those rest on.
        28 of the steps compare the processor's model with a real processor. No Mac was free for them at first, so GitHub ran those again. The model
        agrees with GitHub's Mac and with an M3 Pro here (macOS 26.7.2) in all 13500 cases, and each refuses 27 wrong models. That is a test,
        not a proof. The verdict names the crates that are accepted in part, and what is left out of them.
        O3's and Quick's steps were also compared with an earlier run that had a store: 713 have a counterpart there, and it had taken 704 of
        those from its store. The other 337 were accepted on GitHub all the same, and only the comparison lacks them.
      - **Wrong variants: 239 were refused, but only 151 of those refusals show that the variant is wrong.** 63 are at the changed function's
        postcondition, 70 at a claim about what the instruction does or needs, and 18 at which instruction the word is. The other 88 were
        refused only because a lemma still spells the old word, which shows nothing. We found that after the box was ticked. They have been
        rewritten since. On a Mac, partly with the proof store, each was then refused for a reason that shows the mistake, and GitHub hasn't run
        them yet. No wrong variant that these theorems should catch was accepted, and the theorems don't rest on them. Two controls were accepted, as they should be.
      - **AnTT's second checker** read O3's theorems on GitHub too, with two kernels: 23 theorems, none of them on an axiom.
      - **Tests.** Of 921 of the original's tests with native O3, 900 pass and 21 fail. 19 of these fail with the baseline too. The other two,
        `ffi/reserve` and `ffi/chosen_reserve`, differ from the baseline: they recurse without end and have to run out of stack, and O3 makes
        that recursion a loop, so they never end. The pass that does it is the original's, for x86-64 too. The original doesn't run these
        two at O3, and we haven't on x86-64.

      Not in this box:
      - 13 modules of the original's proofs, all about x86's bytes, processor and linker stubs. No word that O3 writes rests on one, and
        [each is named, with what stands in for it](../compiler/backend/arm64/README.md#what-o3-leaves-out).
      - The theorems of the six crates `arm64_performs`, `o3_emit`, `to_mid`, `o3_passes`, `o3_pipeline` and `o3` have premises about hidden fields
        of library types, as Quick's have. No verdict has been made for the compiler on ARM64, so there they are assumed.
      - What the program means as a whole: that the passes on MIR keep it, and that the finished program joins the right functions (M7.7, M7.8).
        27 crates of the compiler have code, rest on a file of ours, and have a theorem that is checked for x86-64 only. They are
        [named here](../tools/arm64-port/M7/UNCHECKED.md), and the step that sends a refused function to Quick is in one of them.
      - The order that other threads see. O3's theorems are about one thread, and of an atomic access they show what it does for that thread.
        **So they don't catch a compare-exchange without its barrier:** we tried that variant, and it's accepted. The code has the barrier.
        That it's needed, and enough, takes a proof of its own, M7.4, which is open. The processor's model is trusted, as for the baseline.
      - Loads, stores and arithmetic with memory haven't been compared with C on as many inputs as the rest.
      - O3 uses no vectors of 256 bits, as on an x86-64 processor without AVX2. A constant takes four words, for now.

      **The proof found a fault.** The wrapper of a shared generic function read the first slot of a table that another thread may be filling, with a
      plain load. On ARM64 a later slot could then be read as empty. It is `LDAR` now. A C program with those instructions saw it 36,234
      times in 1,018,310,656 reads with the plain load, and not once in 911,753,260 with the new one. No test had shown it. The original
      is right on x86-64, which keeps loads in order.

    [Encoder inventory](../tools/arm64-port/M7-inventory/) and [instruction proofs](../tools/arm64-port/M7-steps/README.md)
  - [ ] **M7.2 — MIR lowering.** Prove that each MIR operation and control-flow edge
    preserves values, observable effects and traps when lowered to ARM64.
    `arm64_implements` proves it for the code that [our baseline generator's specification](../compiler/backend/arm64/README.md#what-is-proved)
    asks for, with an example program that meets every premise, and the generator's own functions are proved to write
    such code. `codegen`'s theorem carries this to whole images of less than 2 GiB: once the file is loaded and started, each function's code does
    what its MIR says. That is the baseline's part of this box, and the compiler uses the encoder of the proof. Open: Quick and O3
    have to be covered. The limit of 2 GiB is a premise of
    the theorem. The compiler refuses Mac programs of that size too, but the theorem also counts 24 bytes for each pointer in a static. So smaller programs with
    very many pointers build, and nothing here covers them.
    The theorem's own statement is still about an ELF file that Linux loads, which the Mac compiler doesn't
    write. The linker for Linux checks each branch by its own distance, as the one for macOS does, so a program with calls of 128 MiB's reach is covered with any
    table space, as long as each of its branches reaches its target.
    M7.6 says what a statement about Mac files takes.
  - [ ] **M7.3 — Registers and calls.** Prove register allocation, spills, stack alignment,
    argument passing, register preservation and return behavior.
    The theorem for our baseline generator's specification includes calls, the stack and its fixed registers, with the call sequence that
    the compiler writes. For native O3, `o3_passes`' theorem is accepted
    for ARM64: a function of Low with its registers allocated refines the graph that the passes were given. The search for registers
    isn't trusted, and `check_alloc` checks what it finds.
    [Two linked calls](../tools/arm64-port/M7-arguments/) exercise integer
    and mixed arguments across registers and the stack.
  - [ ] **M7.4 — Memory and concurrency.** Prove loads, stores and bounds checks.
    Relate atomic operations and thread synchronization to the ARM64 memory model.
    In [the proved baseline](../compiler/backend/arm64/README.md#what-is-assumed), the proofs let only the assembler's
    locked instructions, `LoadAcquire` and `StoreRelease` stand for an atomic access, and lemmas show that their words
    are SWPAL, LDADDAL, CASAL, LDAR and STLR. The final theorem doesn't say so itself: its model of the processor would
    also let a plain LDR or STR make such an access. The order that the instructions give is assumed as a part
    of the CPU model, which itself runs one thread. Still open: that a thread sees the fixed words of a shared table
    in order, and the runtime's locks.
    [Indexed loads and stores](../tools/arm64-port/M7-addressing/) cover four addressing modes.
    [Exclusive access](../tools/arm64-port/M7-exclusive/) models one address and width.
    [Atomic increments](../tools/arm64-port/M7-fetch-add/) and
    [acquire/release visibility](../tools/arm64-port/M7-rmw-sync/) cover selected operations.
  - [ ] **M7.5 — Linking.** Prove that [relocations](../tools/arm64-port/M7-relocations/README.md)
    and Mach-O layout preserve code and resolve targets correctly at the loaded address.
    Open: `with_macos_runtime` and `with_hosted_macos_runtime` in `codegen`, which add the runtime to a Mac program, have no contract.
    An [offline branch layout test](../tools/arm64-port/M6-layout/) checks
    short and long jumps against exhaustive choices on small inputs.
    [Displacement proofs](../tools/arm64-port/M7-relax/) cover simultaneous edits.
    [Object layout](../tools/arm64-port/M7-rto-layout/) covers two text batches,
    including the function addresses after rebasing and binding.
    The [object format](../compiler/backend/object/)'s and the [linker](../compiler/backend/link/)'s own
    specifications now describe the ARM64 relocations, page sizes and reach. The linker's x86 theorem is accepted in full,
    and so are those of the baseline code generator, the runtime and programs that call C. The object format's
    theorem is accepted too. [What writes Mach-O files](../compiler/backend/macho/README.md) is a crate of its own,
    and its theorem is accepted: its functions meet their contracts, so no input file makes one panic or reach outside its memory. The theorems of
    `cli` and `rattle` rely on that. It doesn't say that the file holds the program, which is only compared with Apple's `ld`. The compilers released before this had an unproved writer. The contracts of all 210 crates of the compiler are accepted. The proved ARM64 baseline uses the same linker, object format and runtime. Of the theory about how the runtime is loaded and run, `runtime_theory`, 42 of 72 modules are checked for ARM64. They are lemmas for other theorems, and the crate has no function of its own. [The other 30](../compiler/backend/arm64/README.md#what-is-left-out) are about x86 and Linux's start and routines, and its main theorem is one of them. For the baseline, [`macho_image`](../compiler/backend/macho/image/README.md) writes
    signed executables from the linker's layout, with a proof of what the file holds. The compiler doesn't use that writer yet.
    The x86 theorems of `resolve` and of `adapters`, the code between C and Rattle, are accepted again after the port broke them.
    For the release of 2026-12-23 the 13 main x86-64 theorems, those of the 8 crates below them that the port changed, and ARM64's were checked from nothing, with the compiler's `typing` step after each. 175 more crates with a theorem, which the port hasn't changed but for the list of targets, weren't run again, nor were the 96 in test folders.
    **The first full check on GitHub** passed on 2026-12-24, from nothing: [865 steps in 17 jobs](https://github.com/punnerud/rattle-mpe/actions/runs/51455722352), of commit 30df9766d.
    It accepted the ARM64 theorems of 22 crates for the proved baseline and the x86-64 theorems of the 13 main crates, with the contracts they need and the `typing` step after each.
    It refused 17 wrong variants of the ARM64 baseline and six errors in the model of ARM64. It doesn't cover what the compiler itself writes for ARM64, nor the compiler that we ship.
    For ARM64, `assembler` (31 of 32 modules) and `x64_linking` (14 of 28) are accepted in part. `macho` had no theorem at that commit. The x86-64 theorems of the other crates weren't run.
    **The latest check on GitHub**, 24 December, of commit c41dd63d3: every proof step is accepted, for the baseline, Quick and O3 on ARM64 and for x86-64.
    It is put together: steps that [a run on commit 48c848af1](https://github.com/punnerud/rattle-mpe/actions/runs/51622051167) had proved from nothing were reused, and [the second run](https://github.com/punnerud/rattle-mpe/actions/runs/51649530042) checked the rest.
    The code and the proofs here have changed since c41dd63d3, so this check isn't of this version. Its proofs are accepted on our own Macs, with stored results
    ([x86-64](../compiler/backend/arm64/darwin/README.md)). GitHub has still to check this version.
    A full run from nothing on one commit comes before the next release. **Neither run is green**, because of wrong variants, which have to be refused. No proof step was refused, and no wrong variant was accepted but those below.
    - In the first run, five jobs with wrong variants failed because the variants were badly written: `arm64-wrong` 1, 2, 3 and 4, and `o3-wrong` 6. They were rewritten and passed in the second.
    - In the second, `o3-wrong` 10 is red. Its variant "a store of a 16-bit constant writes 32" was refused, but our script read only the first error, and that one doesn't show the false claim. The second does. The script reads every error now, and counts this one.

    | Wrong variants, second run | Refused, and the script counts it | Refused, not counted | Accepted, since the theorems say nothing of order |
    | --- | --- | --- | --- |
    | Baseline | 43 | 0 | 4 |
    | Model of the processor | 6 | 0 | 0 |
    | O3 | 356 | 1 | 1 |
    | Quick | 42 | 0 | 0 |

    Three of the baseline's 43 show only that a premise is used.
    **What it doesn't show:** two things are accepted that a proof of memory order would refuse: a compare-exchange without its barrier, and a plain load in the place of `LDAR`.
    These theorems are about one thread. The order between threads is M7.4 and isn't done.
    The original's `lemmas_test` fails on the port. No proof is wrong because of it, but some definitions under `lemmas/`, which that test lets a reader of the specs skip, are part of what our theorems say.
    AnTT's record of its Miri run is out of date: the unsafe code of the proved kernel got macOS's `mmap` numbers after it was made. Miri has to run again, and it stands in for `mmap`, so it won't check those numbers for Linux or for macOS.
  - [ ] **M7.6 — Darwin and FFI.** Specify the [Darwin calls](../tools/arm64-port/M7-darwin/README.md),
    error paths and foreign-call contracts. Prove the wrappers against those contracts
    and list the assumptions about external code and the OS.
    [Linked adapter proofs](../tools/arm64-port/M7-hosted/) cover nine
    integer arguments and mixed-width stack slots. [Import pruning](../tools/arm64-port/M7-crossings/)
    covers shared symbols and thread cleanup dependencies.
    [Startup calls](../tools/arm64-port/M7-startup-stubs/) follow 27 call sites
    through library stubs to the named imports. The system supplies the addresses.
    That proof and those about the start's C helper aren't checked today: clang's helper has another layout, and
    [M7-validate](../tools/arm64-port/M7-validate/) then assumes the full helper contract.
    A [model of macOS](../compiler/backend/arm64/darwin/README.md) says what `dyld` and libSystem do, with its
    assumptions listed and numbered. The start code is proved from the file's entry point to `_exit`.
    **What is proved of a whole program there:** by `program_follows`, the process of a linked program does only what its source allows,
    from the file's entry point on, if the source itself allows no fault. The program is one that our baseline generator compiled, and it may end, call `read` and `write`,
    whose errors are told with Linux's numbers, map and unmap pages, and start threads, wait and wake. Any other system call, arguments, the
    environment and a thread local that is aligned to more than 4 KiB are outside. `threaded_program_follows` says it of a small program that is linked with the routines for pages and
    threads, and `threaded_program_runs` that a file, a process and a system exist that meet every premise. That program starts no
    thread itself. What the routine that starts one does is also proved by itself, for the thread that calls it and for the new one (`does_kept_spawn`).
    The theorems about a whole program have these limits:
    - **With threads it's no claim about a Mac yet.** The model lets threads see each other's stores in the order that x86 promises, and an ARM64
      processor promises less (M7.4).
    - **Calls to and from C aren't covered.**
    - **The compiler doesn't write its programs this way yet.** The programs of the compiler that we ship start and make their system calls through the runtime's C code.
    - **How large a new thread's stack in libSystem is isn't said.** The proof assumes that it has room for the few calls that our routine makes there. C on a thread needs
      more. Next, our routine is to ask for a size with `pthread_attr_setstacksize`, so that the size is something we give and
      not something we assume.
    A program that C doesn't call spawns without thread attributes, so nothing has to be assumed of those.
    Open: a program that C may call still spawns by our C, `rattle_darwin_spawn_beside`, which uses them.
    Open: `codegen`'s theorem ends at a file for Linux. Most of what is needed for a Mac file exists. `macho_image` has a
    proved statement about the file that it writes of any objects, `IsLinked`, and the model of `dyld` says what such a file is once it is
    loaded. These can take the place of the ELF file, of Linux's loader and of `CanLink`. `codegen`'s proof shows on its way that the
    objects hold the program's code and statics, which is what a theorem about a Mac process asks of the compiler. Three
    things are missing: a contract for `with_macos_runtime`, saying that the start code, the traps and the routines are in the objects;
    a statement of `codegen` that ends at the objects and not at the file; and a compiler that writes its programs with `macho_image`.
    - [ ] **What a call from C keeps.** C calls our code at the program's start, in a new thread, through a callback and to
      drop a thread's locals. After each, x19 to x29, sp and the low halves of v8 to v15 have to be as before. No proof says so
      yet: the runtime's contracts count the words of these routines and say that each has a meaning, not what they do.
      A fault showed the gap. None of the four saved v8 to v15, and every proof was accepted. The baseline never uses
      those registers, but the new Quick does, and `beside-c` then failed. They are saved now, and
      [`float-callbacks`](../tests/rattle-mac/float-callbacks/src/main.rt) tests it.
      - [ ] The frame: its exact words, run on the processor's model, give those registers back if the frame's memory and
        x22 are untouched in between.
      - [ ] The whole way in: what runs in between leaves both alone, for each of the four.
  - [ ] **M7.7 — Optimizations.** Prove that Quick and O3 rewrites, instruction selection
    and fallback paths preserve behavior. An [ARM64 target](../tools/arm64-port/M7-o3-target/)
    for the original's O3 passes reuses their proofs unchanged, up to the checked register
    allocation, for integer sums, comparisons and branches. Two small functions are [proved down to their
    ARM64 words](../tools/arm64-port/M7-o3-target/). The native emitter is proved now too, as M7.1's O3 box says. Open:
    the passes on MIR that come first, and the way from a function's code to a whole program.
    Extend the [arithmetic proofs](../tools/arm64-port/M6-proof/README.md)
    to the emitted instructions. [Assembler examples](../tools/arm64-port/M6-lookup/#finding-field-insertion-in-the-original-assembler)
    show how to find a candidate in Clang output and check the corresponding
    [bit insertion](../tools/arm64-port/M7-insert/) or [bit clear](../tools/arm64-port/M7-bic/) rule in AnTT.
  - [ ] **M7.8 — End-to-end proof.** Compose these results from the exact MIR accepted
    by the verifier to the linked bytes and their execution. State the trusted assumptions
    and identify which backends the theorem covers.
    [Two small programs](../compiler/backend/arm64/darwin/README.md) are proved whole, with our baseline generator
    and roscopeco's encoder:
    from the bytes of the Mach-O file, through loading and start, to the exit status that their MIR gives.
    The proof is about every file that our linker and `macho_image` make of them. The encoder that the compiler uses isn't in it,
    and neither are programs that call the system for anything but their end.
    For Quick and O3, the crates that turn proved functions into a program (`specializing`, `specialized` and `backend`)
    aren't checked for ARM64: their statements are about an x86 process on Linux. So it isn't shown yet that the right
    functions are joined, also where one generator hands over to the next, or that statics and thread locals start right.
    Nor is it shown for ARM64 that folding reads of constant statics, which runs before Quick,
    [keeps what a build does](../compiler/backend/arm64/README.md#what-isnt-shown). It's proved which reads it may replace, and by what.
    In all, [27 crates](../tools/arm64-port/M7/UNCHECKED.md) have a theorem that is checked for x86-64 only, among them the passes
    that optimize MIR.

### Before calling the Apple Silicon port complete

- [ ] **Upstream tests**. Run the [original suites](../tests) on Apple Silicon.
  Publish pass, fail and skip counts by suite. Explain each Linux-only exclusion.
  Over all variants, 3,727 rows pass, 52 fail, 102 are skipped and 165 haven't run, each with a
  [count and reason](../tools/arm64-port/upstream-tests/COUNTS.md).
  Of the 953 native program and crate tests, 902 pass with the baseline compiler and 902 with the dev compiler.
  19 fail and 28 are skipped with each, nearly all because they need Linux or more than 2 GiB of memory.
  The interpreter has six of libSystem's functions, enough for all 726 upstream programs that it can run with macOS's std.
  A program that calls any other stops with that function's name.
  Of 921 of those tests with native `-O3`, 900 pass and 21 fail, 19 of them with the baseline too.
- [x] **Everyday development**. [60 local checks](../tests/rattle-mac/development/)
  covered clean, incremental and watch builds, dependency and contract edits,
  compiler changes, diagnostics and rejected proofs.
  A [live session](../tools/arm64-port/M6-incremental/) reran one four-function
  MIR batch after an edit in a 1,024-function fixture. A separate
  [single-body experiment](../tools/arm64-port/M6-patch/) reproduced
  clean MIR byte for byte after an edit and rollback.
  [Contract edits](../tools/arm64-port/M7-proof-edit/) test proof reuse by crate.
- [ ] **Darwin and FFI**. Run the proved and unproved comparisons in CI. Cover process
  exit, socket data transfer and thread cleanup. Check both consumers of a multi-crate archive in CI.
- [ ] **Compatibility**. Check the oldest supported macOS and M1 hardware, plus current
  SDKs. Verify architecture, deployment target, linked libraries and code signatures.
  Known difference: the language's pages are 4 KiB and macOS's are 16 KiB, so `unmap_pages` leaves a page mapped
  that is [only partly in its range](MACOS-STD.md#differences-from-linux). Until 2026-12-23 it unmapped such a page
  whole, with memory that the program still used. A page size that belongs to the target comes after M7.
- [ ] **Releases**. Reproduce the compiler from a clean bootstrap. Test the exact release
  and [Homebrew package](https://github.com/punnerud/homebrew-rattle) on a clean Mac,
  then upgrade from the previous version and rebuild a project with an existing cache.
- [ ] **Programs of 2 GiB or more**. Not started; it comes after M7. macOS can't start one, so the
  compiler refuses it. Several files of less than 2 GiB each are the choice for the largest programs.
  One file of almost 4 GiB may be possible with our own linker, a higher load address and the code
  between two halves of the data. That is [an idea](../tests/rattle-mac/large-programs.md#if-larger-programs-are-wanted), and nothing of it is built.

[Mac release plan and completion criteria](ARM64-MACOS.md#when-is-the-mac-port-complete)
