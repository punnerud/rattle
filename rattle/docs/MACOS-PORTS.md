# Choosing a Rattle port for Apple Silicon

We reviewed the other ports on 21 December 2026, and roscopeco's again and qubitpage's for the first time on 24 December.
For those two we read their own documentation, not all of the code. These are independent community projects.
We checked the linked sources and release notes. On 25 December we also
[ran two of them](#local-runs-of-two-other-ports) on the same test programs
as this fork's release. We have no common performance benchmark for these ports.

## Apple Silicon comparison

✓ means documented support. Only results marked **Run** were exercised locally. “Partial” identifies
a specific limit. A dash means we could not confirm the feature in this review.
Source builds can include features absent from downloadable releases.

| Capability | [This fork](ARM64-MACOS.md) | [xymoxy](https://github.com/xymoxy/rattle/blob/56851a6e2a8ea85f0f665974ccb8fa28019a349d/README.md) | [roscopeco](https://github.com/roscopeco/rattle/blob/cb28981dcc34a01d8035333fde5a26f67d647afd/rattle/compiler/backend/arm64/README.md) | [jiayaoqijia](https://github.com/jiayaoqijia/rattle-arm/blob/6f643b6323fa82343b125f7f9de2774684f40852/README.md) | [qubitpage](https://github.com/qubitpage/rattle-windows/blob/31a6c67d5a6d033e9030105f54adb5ca9afe2735/README.md) |
| --- | --- | --- | --- | --- | --- |
| Mac code generation | Rattle ARM64 | Rattle ARM64 | Rattle ARM64 on `arm64-verified` | C via Clang | Upstream's x86-64 code, translated to ARM64 when linking |
| [Homebrew compiler and standard library](https://github.com/punnerud/homebrew-rattle#run-your-first-program) | ✓ | — | — | — | — |
| Byte-identical rebuild | [Run · Full CLI, stages 2–3](../tools/release/CHECK-FIXPOINT.md#local-result) | Reported, full compiler stages 3–4 | Reported, full compiler with no C or LLVM in it | — | — |
| Built-in signed Mach-O linker | ✓ | ✓ | ✓, for Rattle programs | — | ✓ |
| What writes Mach-O files | Not proved in the shipped compiler. The opt-in `macho_image` is [proved to write what its format says](../compiler/backend/macho/image/README.md) | — | [Reported](https://github.com/roscopeco/rattle/blob/cb28981dcc34a01d8035333fde5a26f67d647afd/rattle/compiler/backend/arm64/README.md): proved to give the file that its specification names, and that the loader, as modelled, puts the program in memory | — | [Reported](https://github.com/qubitpage/rattle-windows/blob/31a6c67d5a6d033e9030105f54adb5ca9afe2735/docs/proof/README.md): the linked code is checked for each file. Loading on macOS is tested |
| The standard library's macOS calls | With `--prove`, Linux's calls through a trusted C shim. Otherwise libSystem directly, tested and not proved | — | Proved signatures from a table compared with Apple's headers | — | Its own layer over libSystem. What each call does is tested |
| Native ARM64 `-O3` | [Opt-in](../tools/arm64-port/M6-native/), with baseline fallback. With `--proved-quick`, every instruction comes from a proved encoder. That a whole program keeps its meaning isn't proved yet | MIR passes for executables, fallback allowed | All of upstream's optimizer, with `--unproved`. Its proof has begun | — | ✓, upstream's x86-64 optimizer and then the translation |
| Mac library output | [Static for C and Rust, dynamic for C](../tools/rattle-mac/README.md#dynamic-library) | [Dynamic](https://github.com/xymoxy/rattle/releases/tag/v0.1.4-arm64-macos) | — | — | A program held in a library |
| MIR verification | ✓ | ✓ | ✓ | ✓ | ✓ |
| Baseline ARM64 correctness | In a source build, [each function's code does what its MIR says](../compiler/backend/arm64/README.md), with roscopeco's generator and our encoder. The December 23 download still has an older encoder that isn't proved | — | Each function, through the compiler's own link step, under model assumptions | — | Reported: Z3 and Bitwuzla compare each finished file with the proved x86-64 code. This is outside AnTT |
| Several threads on ARM64 | Being proved. Nothing yet for a finished program | — | Open | — | Reported: proved to show nothing that x86-64 wouldn't |
| Full proof through macOS execution | Open | — | — | — | — |

## Local runs of two other ports

43 of Anthropic's test programs, chosen before any result, on one M3 Pro Mac.
We compared output and exit status with the originals for x86-64 Linux. We
checked no proofs, and these runs say nothing about speed.

| Port and revision | How we ran it | Level | Same output and status | Same output, other status | Other output | Not built |
| --- | --- | --- | --- | --- | --- | --- |
| This fork, release `2026-12-23c` | As released | Baseline | 41 | 0 | 1 | 1 |
| [jiayaoqijia 6f643b6](https://github.com/jiayaoqijia/rattle-arm/tree/6f643b6323fa82343b125f7f9de2774684f40852) | Front end built by this fork, their `mirc`, Clang | `-O2` | 31 | 0 | 1 | 11 |
| [qubitpage 31a6c67](https://github.com/qubitpage/rattle-windows/tree/31a6c67d5a6d033e9030105f54adb5ca9afe2735) | Sources built by this fork | No `-O3` | 36 | 5 | 1 | 1 |
| | | `-O3` | 35 | 5 | 1 | 2 |

- The one other output is `net/options` in each case. macOS refuses its multicast send.
- The five other statuses are panics: qubitpage documents status 101 for them on macOS.
- This fork's one program not built is `extend_impls`, run as a single file. It
  builds and matches through a crates file. jiayaoqijia refuses it the same way;
  we did not try a crates file there.
- The other programs not built passed our 40 minute limit. Both ports' compilers
  were built by this fork without optimization, on a busy Mac, so this says
  nothing about their own builds. For jiayaoqijia we also added the Mac target
  to one generated file.
- qubitpage reports 464 of 466 programs the same on an M4; we did not repeat
  that. We did reproduce its `linked.py` result for one program, at both levels.
- jiayaoqijia reports 906 test programs passing; we did not repeat that.

## Evidence by project

Each date records our review of a specific revision. **Source** means we inspected
the implementation. **Reported** means the project describes the result.
Neither label indicates that we reproduced a build or reran another port’s proofs.

| Reviewed | Revision | Evidence and limit |
| --- | --- | --- |
| 2026-12-24 | [qubitpage 31a6c67](https://github.com/qubitpage/rattle-windows/blob/31a6c67d5a6d033e9030105f54adb5ca9afe2735/docs/apple/TESTS.md) | **Reported** · On an M4 with macOS 26.7.4, 464 of Anthropic's 466 test programs do what they do on Linux, without optimization and with `-O3`. The other two concern multicast and where macOS places memory. Its [proof page](https://github.com/qubitpage/rattle-windows/blob/31a6c67d5a6d033e9030105f54adb5ca9afe2735/docs/proof/README.md) describes a chain of proofs and checks with different tools, and says that no single theorem covers a whole ARM64 program. We ran [43 of the programs](#local-runs-of-two-other-ports), and none of its proofs. |
| 2026-12-24 | [roscopeco cb28981](https://github.com/roscopeco/rattle/blob/cb28981dcc34a01d8035333fde5a26f67d647afd/rattle/compiler/backend/arm64/README.md) | **Reported** · New since the review below: the standard library's proofs pass against a table of macOS's functions, and the Mach-O file is proved to load as the linker's program, by a model of a macOS process. Its README lists as open: what the runtime does, the process, the passes over MIR, the optimizing generator and threads. We haven't run it. |
| 2026-12-23 | [roscopeco 297ec18](https://github.com/roscopeco/rattle/blob/297ec1809/rattle/compiler/backend/arm64/README.md) | **Reported** · The compiler builds itself with its own ARM64 generator, `std` calls macOS with proved signatures, a program's claim is checked with macOS as its host, and the Mach-O writer never panics. Its README says what is left: the runtime, the process, the loader, thread memory order and the optimizing generator. We haven't run it. |
| 2026-12-22 | [81ec661](https://github.com/punnerud/rattle-mpe/commit/81ec66151) | **Run** · Both direct entry calls passed the [instruction-fetch proof](../tools/arm64-port/M7-validate-leaf/FetchSlide.antt) for all admissible slides of `__TEXT`. This assumes the loader preserves the mapping. |
| 2026-12-22 | [5fc72a0](https://github.com/punnerud/rattle-mpe/commit/5fc72a0f7) | **Run** · A clean checkout validated selected functions in five signed programs, including eight two-argument leaves and two calls from `main`. The build wrapper rejected eleven invalid configurations. |
| 2026-12-22 | [7c0bf1c](https://github.com/punnerud/rattle-mpe/commit/7c0bf1c5c) | **Run** · The [build validator](../tools/arm64-port/M7-validate/) checked 26 functions across two signed executables. It proves strict addition or subtraction of an immediate at four unsigned widths under explicit stack and input assumptions. The wider test rejected 21 deliberate changes to the MIR and image. |
| 2026-12-22 | [2500a04](https://github.com/punnerud/rattle-mpe/commit/2500a04e5) | **Run** · AnTT checked the selection of 340 verdict items from 28,616 original records in the typed call example. This supersedes the reliance on Python's record selection in the earlier result below. |
| 2026-12-22 | [e1e5304](https://github.com/punnerud/rattle-mpe/commit/e1e530499) | **Run** · [AnTT read the full MIR and signed Mach-O](../tools/arm64-port/M7-grammar/) for one baseline example. The proof checks 33 instruction words and the result after 30 steps. Changes to execute permission, section offset and a literal each broke the proof. Python still supplies file contents, checksums and selected replay records. |
| 2026-12-21 | [Local run started at 3c6b630](https://github.com/punnerud/rattle-mpe/commit/3c6b630be) | **Run** · [Native M7 suite](../tools/arm64-port/M7/check.sh) with `--native` during development. Interpreter and signed executable returned 42. Invalid stack configuration trapped. This checks one linked example. |
| 2026-12-21 | [eugenebokhan 09ab083](https://github.com/eugenebokhan/rattle/blob/09ab083bb67819a8f246792980554bd56ec854e5/rattle/compiler/backend/refinement/darwin/README.md#what-is-proved) | **Reported** · [Upstream PR #3](https://github.com/anthropics/rattle/pull/3) describes a Darwin process model and six checked runs of one typed program. The authors list remaining work on memory, runtime calls and scheduling. |
| 2026-12-21 | [xymoxy 56851a6](https://github.com/xymoxy/rattle/blob/56851a6e2a8ea85f0f665974ccb8fa28019a349d/rattle/compiler/cli/rattle/src/proved.rt#L133-L156) | **Source** · Executables can fall back to original MIR. Library builds skip the passes or reject strict mode. **Reported** · Identical full compiler binaries. |
| 2026-12-21 | [roscopeco 7eb3e8e](https://github.com/roscopeco/rattle/blob/7eb3e8ec9525c117aa5891d245db41816c828721/rattle/compiler/backend/arm64/linking/lemmas/Theorem.antt#L33-L41) | **Source** · `arm64_implements` quantifies over function IDs given mapping and foreign-code assumptions. We inspected the theorem without running AnTT on this fork. |
| 2026-12-21 | [jiayaoqijia 6f643b6](https://github.com/jiayaoqijia/rattle-arm/blob/6f643b6323fa82343b125f7f9de2774684f40852/rattle/macos/rattle.py#L453-L466) | **Source** · The driver invokes `mirc` and the C build script. Its [verdict path](https://github.com/jiayaoqijia/rattle-arm/blob/6f643b6323fa82343b125f7f9de2774684f40852/rattle/macos/rattle.py#L640-L655) checks MIR separately. **Reported** · Cross-target test results. |

## What the differences mean

**Building and linking.** Both this fork and xymoxy can emit signed Mach-O
executables with their own linkers. We document a [210-crate local fixed point](../tools/release/CHECK-FIXPOINT.md#local-result) and a [bootstrap compiler
fixpoint](ARM64-MACOS.md) across Linux and macOS and ship the full compiler
as a [single native binary with a separate prebuilt standard library](https://github.com/punnerud/rattle-mpe/releases/tag/rattle-native-aarch64-macos-2026-12-22b).
Xymoxy reports identical stage 3 and 4 **full compiler** binaries and uses
a separate AnTT facade library. The stage numbers refer to different builds.
Reproducing a compiler byte for byte does not establish that it generates
correct code.

**Optimization.** Xymoxy’s [ARM64 build path](https://github.com/xymoxy/rattle/blob/56851a6e2a8ea85f0f665974ccb8fa28019a349d/rattle/compiler/cli/rattle/src/proved.rt#L124-L161)
runs MIR optimizations before native emission. It skips these passes for
library output and rejects that combination with `--no-fallback`. This fork
offers [Quick](../tools/arm64-port/M5-quick/) for development in a source build
and an [experimental LLVM route](../tools/arm64-port/M6/OPTIMIZING.md).
An [opt-in compiler](../tools/arm64-port/M6-mir/) runs whole-program MIR
optimization for unproved builds with baseline ARM64 emission.
A second [opt-in compiler](../tools/arm64-port/M6-native/) uses native O3
for selected integer functions and baseline for the rest, then links a Mach-O
executable. The regular native macOS `-O3`
command remains disabled.

**Calling from other languages.** [Xymoxy v0.1.4](https://github.com/xymoxy/rattle/releases/tag/v0.1.4-arm64-macos)
supports macOS dylibs and ARM64 Linux library output. Our checkout builds a
[static archive](../tools/rattle-mac/README.md#standalone-arm64-static-library-for-c-and-rust)
from multiple Rattle crates and tests [C and Rust consumers](../tests/rattle-mac/library/).
It can also link that archive as a [dylib](../tools/rattle-mac/README.md#dynamic-library) for C callers.
The host must initialize the runtime and respect the [FFI assumptions](FFI-REVIEW.md).
This wrapper is separate from the December 20 binary release.

**Verification.** This fork and xymoxy verify programs through MIR. Our
[ARM64 proofs](../tools/arm64-port/M7/) also cover instruction families,
relocations and [one nested call through linked execution](../tools/arm64-port/M7-execution/)
with variable stack and image addresses. Roscopeco goes further on
the way from the file to the process: the Mach-O file, its loading and the standard library's macOS calls.
We go further on the words that Quick and O3 write, and on ARM64's order of memory between threads. Roscopeco's [remaining obligations](https://github.com/roscopeco/rattle/blob/cb28981dcc34a01d8035333fde5a26f67d647afd/rattle/compiler/backend/arm64/README.md)
include what the runtime does, the process and concurrent execution. Its
[LLVM branch](https://github.com/roscopeco/rattle/tree/macos-arm64) has a
different trust boundary. Qubitpage reports the longest chain to the bytes of a finished ARM64 file, with solvers
outside AnTT and a tested runtime. None of these results establishes a complete
proof of arbitrary macOS processes running on Apple Silicon.


## What we can learn from other ports

- **Incremental builds.** Following [xymoxy’s callback fix](https://github.com/xymoxy/rattle/commit/c96f23e4b16e6b00f9e8d31784bfac25ef514bba),
  test a function called only from C after editing its dependency. Compare clean,
  incremental and watch builds to catch stale results and dropped callbacks.
- **Foreign callers.** [Xymoxy rejects some proved exports](https://github.com/xymoxy/rattle/commit/e72c157877b2fca1b03f267600332ca17e0c8b0b)
  when C callers could violate a precondition. Before offering proved exports,
  require a checked wrapper or reject the export when the precondition is unmet.
- **Baseline proofs.** [Roscopeco’s function model](https://github.com/roscopeco/rattle/blob/7eb3e8ec9525c117aa5891d245db41816c828721/rattle/compiler/backend/arm64/README.md)
  suggests a next step for M7. Specify where each function’s bytes must be loaded,
  prove its behavior under that contract, then check the contract against the linked image.

## Other Apple Silicon projects

These projects cover different parts of the toolchain. The last column
lists ideas for this fork. Reported test counts belong to the linked project.

| Project | Scope | Useful comparison |
| --- | --- | --- |
| [jiayaoqijia/rattle-arm](https://github.com/jiayaoqijia/rattle-arm/blob/6f643b6323fa82343b125f7f9de2774684f40852/README.md) | MIR to C and Clang on Mac and ARM Linux | Compare programs against the same inputs on x86-64 Linux and record differences by target. |
| [openrattleorg/rattle](https://github.com/openrattleorg/rattle/blob/d26ed1e7d24e6a8224a26de2971517d0dce0dc5c/README.md) | A community continuation of Rattle for many systems. AnTT builds on Apple silicon; its Rattle compiler doesn't yet, and runs in an x86-64 Linux VM. macOS is on its roadmap. | Name for each target what is proved, tested or trusted, as its roadmap's levels do. |
| [Scottcjn/rattle-power](https://github.com/Scottcjn/rattle-power/blob/b32a85ad1499f5dd142a946e302191d7c313fe4a/docs/MACOS.md) | Cross-compiles on x86-64 Linux for a Mac. Reports 47 Mac program tests. | Separate the proof for a low-level command language from the Mach-O writer and OS assumptions. |
| [DeeStiz/rattle-macos](https://github.com/DeeStiz/rattle-macos/blob/74cd07d089e58dd79886606356ec95ca0e7b15a1/README.md) | Native Stage 0 and selected Stage 1 crates | Track bootstrap progress by the exact crates built without stubs. |
| [bruce3401/rattle-arm64](https://github.com/bruce3401/rattle-arm64/blob/531d082eb44bd1d47fb9164cf627f85f9dd0bb17/README.md) | Small reference-frontend subset, C-callable integer leaves and a NEON dot product | Test the calling convention with one through eight arguments and an independent caller. |
| [idejie/rattle-arm64](https://github.com/idejie/rattle-arm64/blob/9fec04546dd911645f2e6a54277ad352511756ac/README.md) | Scalar MIR through LLVM with saved inputs | Replay a single MIR edit to check that machine code and behavior change as expected. Reverify edited MIR before trusting it. |
| [Ryuchen/Rattle-Metal](https://github.com/Ryuchen/Rattle-Metal/blob/b85eb9bc028fa52406dc9d1849a60a4e79f975ec/README.md) | Metal kernels and an experimental ARM64 assembly path | Compare SIMD and GPU results against an independent CPU implementation on real hardware. |


### Tools that complement a compiler port

- [saadfikri/rattle-mac](https://github.com/saadfikri/rattle-mac/blob/af939d66f0c3cc94d6c40b0463d0c18fa627a97d/README.md) packages a compiler from this fork with a precompiled standard library and a shorter build command. Compare startup and repeated builds with the same compiler and library versions.
- [hehamalainen/antt-macos](https://github.com/hehamalainen/antt-macos/blob/305777507e5485e76a8a2f583f8cc0a00dcf3d23/README.md) focuses on both AnTT checkers, Mach-O build IDs and cache reuse. That makes it relevant to proof-cache invalidation after a compiler update.
