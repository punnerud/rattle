<p align="center">
  <img src="rattle/docs/assets/rattle-mpe.webp" width="390" alt="Rattle MPE">
</p>

<p align="center">
  <b>AnTT 82.1%</b> · <b>Rust 8.5%</b> · <b>Rattle 6.9%</b> · Python 1.1% · Lean 0.7% · Shell 0.2% · Starlark 0.2% · C 0.1% · Assembly 0.1% · Agda 0.05% · JavaScript 0.02%<br>
  <sub>Also a little HTML, Perl, Awk, SMT and Java. Bytes of code in this repository, with the parts from upstream and third parties, on 26 December 2026. GitHub's own bar leaves out AnTT and Rattle.</sub>
</p>

<p align="center">
  <a href="https://punnerud.github.io/rattle-mpe/"><b>Try Rattle programs in your browser</b></a> (WebAssembly: experimental, not verified)
</p>

# Rattle MPE

**Rattle MPE is an independent project that builds on [Anthropic’s Rattle](https://github.com/anthropics/rattle)**. It runs natively on macOS
with Apple Silicon (M1 and newer). macOS and Linux from the same compiler are planned next, and Windows later.
A longer-term plan is [RMPE](rattle/docs/RMPE.md): programs that their users can change, with changes that can be shared and combined.

Rattle is a Rust-like language that lets you state what a function should do and prove that it does it.
On a Mac, you can build a program, check its proofs and run it natively. The [full compiler rebuilds itself byte for byte](rattle/tools/release/CHECK-FIXPOINT.md#local-result),
including all 210 crates and the signed executable.

**[Watch the introduction](https://youtu.be/7-bFxudJDDI)** (17 minutes): the language, changing programs while they run, and what isn't proved yet.

## Try it on your Mac

You’ll need macOS 13 or later and Xcode Command Line Tools.
Install the compiler, standard library and build command with [Homebrew](https://github.com/punnerud/homebrew-rattle).

```sh
brew install punnerud/rattle/rattle-mpe
echo 'fn main() -> u8 { println!("Hello from Rattle"); 0 }' > hello.rt
rattle-mac hello.rt -o hello
./hello
```

The [Homebrew package](https://github.com/punnerud/homebrew-rattle#run-your-first-program)
uses the prebuilt December 23 compiler and standard library. Single-file builds use Rattle’s own linker.
Homebrew installs Bash and Python for project builds and proofs. No checkout is needed.
For everyday builds, use the default baseline compiler. Quick targets shorter
build times. [Native ARM64 O3](rattle/tools/arm64-port/M6-native/) targets faster
programs. Both are experimental on macOS. Quick is in the prebuilt compiler, and O3 needs a source build.
The prebuilt compiler of December 23 still has our older encoder, which isn’t proved, in the baseline and in Quick alike.

**[Build your first program](rattle/tools/release/GETTING-STARTED.md)** · [Release notes](https://github.com/punnerud/rattle-mpe/releases/tag/rattle-native-aarch64-macos-2026-12-23c) · [How the port works](rattle/docs/ARM64-MACOS.md)

**What’s verified?** Rattle checks proofs against its intermediate representation (MIR). The experimental
[ARM64 validator](rattle/tools/arm64-port/M7-validate/) also checks the instructions in the signed executable, for the functions that it supports.
The finished theorems about ARM64 can be [checked again on a Mac](rattle/compiler/backend/arm64/README.md#checking-it) by AnTT's kernel that is itself proved.

**[Try live code updates](hotswap/README.md#try-a-live-upgrade)** · Build a new Rattle handler while
the old one serves requests, migrate sessions one at a time and roll back. This experimental
demo runs in a separate host. AnTT checks the [migration model](hotswap/README.md#the-theorems).

**[Trace a running program back to its code](rattle/tools/trace-back/README.md)** · Mark something on a program's page, get the
code behind it, change it and swap it in. An experimental development tool, for programs written with its `traceable` crate.
The Homebrew package has both tools as [`rattle-live` and `rattle-trace`](rattle/tools/trace-back/README.md#write-your-own-program).
[`show-asm`](rattle/tools/show-asm/README.md) prints a function's source, MIR and ARM64 assembly. It's a viewing aid that checks nothing.

**[Call Rattle from Python](rattle/tools/python/README.md)** · Build a Rattle file and call it with typed
arguments. A panic becomes a Python exception. Risky calls can run in a separate process, or twice with
the answers compared. The package `rattle-native` is experimental, and proves nothing unless you ask for it.

**[Build for WebAssembly](rattle/tools/rattle-wasm/README.md)** · `rattle-wasm` builds a Rattle program as a module that runs
under Node or in a browser page. Experimental, not verified. No threads or sockets. The generator comes from
[RattleForge](https://github.com/raysaeed/RattleForge).

**[Notice flipped bits](rattle/library/redundant/README.md)** · Run a computation two or three times with the
[`redundant`](rattle/library/redundant/README.md) library and compare the answers. The page lists what it can't catch.

[Compare Apple Silicon ports](rattle/docs/MACOS-PORTS.md#apple-silicon-comparison) · Side-by-side table of installation, code generation, libraries and proof coverage.

**Contributions are welcome**, as an [issue](https://github.com/punnerud/rattle-mpe/issues) or a pull request. Best of all is finished code with a test.

## Status

The port builds and runs programs, and is still experimental. Every ARM64 instruction that the baseline compiler in this
repository writes now comes from a proved encoder, and so does every one that Quick and native O3 write in a build with `--proved-quick`.
In our tests O3's programs are [as fast as the released Quick's, or faster](rattle/docs/STATUS.md). The proved Quick's are up to a third slower,
and both are larger. **That isn't yet a proof of a finished program**: the runtime, macOS linking, threads and calls to the system are still trusted. That
is what the rest of M7 is for. O3's instructions are proved for one thread. The processor's model asks for the memory
barrier after a compare-exchange, so code without it is refused, but the order between threads needs a proof of its own, M7.4, which is open.

- [x] Native compiler and proof driver, Quick development builds (M5), optimized O3 builds (M6, opt-in)
- [x] Files, processes, threads, sockets, C and Rust calls, static libraries
- [ ] **M7**. Prove that the linked ARM64 program does what the verified MIR says
  - [x] **M7.1** Instructions and their encoding
    - [x] Baseline generator
    - [x] Quick
    - [x] O3
  - [x] **M7.2** From MIR to code: each function's code, not yet a whole program ([what the tick covers](rattle/docs/STATUS.md))
  - [x] **M7.3** Registers and calls between compiled functions; calls to and from C are M7.6
  - [ ] **M7.4** Memory and threads
  - [ ] **M7.5** Linking
  - [ ] **M7.6** macOS and C
  - [ ] **M7.7** Quick and O3 optimizations
  - [ ] **M7.8** The whole chain, in one theorem
- [ ] Upstream's test suites, the oldest supported macOS, and releases tested on a clean Mac
  - [ ] `rattle/tests`: run by hand on a Mac, with some failures and some left out ([counts](rattle/tools/arm64-port/upstream-tests/COUNTS.md)). The compiler has changed since
  - [ ] `//compiler:runs`, and the tests of the library, the examples and the tools: not run
  - [ ] AnTT's own `cargo test`: some of its packages run by hand on a Mac. Four tests and a part of a fifth can only run on Linux, and no run there is recorded
  - [ ] The memory and allocator tests of `rattle/bootstrap/image`: not run

The whole check of today's proofs passed on GitHub for the first time on 2026-12-24, from nothing: [865 steps in 17 jobs](https://github.com/punnerud/rattle-mpe/actions/runs/51455722352). It doesn't cover what the compiler itself writes for ARM64.
The latest check, of 2026-12-25, covers the baseline, Quick and O3 generators too: [2797 steps, all as they should be](https://github.com/punnerud/rattle-mpe/actions/runs/51739668030). It takes 1959 of them from [an earlier run from nothing](https://github.com/punnerud/rattle-mpe/actions/runs/51708214802), and says nothing of the compiler that we ship ([details](rattle/docs/STATUS.md)).

**[Detailed status](rattle/docs/STATUS.md)**: what is proved for each point, what is left, and the test counts.

### Compared with the original

**On proofs, the original is still ahead.** Anthropic's Rattle proves the way from source to a running program on x86-64 Linux.
We have that for two small programs on a Mac so far, built with a compiler that isn't the shipped one. The first goal is to match the original.

| What is proved | The original, on x86-64 Linux | Rattle MPE, on ARM64 macOS |
|---|---|---|
| Your code meets its contracts | Yes | Yes, with the same checker |
| The machine code does what the source says | Yes | Two small programs |
| Quick and O3 | Yes | Each function, not whole programs |
| Threads | Yes, with x86's order of memory | Not yet. ARM64 may reorder more, so it needs a proof of its own |
| Calls to the system | Yes, straight to Linux's kernel | Not yet. They go through Apple's library, which is one more step to describe |
| Programs that call C | [No, an open question](rattle/docs/UPSTREAM.md) | Not yet. We need it, since every Mac program calls Apple's library |

**We think that proofs should reach further than that**, and that is where this project is heading: threads under ARM64's weaker
order of memory, programs that call C, and more than one system from the same compiler. Neither project proves
the kernel or the processor: both are trusted, on Linux and on macOS alike. What we have to trust is
[listed](rattle/compiler/backend/arm64/README.md#what-is-assumed), and a box is ticked only when nothing in it is missing.

## Read more

| Document | What it covers |
|---|---|
| [Your first program](rattle/tools/release/GETTING-STARTED.md) | Installing, building and proving on a Mac |
| [The language guide](rattle/docs/GUIDE.md) | Writing Rattle and its contracts |
| [How the port works](rattle/docs/ARM64-MACOS.md) | Design and plan of the Mac port |
| [The threat model](rattle/docs/THREAT_MODEL.md) | What the proofs trust, and known holes |
| [RMPE](rattle/docs/RMPE.md) | A plan for programs that their users can change |
| [The original README](rattle/docs/UPSTREAM.md) | Anthropic's Rattle: goals, demos, open questions and acknowledgments |

> [!WARNING]
> This is a research preview. Neither Rattle nor this port is security audited, so don't use it for deployment, or to verify
> untrusted or malicious code.

## License

Copyright 2026 Anthropic PBC

The code is under the [Apache License 2.0](LICENSE), except where a folder's `NOTICE` or license file says otherwise. [`NOTICE`](NOTICE) lists the notices for the work of others.

## The name

MPE stands for Morten Punnerud-Engelstad, who started this project and maintains it.
