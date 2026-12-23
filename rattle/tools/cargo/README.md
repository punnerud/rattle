# Rattle crates in a Cargo project (arm64 macOS)

A Rust project keeps Cargo and crates.io, and writes only its critical parts in Rattle. `cargo build`
compiles those Rattle crates with the native `rattle`, proves them first if asked (a failed proof fails
the build), links them in, and generates Rust bindings with safe wrappers.

```rust
// build.rs
fn main() {
    rattle_build::Config::new()
        .crate_("parser", "rattle/parser/src/lib.rt")
        .prove(true)
        .compile();
}
```

```rust
// src/lib.rs (or main.rs), once per program
include!(concat!(env!("OUT_DIR"), "/rattle_bindings.rs"));

let found = parser::parse_numbers(text.as_bytes(), &mut out); // a safe fn: the crate is proved
```

```toml
# Cargo.toml
[build-dependencies]
rattle-build = { path = "/path/to/rattle/tools/cargo/rattle-build" }
```

The example, [examples/cli-parser](examples/cli-parser), is a clap CLI whose input parsing is a proved
Rattle crate. [tests/boundary](tests/boundary) shows every kind of value across the boundary, and
[tests/run.sh](tests/run.sh) runs the tests. The notes, with the measurements, are in
[../arm64-port/CARGO1/README.md](../arm64-port/CARGO1/README.md).

## Install

You need an arm64 Mac (Apple M1 or newer), and:

| What | Where | Environment |
|---|---|---|
| The native `rattle` | the release `rattle-native-aarch64-macos-2026-12-19` (see [../rattle-mac/README.md](../rattle-mac/README.md)) | `RATTLE_BIN`, else `rattle` on `PATH` |
| Rattle's source tree, for `library/`, `tools/rattle-mac`, `tools/arm64-port/W6.3/selfbuild.py`, `tools/prove/rattle-prove` and the runtime's C half | this repository | `RATTLE_SRC`: its `rattle/` folder (or the repository's root) |
| Rust and Cargo | Homebrew's rustc was tested (1.97.1). If Homebrew's `cargo` doesn't start (`libllhttp`), use rustup's: `RUSTC=/opt/homebrew/bin/rustc ~/.rustup/toolchains/stable-aarch64-apple-darwin/bin/cargo build` | |
| python3, clang, ar | Xcode's command line tools | |

Optional:

| Variable | Default | What |
|---|---|---|
| `RATTLE_STORE` | `~/Library/Caches/rattle-mac/store-<rattle's sha256>`, the same as build.sh's | the content-keyed store of the Rattle steps; the library is compiled once (10 to 20 minutes) |
| `RATTLE_PROVE_CACHE` | `~/.cache/rattle-prove` | rattle-prove's cache: the checked logic and the library's proofs (6.6 GiB, 80 minutes cold) |
| `RATTLE_PROVE_KEY_CACHE` | the cache itself | with the patch in `../arm64-port/CARGO1/patch.diff`: the path to hash in the cache's keys, so that a copy (`cp -Rc`) of a cache hits |
| `RATTLE_PROVE_SOURCE` | `RATTLE_SRC` | the tree that the proofs are made against (its path is in the cache's keys) |
| `RATTLE_PROVE`, `RATTLE_PROVE_THREADS` | `$RATTLE_SRC/tools/prove/rattle-prove`, the jobs | the driver and its threads |
| `RATTLE_BUILD_SLOT` | none | a folder that rattle-build takes as a `mkdir` lock while Rattle steps and proofs run |

The caches are big: put them on a disk with room. Cargo's `-j` (`NUM_JOBS`, at most 4) is the number of
Rattle processes and prover threads.

## The API

| Call | What |
|---|---|
| `Config::new()` | |
| `.crate_(name, root)` | a Rattle crate, `FOLDER/src/lib.rt`, with `specs/` and `proofs/` beside `src/`. Dependencies first. |
| `.deps(&["std"])` | the last crate's dependencies: library crates and crates given before it (default `core`) |
| `.unproved()` | never prove the last crate; all its wrappers are `unsafe fn` |
| `.prove(true)` | run rattle-prove over the other crates first |
| `.jobs(n)`, `.stack_size(bytes)`, `.out_dir(dir)` | processes and threads; `rattle link --stack-size`; where to write |
| `.compile()` | build, or end the build script with the error; `.try_compile()` returns it |

One package has one `Config`: its crates share a Rattle runtime, so give all of them to one call. Packages that each
link Rattle crates can go into one binary. Each has a runtime of its own, so don't free or use a handle of one through
the other, and give their exports different C names: `cargo` may only warn of two with one name.

## What a build does

1. With `.prove(true)`: `rattle-prove --prove-only` over the proved crates, in `OUT_DIR/rattle/prove`.
   The library's proofs come from the cache. A refusal stops the build, and cargo prints the prover's
   message: the goal that is left, its line and what it knows.
2. `tools/rattle-mac/crates.py plan` and `selfbuild.py build`, as `build.sh` runs them: `interface`,
   `codegen-interface` and `object --baseline` of every crate, for `aarch64-macos`, in the store.
3. `rattle link --unproved` of every crate and a generated host crate whose `main` hands its thread to
   Rust. The result is a Mach-O object with the exports and the runtime. Its `_main` is renamed
   `_rattle_build_start` and the package's name and version, so that Rust's `main` stays the program's.
4. clang of `compiler/backend/runtime/darwin/{shim,threads}.c`, and one archive,
   `librattle_build_objects.a`, that cargo links (`cargo:rustc-link-lib=static=...`).
5. The bindings: `OUT_DIR/rattle_bindings.rs`.

`cargo:rerun-if-changed` names every file of each crate's `src/`, `specs/`, `lemmas/` and `proofs/` (and the
folders, for new files) and the `rattle` binary, so an edit that touches only Rust runs none of this. An
edit of a Rattle crate reruns the build script, and the store and the prover redo only that crate. Every
command and its time goes to `OUT_DIR/rattle/rattle-build.log`.

## The bindings

For each exported `extern "C" fn` (`#[unsafe(no_mangle)]` or `#[unsafe(export_name = "..")]`) in a crate's
`src/`, the generated module `CRATE` has:

- `CRATE::ffi::NAME`, the raw declaration: a slice is two parameters, its address and its length;
- `CRATE::NAME`, a wrapper that starts the runtime (below) and takes slices as slices. Its doc comment is
  the Rattle header and every clause as written;
- each `#[repr(C)]` struct of the crate, with `Clone, Copy` only if the Rattle struct is `Copy`, and each
  `pub const` integer;
- an opaque `#[repr(C)]` type for a Rattle struct that only crosses behind a pointer: a handle.

A wrapper is a safe `fn` only if its crate was proved in this build, it is not an `unsafe extern "C" fn`,
it has no `requires` and it takes no raw pointer. Otherwise it is an `unsafe fn` that says why. That
matters: **unproved Rattle code checks no index and no overflow at run time** (an index out of bounds in
an unproved crate reads past the end), so only a proof makes a call safe in Rust's sense.

The names and types come from the export's header in the source. They are checked against the linked
object's symbols: a binding that the object lacks, or an export with no binding, fails the build.

| Rattle, in an `extern "C" fn` | Raw `ffi` | Wrapper |
|---|---|---|
| `u8`..`u64`, `i8`..`i64`, `usize`, `isize`, `f32`, `f64`, `bool`, `char`, `c_int` and the like | the same | the same |
| `&[T]`, `&mut [T]` (T a scalar or `#[repr(C)]` struct) | `*const T, usize` / `*mut T, usize` | `&[T]` / `&mut [T]` |
| `&T`, `&mut T`, `Option<&T>` | the same | the same |
| `*const T`, `*mut T` | the same | the same (an `unsafe fn`) |
| a `#[repr(C)]` struct by value | the struct | the struct |
| any other struct of the crate, behind a pointer | an opaque type | the same |
| `&str` | refused by Rattle: pass `&[u8]` (`text.as_bytes()`) | |

Generic, `where`, array and tuple types, references as results, and function pointers are not bound: the
build stops and names the item. Write that binding by hand from the `ffi` module's pattern.

## The runtime when Rust is the main program

- **Start.** The Rattle object is a program whose `main` parks. `rattle_runtime::init()` runs its start
  once, on a thread named `rattle-main`, with libSystem's argc, argv and environment, and returns when
  Rattle's `main` has parked. Every wrapper calls it, so nothing needs calling first. A raw `ffi` call
  before it ends the process with SIGILL.
- **Allocators.** Rattle has its own heap (`std::alloc::Heap`, pages by `mmap`). Rust's allocator is
  untouched. Memory goes back to the heap that made it: a Rattle-owned value crosses as a handle, and
  Rattle exports its free function (see `kit_bytes_*` and `kit_counter_*` in tests/boundary). Better, the
  caller owns the buffer and Rattle writes into a `&mut [T]`, as cli-parser does.
- **Threads.** Any Rust thread may call any export at any time. Its first call gives it Rattle's thread
  locals, which are dropped when it ends. Rattle code may spawn threads of its own.
- **Stacks.** Rattle code never runs on Rust's stack: each call from a Rust thread borrows a Rattle stack of
  the link's size (8 MiB, `.stack_size(bytes)`), so a Rust thread with a 64 KiB stack can make a deep
  Rattle call. A Rattle stack overflow ends the process with SIGTRAP.
- **Panics.** Rattle has no unwinding: a panic ends the process with SIGILL, at once, without running Rust's
  destructors or flushing Rust's buffered output. `init()` installs a handler that first prints
  `rattle-build: SIGILL: a Rattle function panicked` (or SIGTRAP: a stack overflow) on standard error, unless
  the program has its own handler. A proved `#![total]` crate can't panic.
- **I/O.** Rattle's std calls libSystem directly (P5.2). Rattle code that prints has its own buffers, which
  Rust's exit doesn't flush; keep I/O on the Rust side.
- **Exit.** The process ends as Rust ends it; the parked thread goes with it. If Rattle code calls
  `exit`, libSystem's `exit` runs, and Rust's buffered output is lost.

## Limits

- arm64 macOS only (`TARGET` and `HOST` `aarch64-apple-darwin`), and only for executables: the object needs
  `__mh_execute_header`, so Cargo's `cdylib` and `dylib` can't hold Rattle crates. `library.sh --dynamic` can make a dylib. `cargo test` binaries are fine.
- Apple's `ld` crashes on 1 GiB of data unless it gets `-no_fixup_chains`. Above 1,000,000,000 bytes `rattle-build` gives
  it that for this package's programs and tests. Cargo doesn't pass it on to a program in another package, so there set
  `RUSTFLAGS="-C link-arg=-Wl,-no_fixup_chains"`.
- The runtime calls functions that came with macOS 13.0. The program's header has what Cargo asks for, though, which is
  macOS 11.0 unless `MACOSX_DEPLOYMENT_TARGET` says otherwise. Set it to 13.0 for a header that is right,
  and use rustup's Rust: the standard library of Homebrew's is built for the macOS that it is installed on.
- The Rattle code is built by the baseline arm64 generator, which is tested, not proved (see below).
- `extern "Rust"` imports in the Rattle crates are not wired up (build.sh does that for Rattle programs).
- The proofs of the crates outside the library are redone in each OUT_DIR (a new profile, a new copy).

## What is proved, and what is trusted

- **Proved** (with `.prove(true)`): each proved crate's MIR against its contracts, by `rattle theorem` and
  `typing`, with the library's proofs from the cache. For an exported function that means: no index out of
  bounds, no overflow, no panic in a `#![total]` crate, termination, and each `ensures`, for every input
  that meets its types and `requires`.
- **Assumed:** that Rust calls each export with valid values of its types (a `&[u8]` that is really that many
  bytes, a `bool` that is 0 or 1, a pointer from the matching constructor) and meets its `requires`. The
  safe wrappers make Rust's type system check the first, and are `unsafe fn` where a `requires` remains.
- **Trusted, not proved:** the arm64 code (the baseline generator compiles the same sources that were
  proved), the hosted runtime and its C half, rattle-build's host crate, its renaming of `_main`, its
  bindings (checked by name against the object, by type only against the source text), ld, rustc and the
  Rust code itself.
