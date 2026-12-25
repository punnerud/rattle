# rattle-mac: build Rattle programs on an arm64 Mac, with Rust crates as a fallback

`build.sh` builds a Rattle program into a native arm64 macOS executable with one command. Where Rattle
can't do something yet, a crate may be Rust instead: the Rattle code calls it through `extern "Rust"`
(or C through `extern "C"`). Nothing needs Bazel, Docker or Rosetta.

## Install

1. **The native `rattle`** (one binary, Apple M1 and newer, macOS 13 or later), from the release
   `rattle-native-aarch64-macos-2026-12-19`:

   ```sh
   gh release download rattle-native-aarch64-macos-2026-12-19 --repo punnerud/rattle-mpe
   shasum -a 256 -c SHA256SUMS && chmod +x rattle-aarch64-macos
   mkdir -p ~/bin && mv rattle-aarch64-macos ~/bin/rattle     # or set RATTLE_BIN=/path/to/it
   ```

   (Downloaded with a browser? Run `xattr -d com.apple.quarantine rattle-aarch64-macos` first.)

2. **Rust, only if a crate is Rust:** `brew install rust` (this was tested with rustc 1.97.1, LLVM 22.1.8).
   A `rust:Cargo.toml` line also needs a working `cargo`. If Homebrew's cargo does not start (on the
   test machine it failed with `Library not loaded: libllhttp.9.4.dylib`, a broken libgit2 bottle),
   build.sh uses rustup's stable cargo, or set `CARGO=`. The crates themselves are always compiled by the
   `RUSTC` that build.sh reports (default `/opt/homebrew/bin/rustc`).

3. **This source tree** (for `library/`, the runtime's C half and `selfbuild.py`), and Xcode's command
   line tools (`xcode-select --install`: clang, cc, codesign).

What it builds runs on macOS 13.0 and later. Set `MACOSX_DEPLOYMENT_TARGET` for a later one.
Rust crates need a Rust whose standard library is built for that macOS. Homebrew's is built for the macOS that it is
installed on, and rustup's for 11.0, so build.sh takes rustup's stable one if Homebrew's is too new. With only
Homebrew's, the program needs the newer macOS, and build.sh says so.

To swap changes into a program while it runs, see the experimental [`rattle-live`](../trace-back/README.md#write-your-own-program).

## A crates file

One crate per line, dependencies first: `NAME ROOT [DEPENDENCY...]`. Paths are relative to the file, and
`~/` is your home folder. `core`, `std` and the rest of `library/` need no line. The last Rattle crate
is the program.

```
# app.crates
adler2   rust:~/.cargo/registry/src/index.crates.io-1949cf8c6b5b557f/adler2-2.0.1/Cargo.toml
glue     rust:glue.rs edition=2024 adler2     # a one-file Rust crate; it may use the Cargo crates
fast     c:fast.c cflag=-O3                   # C files, for extern "C"
mylib    mylib/src/lib.rt std
app      app/src/main.rt std mylib adler2
```

| Line | What build.sh does with it |
|---|---|
| `NAME path/to/root.rt DEPS...` | A Rattle crate (`.rt`, or a dialect `.rs` crate). `rattle interface`, `codegen-interface` and `object --baseline`, `--target aarch64-macos`. |
| `NAME rust:FILE.rs [edition=YEAR] [RUST DEPS...]` | `rustc --crate-type rlib` (edition 2024 unless given). |
| `NAME rust:DIR/Cargo.toml [features=A,B] [no-default-features]` | `cargo build --offline --release --lib`, from a carrier package in the work folder, so nothing is written beside the package (not even a `Cargo.lock`). Its dependencies must already be in `~/.cargo/registry`. |
| `NAME c:FILE.c [FILE.c...] [cflag=FLAG...]` | `clang -arch arm64 -O2 -c`. |

In the Rattle code, `NAME` is what `rust_path` names:

```rust
#[rust_path = "adler2"]
extern "Rust" {
    fn adler32_slice(data: &[u8]) -> u32;
}
```

An import's parameters are scalars, opaque types (`type T: Drop;`), `&`/`&mut` of those, slices of scalars
and `&str` (see `compiler/backend/abi/ffi/README.md#rust`). For a generic or richer Rust API, write a
small `rust:glue.rs` crate that wraps it; `tests/rattle-mac/zlib/` does that for miniz_oxide.

## Validate selected functions in the signed executable

In a source checkout, `--validate-entry` proves the program and validates
a direct call or two dependent calls to a supported byte function. Use
`--validate-leaf mylib::medium` to check named functions independently.
Repeat that flag for more functions. Add `--validate-typed` to use the
compiler's MIR parser, reproduce the verdict with a fresh output cache
and repeat the link with freshly compiled Darwin objects.
On its own, `--validate-typed` selects the entry call. Use `--validate-crate mylib`
to require typed checks for every function of that library in the verdict.
All four options imply `--prove` and require the baseline backend. AnTT checks the signed
executable before the build publishes it. An unsupported request fails
the build. See the [examples and limits](../arm64-port/M7-validate/).

## Commands

```sh
tools/rattle-mac/build.sh app.crates -o app                    # build
tools/rattle-mac/build.sh app.crates -o app --jobs 4           # more processes (default 2)
tools/rattle-mac/build.sh app.crates -o app --check-with-rustc # also build the program with rustc, run both, compare
tools/rattle-mac/build.sh app.crates -o app --self-link        # P5.1's own Mach-O writer instead of cc (see below)
tools/rattle-mac/build.sh app.crates -o app --prove            # prove, and build what was proved (see below)
tools/rattle-mac/build.sh app.crates -o app --o3              # prove, then optimize the verdict MIR with LLVM O3
tools/rattle-mac/build.sh app.crates -o app --unproved-o3    # LLVM O3 with C crates, and no proof (see below)
tests/rattle-mac/run.sh /tmp/rattle-mac-tests                  # the examples, with expected outputs
```

Other options: `--store DIR` (the Rattle step cache, default `~/Library/Caches/rattle-mac/store-<rattle>`),
`--work DIR` (default `OUT.build`), `--library DIR`, `--axiom PATH`, `--link-option "--stack-size N"`,
`--slot DIR` (a lock folder to hold while Rattle steps run). `build.sh --help` lists them.

Several builds can run at once. They take turns in the step cache and in the prover's cache, and one that waits says after 2 s
which lock it waits for and who has it. If a build is killed, the next one takes its lock over as soon as nothing that it
started runs. A lock from an older version doesn't say whose it is, so it's only named: remove that folder yourself if nothing
runs. `tools/prove/lock.sh` has the rule, and `tests/rattle-mac/locks.py` tests it. Two complete `--prove` builds at once are
not tested: only their lock and the step where both compile the runtime's C half are.

What runs, in order: selfbuild.py (`tools/arm64-port/W6.3`) runs the Rattle steps with your `rattle` into
the store, content-keyed, so the library is built once (about 10 to 20 minutes the first time) and each
later build redoes only the crates that changed. Then `rattle shims` for each crate with an `extern "Rust"`
block, rustc and cargo for the Rust crates, one staticlib (`librattle_foreign.a`) of every crate's shims,
`rattle link --unproved`, and `cc -arch arm64` with the runtime's C half (`shim.o`, `threads.o`) and the
staticlib. The result passes `codesign -v`.

**`--o3` (`-O3`)** enables the experimental LLVM ARM64 backend and implies `--prove`. The proof driver
runs its normal interface, contracts, theorem, typing and verdict steps, passing `--mir` to the last step.
The resulting whole-program MIR is passed directly to `tools/variant-b-llvm/mir2ll.py --verdict` and
compiled by clang at `-O3`, allowing LLVM to specialize, inline, allocate registers and optimize loops
across Rattle crates. The build proceeds directly from the verdict to LLVM. The driver removes a previous OUT before
the proof, and a failed proof leaves no OUT; unsupported LLVM lowering also fails the build. The regular
`--prove` command continues to use the native baseline generator.

The LLVM route uses the installed Xcode clang by default (Homebrew LLVM if present; set `LLVM` to a
directory containing `clang` to override it). Its proof log is `OUT.build/prove.log`, the exact verified
MIR is `OUT.build/prove/OUT.mir`, and `OUT.build/llvm/OUT.report.json` records the MIR's SHA-256, the
crate count and any lowering notes. `OUT.build/llvm.log` records lowering and linking. This experimental
route does not currently link additional Rust or C crates, use `--self-link`, or accept baseline-only
`--link-option` arguments. Other LLVM prototype limitations are in [Variant B's README](../variant-b-llvm/README.md).
The LLVM translator, optimizer and machine code are unproved and trusted, as is the ARM64 baseline
machine-code generator. The checked theorem and verdict cover the MIR.

**`--unproved-o3`** sends the MIR of every Rattle crate through the same LLVM backend without a proof, and
links `c:` crates and libSystem with it. It is for programs that can't have a verdict on macOS, since they
call C. No verdict covers the result, and LLVM is told none of the facts that `--o3` takes from one:
arithmetic wraps and unreachable code traps. Only numbers, `bool`, `char` and pointers may cross
`extern "C"`, and structs around one of these. Other structs, slices, enums and an `Option` of a pointer
fail the build. So does code that needs type tables at run time, and the error names the function: a call of
a `dyn`'s method does, and in std `thread::spawn`, files and `lock().unwrap()` do. Rust crates,
`--quick`, `--prove`, `--self-link`, `--axiom` and `--link-option` are refused.
It is slow with much data, minutes for 256 MB, and [untested above that](../../tests/rattle-mac/large-programs.md).
The MIR of the library crates is made once and kept in the store, in `mir/` (`library_mir.py`): a change of
the compiler, of a library source or of its path makes it again. The MIR of crates with other names is made
every time. Old entries are not removed: `mir/` can be deleted at any time.
[The LLVM backend](../variant-b-llvm/README.md) is a tested prototype: compare the program's results with a
baseline build. `tests/rattle-mac/unproved-o3.sh` does so for a program that calls C.

**`--self-link`** links with Rattle's own Mach-O writer (P5.1) instead of `cc`: no cc, ld or codesign runs. If
your `rattle` has `link --executable`, build.sh uses it; the release of 2026-12-19 predates P5.1 and does not,
so then `MACHO_EXEC` must name P5.1's writer driver (`macho-exec OUT OBJECT...`). The writer takes relocatable
objects, not archives, so build.sh hands it every member of the staticlib. A `rattle` with no `link --entry`
refuses the LLVM bitcode that rustc embeds (`__LLVM` sections), so for one, build.sh first removes it with
`llvm-objcopy` (Homebrew's `llvm`, or `OBJCOPY=`). Limits, measured in `tools/arm64-port/M-RUSTFB/README.md`: the writer drops unwind tables, so a
Rust panic that unwinds aborts the program (`catch_unwind` cannot work, so the example `ffi-rust` in
`tests/rattle-mac` fails with `--self-link`: status 134 instead of 0); every import is bound to libSystem;
there is no dead stripping, so executables are about 0.8 MB larger, and the link takes about 40 s instead of
1 s. `cc` stays the default.

**`--check-with-rustc`** is a differential test for a dialect crate (Rust that Rattle compiles): it also
builds the program crate with rustc (after deleting `#![dialect(Rust)]` and wrapping `fn main() -> u8`),
runs both in fresh folders, and compares the exit status and stdout. Exit 3 if they differ, 4 if rustc
refuses the crate. Only a program crate over the standard library is checked.

**`--prove`** runs the proof driver, `tools/prove/rattle-prove` (or `RATTLE_PROVE=`; extra words such as
`--threads 4` or `--cache DIR` in `RATTLE_PROVE_ARGS`), over your Rattle crates, and builds the executable
from what it proved. It stops with exit 5 if a proof fails, and then writes no OUT. The Rust and C crates are
not given to the driver.

- It proves and compiles `std` with `--feature std/linux-calls` (see below). selfbuild and its store are
  not used, nor the library bundle: their `std` is the unproved one.
- **No Rust or C crates:** OUT is the executable that the driver writes, copied from `OUT.build/prove/`. The verdict
  itself compiles it, with the baseline generator, from the MIR that it checked, as on Linux. So the sources can't
  differ from what was proved. `--self-link` makes no difference here.
- **Rust or C crates** (or an `extern "Rust"` block, which needs shims): the driver stops before the link
  (`--no-link`) and lists its objects in `OUT.build/prove/objects.tsv`. These it compiles from the sources
  (`object --baseline`), after the verdict, and it refuses if one of them has changed since before the proofs.
  build.sh then makes the shims against the
  driver's interfaces, builds the Rust and C crates, and links the driver's objects (in its order, with its
  runtime C half) with them, as above: `OUT.build/link.objects` lists what went into `rattle link`.
- `--axiom` and `--library` are refused with `--prove`: the driver takes a crate's axioms from its
  `BUILD.bazel`, and proves this tree's `library/`. `--link-option` words go to the driver
  (`--stack-size`, `--table-space`).
- **A verdict for aarch64-macos takes no foreign code.** Only a verdict with an `--image` (x86_64-linux)
  takes foreign contracts as axioms, so a program whose Rattle crates call Rust or C is refused at the verdict
  (`error: the program needs `handles::new_text`, which is foreign or which its crate's theorem leaves out`),
  and build.sh exits 5 and says so. Rust or C that the Rattle crates don't call (constructors, for example)
  can be linked to a proved program; `tests/rattle-mac/prove.sh`'s case `c` does that.
- `tests/rattle-mac/prove.sh` checks that `--prove`'s OUT is the proved build.
- `tests/rattle-mac/llvm-c.sh WORK` and `tests/rattle-mac/llvm-constants.sh WORK` compare the LLVM lowering of
  `extern "C"` and of constants with the baseline.
- `RATTLE_BIN=... tests/rattle-mac/verdict-target.sh` checks when a verdict for aarch64-macos writes a program.
- `RATTLE_BIN=... tests/rattle-mac/near-jumps.sh WORK` checks the encoder's jumps in a function of 128 MiB less four bytes, where one word reaches from end to end, and that 128 MiB takes the long form. It also runs programs with calls over 128 MiB: the linker refuses a short call by the function's name, and with `--far-calls` the same program is right.
- `RATTLE_BIN=... tests/rattle-mac/call-kinds.sh WORK [baseline|far|mixed|quick|o3]...` builds a program that calls C, is called by it and starts threads with each part of the compiler, and checks that every call in it is `BL` or `BLR` and every return is `RET`. Other branches give right answers, but the processor mispredicts the returns, so no other test finds them. `far` has `--far-calls` everywhere, and `mixed` in the program's own crates but not in the library. `call_kinds.py PROGRAM...` checks programs that are built.
- `RATTLE_BIN=... tests/rattle-mac/large-memory.sh WORK` checks that a program of 2 GiB or more of memory is refused, and that one from 2.04 GB gets a warning ([why](../../tests/rattle-mac/large-programs.md)).
- `RATTLE_BIN=... tests/rattle-mac/large-data.sh WORK` builds and runs programs with up to 1.76 GB of data in the file, below and above the 1 GiB where Apple's `ld` needs an option that build.sh gives it (about an hour).
- `RATTLE_BIN=... tests/rattle-mac/large-link.sh WORK` checks what happens above that limit if a later `ld` refuses the option.
- `tests/rattle-mac/unproved-o3.sh WORK` checks the unproved LLVM route with a program that calls C.
- `RATTLE_BIN=... tests/rattle-mac/min-macos.sh WORK` checks the oldest macOS in the header of each kind of output, and that macOS 13.0 has the calls.
- `tests/rattle-mac/library_mir_test.py` checks the store of the library's MIR with a stand-in compiler.
- `tests/rattle-mac/redundant.sh WORK` tests [`library/redundant`](../../library/redundant/README.md), and that quick
  and LLVM `-O3` don't merge its runs.
- `tests/rattle-mac/prove-llvm.sh WORK` checks the proved LLVM route with a two-crate program and a large
  array constant, rejects a corrupted verdict MIR, and verifies that an invalid contract fails before a
  reused output is optimized.

## What is proved and what is trusted

- **Rattle crates keep their proofs.** A proof is about a crate's MIR. `--prove` checks those proofs, and the
  executable is compiled from that MIR, or from the same sources if Rust or C is linked in. Its machine code is not
  proved (below).
- **A proved build and an unproved one use different system-call layers.** A proved macOS build goes through
  the Linux-call layer and the runtime's shim: `std` is proved and compiled with `--feature std/linux-calls`, so
  it makes Linux's system calls, and `compiler/backend/runtime/darwin/shim.c` carries each one out with
  libSystem. The shim is trusted, unproved C. An unproved build (no `--prove`) uses `std`'s libSystem layer
  (`library/std/src/sys/darwin.rt`, `sys/macos/`) directly, which no proof covers. See
  `tools/arm64-port/STDPROOF/README.md`.
- **Rust crates are trusted, unproved code**, exactly like `rust_deps` under Bazel. rustc checks that each
  import's name and types match the Rust item (the shims fail to compile otherwise), but nothing checks what
  the Rust code does. A proof that calls into Rust takes the import's contract as an axiom (`--axiom`).
  "Falling back to Rust" is a build fallback, not a proof fallback.
- **C files** are trusted in the same way.
- **The machine code is trusted too.** The arm64 baseline generator, `cc`/ld, rustc and LLVM have no proof
  (Rattle's backend proofs are about x86-64). `--check-with-rustc` is a test, not a proof.

### Native O3 source builds

`--native-o3` runs `rattle build -O3` on all the sources: the original's optimizer, not LLVM as with `--o3`. It writes one
object per crate, as `object -O3` does, or with `--whole-program` one for all. A function that O3 declines gets Quick's code, or the one-pass generator's if Quick
declines it too, and the build names each in crates of yours. It needs a compiler from tools/release/build-native.sh with
`--proved-quick`; others refuse `-O3`. No proof is checked in such a build. C files and refused options are as with `--quick`.

    bash tools/rattle-mac/build.sh tests/rattle-mac/sync.crates --native-o3 -o /tmp/sync-o3

### Experimental Quick source builds

Build a native compiler using tools/release/build-native.sh with --proved-quick. Quick's encoder is then the
proved one. With --quick-arm64 both Quick and the baseline have the older encoder, which isn't proved.
Keep BUILDINFO and SHA256SUMS beside the binary and set RATTLE_BIN to it.
Alternatively, for a release that explicitly includes ARM64 Quick, add `--quick`
to the installer command. It verifies BUILDINFO and installs it with SHA256SUMS
under `share/rattle/quick`. The wrapper checks the compiler digest before use.

For a Rattle program with optional C files, run from rattle/ with a recent bash

    bash tools/rattle-mac/build.sh tools/arm64-port/M7-compact/test.crates --quick -o /tmp/quick-test
    /tmp/quick-test

Quick compiles all sources together and links with cc. It bypasses the per-crate
object store and prebuilt library. Unsupported functions fall back to baseline.
C files use clang with the manifest's cflags. Rust crates are unsupported.
Run `bash tests/rattle-mac/quick-c/check.sh` to compare a 64-bit C call with baseline.
This is for unproved development builds. See ../arm64-port/M5-quick/README.md.

### Standalone arm64 static library for C and Rust

On Apple Silicon, with the native compiler on PATH (or set `RATTLE_BIN`),
rustc 1.82+ and Xcode Command Line Tools, run from the inner `rattle/` directory.
Use a new output directory. This example builds the existing boundary fixture.

```sh
tools/rattle-mac/library.sh kit tools/cargo/tests/boundary/rattle/kit/src/lib.rt ./kit-out
export OUT_DIR="$PWD/kit-out"
clang -arch arm64 -I"$OUT_DIR" tests/rattle-mac/library/consumer.c \
  "$OUT_DIR/librattle_build_objects.a" -o "$OUT_DIR/c-test"
rustc --edition 2021 tests/rattle-mac/library/consumer.rs \
  -L "$OUT_DIR" -l static=rattle_build_objects -o "$OUT_DIR/rust-test"
"$OUT_DIR/c-test"
"$OUT_DIR/rust-test"
```

Run `tests/rattle-mac/library/check.sh` for a clean external build of both
consumers against one archive. It checks the arm64 architecture, concurrent
initialization from C, process arguments, Rattle thread creation, a struct
passed and returned by value and writes to a subslice with surrounding bytes.

The single-crate form adds `std`. For multiple Rattle crates, list each as
`NAME ROOT [DEPENDENCY...]` in dependency order. Use whitespace-separated
fields, no spaces in source paths, and `#` for comments. Relative roots
are resolved from the manifest. Declare standard library dependencies
explicitly. The [two-crate example](../../tests/rattle-mac/library/multi/library.crates)
exports functions from both crates, with `top` calling `base`.

```sh
tools/rattle-mac/library.sh --crates tests/rattle-mac/library/multi/library.crates ./multi-out
```

Use distinct exported C symbol names across all crates. Both modes use
[rattle-build](../cargo/README.md) to generate a host, rename its Mach-O entry
point and archive the Rattle object and Darwin runtime. A separate archive
member provides startup for C. Use ordinary archive linking so Rust can
provide its own startup from the generated bindings. Avoid `-all_load` and
`-force_load`. This path is unproved and does not change the compiler's
standalone `rattle link` mode. For a proof check before
compilation use `--prove` or the Cargo integration. Neither path proves the host ABI.

#### Dynamic library

Put `--dynamic` first to get `libNAME.dylib` as well as the archive. With
`--crates`, the last crate in the manifest names it.

```sh
tools/rattle-mac/library.sh --dynamic kit tools/cargo/tests/boundary/rattle/kit/src/lib.rt ./kit-dynamic
clang -arch arm64 -Ikit-dynamic tests/rattle-mac/library/consumer.c kit-dynamic/libkit.dylib \
  -Wl,-rpath,"$PWD/kit-dynamic" -o c-test
```

It exports the crates' C functions and `rattle_library_init`, which has to
return zero before any other call. Anything that can load a C library can use
it. Rust programs should use the archive, since the generated bindings start
the runtime themselves.

For Python, [rattle-native](../python/README.md) runs this command and writes
a module with checked arguments.

`--prove`, before or after `--dynamic`, runs rattle-prove over the crates first
and stops if a contract doesn't hold. It proves the crates' MIR and nothing
about the library that is made from them.

`--catch-panics`, with `--dynamic`, lets a caller go on after a panic. The
dylib then also exports `rattle_catch_call_NAME` for each export `NAME`, with
the same arguments. If the export panics, this stub returns zeros. After each
call through a stub, `rattle_catch_outcome` says whether it panicked and gives
the message. From the first panic on, the stubs refuse every call: the state
that the panic left is never used. No destructor runs, and locks, memory,
files and threads stay as they were.

- It is not proved, and `--prove` says nothing about it. It changes one
  instruction and five imports in the linked Rattle object and adds
  [catch.c](library/catch.c) and [catch.s](library/catch.s), which say why this
  should be safe. The archive in the output is the ordinary one, and without
  the option nothing changes.
- Rattle frames are abandoned, and never resumed. If the call entered Rattle a
  second time, as through a callback, or if a thread that Rattle started
  panics, the process ends as before. So it does for a stack overflow, a bad
  address and a panic in a call that didn't use a stub.
- `std::process::abort()` comes back too. The compiler makes the same call for
  it as for a `panic!` that prints nothing.
- Other calls that run at that moment go on. One that waits for a lock or a
  thread gives up within about 50 ms, since the lock may never be free. One
  that is stuck elsewhere, as in a read, stays there.
- Keep what the arguments of an abandoned call point to. Threads of the library
  may still use it.
- The generated `rattle_bindings.rs` doesn't use the stubs.

`RATTLE_SRC` names another tree to take `library/`, the runtime and the build
scripts from, such as the one that Homebrew installs beside the compiler.

Each dylib has its own runtime and its own parked thread. Several work in one
process, linked or loaded, also beside one archive that is linked into the
program. The linker binds a program's `rattle_library_init` to one of them, so
that call starts every Rattle library in the process, says on standard error
which one failed, and returns the first error. After `dlopen`, call the new
library's own. Dylibs from before 2026-12-24 start only themselves, so build
those again. An export that is called before its library was started ends the
process with a message that names `rattle_library_init`. Don't free a handle
through another library. `dlclose` leaves
the code in memory, because the runtime's threads never end. The linker signs
the file ad hoc, so sign it again before you distribute it. The assumptions
below apply here too.

#### Foreign-call assumptions

- Use one archive per executable or dylib: a second one is a link error. For C, include
  `rattle.h` and require zero from `rattle_library_init()` before calling any
  export. Startup is shared across threads. Do not cancel threads during
  initialization or change argv or the environment concurrently. For Rust,
  include `rattle_bindings.rs` once and use the generated wrappers. They call
  the Rust runtime initializer automatically.
- Startup parks one thread until process exit. Do not unload the library or
  reuse the initialized runtime in a forked child. Host and library share
  process state. Exit, panic or stack exhaustion can terminate the host.
  Neither side may unwind or longjmp through a foreign call. The one
  exception is a dylib from `--catch-panics`, which jumps from its own panic
  routine to the caller of its own stub.
- The C header declares startup only. Match each exported symbol and its
  Apple arm64 C ABI exactly. Check argument order, scalar widths, alignment,
  struct layout and return type against the generated Rust ffi declarations.
  A slice uses a pointer and a size_t element count. Pass valid, aligned,
  non-null pointers even for empty slices and keep allocations alive. Mutable
  references require exclusive access. Respect all value and lifetime
  preconditions, synchronize shared state and free owned handles exactly
  once through their originating allocator. The same requirements apply to
  callbacks. Symbol checks alone cannot validate them.

The [FFI review and C example](../../docs/FFI-REVIEW.md) describe the startup
failure tests, reserved symbols and the limits of this evidence.

## The Mac's std

`lay_std.py` lays it from `library/std` and `library/std/macos`. Three checks look at what `std/macos` says:
`std_items.py` (public items, against Linux's), `std_specs.py` (the trusted specs, against Linux's) and `std_allows.py`
(which calls each function may make). The last one finds paths in the source by name, so part of the list is only
compared with Linux's (`std_allows.txt` has that part, by reason). std's theorem refuses a call that isn't allowed, and
says nothing of a name too many: once the proofs are accepted, such a name is still only a wider permission.
A fourth, `std_layer.py`, keeps std one library: no new copy of a shared file under `std/macos`, and no system's name
in a shared file that has moved into the layer (`library/std/README.md`).
