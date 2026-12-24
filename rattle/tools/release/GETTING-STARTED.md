# Getting started with Rattle on an Apple silicon Mac

## Homebrew

On an Apple Silicon Mac with macOS 13 or newer and Xcode Command Line Tools, run

```sh
brew install punnerud/rattle/rattle-macos
echo 'fn main() -> u8 { println!("Hello from Rattle"); 0 }' > hello.rt
rattle-mac hello.rt -o hello
./hello
```

The [tap](https://github.com/punnerud/homebrew-rattle#run-your-first-program) includes
the native compiler, standard library and build tools. Homebrew installs Bash and Python automatically.
The single-file command uses the prebuilt library and Rattle’s own linker. Use `rattle-mac` in place of
`tools/rattle-mac/build.sh` in the examples below. The package is named `rattle-macos`
and the compiler is named `rattle`.
For the examples that use a checkout, follow the instructions below.

### Change a program while it runs

This is experimental. It comes with the Homebrew package from version 2026.12.23.3: `brew upgrade rattle-macos` updates an older one.

```sh
rattle-live new counter
cd counter
rattle-live
```

Open the address that it prints, change `STEP` in `app/src/main.rs` and save. The new code takes over, and the count is
kept. Press **Mark** and click something on the page, and `rattle-trace` in the same folder gives the line behind it.
It works only for programs with the crate `traceable`, which `new` puts in the folder. Saving a file runs its code, and so
can a yes on the page, so keep the address to yourself. Nothing about these tools is proved.
[More, and its limits](../trace-back/README.md#write-your-own-program).

## Manual installation and examples

This guide installs the native `rattle` for arm64 macOS, builds a first program, calls a Rust crate,
and proves a program. Every command below was run as shown, on an M3 Pro with macOS 26.7, and the output
is the real output (a long line is cut with `…`; the paths are those of that run).

You need:

- an Apple silicon Mac (M1 or newer) with macOS 13 or later; the release is one build for all of them;
- Xcode's command line tools (clang, cc, codesign), and python3;
- a checkout of this repository with the release's `library/` (the commit in the release's `BUILDINFO`,
  or a later one where `library/` is unchanged): `build.sh` and the prover read `library/`, `logic/` and
  the runtime's C half from it, and the library bundle matches only the same library sources. Below,
  `$RATTLE_SRC` is its `rattle/` folder. Sections 1 to 3 and 5 ran with REL1's release candidate (sha256
  `ced78832…`), from a `git archive` of `498f528f4` with REL1's `tools/release` and `tools/rattle-mac/build.sh`;
  section 4 ran with REL2's (sha256 `5b3a72f7…`, `tools/arm64-port/REL2/README.md`), from a checkout of
  `f2418174f` with REL2's patch;
- for Rust crates, rustc and cargo (Homebrew's rustc 1.97.1 and rustup's stable cargo 1.96.0 were used;
  Homebrew's cargo does not start on this Mac, and `build.sh` falls back to rustup's, which is the
  `Abort trap: 6` in the output below).

**Disk space.** `build.sh` keeps a content-keyed build store in `$RATTLE_STORE` (default
`~/Library/Caches/rattle-mac`), and the prover keeps its cache in `$RATTLE_PROVE_CACHE` (default
`~/.cache/rattle-prove`). The store is about 30 MB per program like these and grows with every new
compiler and program; the proof cache of the standard library is several GB. On a small internal disk, put
both on a big one:

```sh
export RATTLE_STORE=/Volumes/<big disk>/rattle-store
export RATTLE_PROVE_CACHE=/Volumes/<big disk>/rattle-prove
```

`build.sh` prints the store's path and size at the end of every build.

## 1. Install

`tools/release/install.sh` downloads a release's `rattle-aarch64-macos` and the library bundle
`rattle-lib-aarch64-macos.tar.gz` (with `gh` if it is logged in, else `curl`), checks both against the
release's `SHA256SUMS`, removes macOS's quarantine attribute, checks the signature and `rattle --help`, and
installs `PREFIX/bin/rattle` and `PREFIX/share/rattle/rattle-lib-aarch64-macos/` (default prefix
`~/.local`):

```sh
$RATTLE_SRC/tools/release/install.sh --tag <release tag> [--sha256 <sha256 from the release notes>]
```

Releases are pre-releases for now, and GitHub's "latest" never is one, so give `--tag`
(`gh release list -R punnerud/rattle-mpe` lists them). `--from DIR` installs from a folder that already holds
the assets: a downloaded release or `tools/release/build-native.sh`'s `dist/`. That is how it ran here:

```text
$ nice -n 10 /Volumes/StorSSD/rattle/scratch/rel1/src-guide/rattle/tools/release/install.sh --from /Volumes/Sto…
install.sh: assets from /Volumes/StorSSD/rattle/scratch/rel1/dist
rattle-aarch64-macos: OK
rattle-lib-aarch64-macos.tar.gz: OK
install.sh: installed /Volumes/StorSSD/rattle/scratch/rel1/guide/prefix/bin/rattle (sha256 ced78832e9695dd2...)
install.sh: installed the library bundle in /Volumes/StorSSD/rattle/scratch/rel1/guide/prefix/share/rattle/ratt…
install.sh: add it to your PATH: export PATH="/Volumes/StorSSD/rattle/scratch/rel1/guide/prefix/bin:$PATH"
install.sh: tools/rattle-mac/build.sh keeps its build cache in $RATTLE_STORE (default ~/Library/Caches/rattle-m…
[exit 0]
```

The bundle holds `core`, `os`, `access`, `global`, `alloc`, `heap` and `std`, compiled by this same
`rattle` (interface, codegen interface and object of each), and the runtime's C half: 7.6 MB. `build.sh`
finds it beside `bin/` and copies it into the store, so the standard library is not compiled again. Here
hello's first build took 9 to 11 s with the bundle and 138 s without it (521 s in a busier run), and the
program was the same, byte for byte. `RATTLE_LIB=none` (or `--lib none`) turns it off.

## 2. Hello, world

A program is a `.crates` file: one line per crate, `NAME ROOT DEPENDENCIES...`. The library's crates
(`std` and those below it) are added when named.

```text
$ mkdir -p hello/src && cd hello && printf '%s\n' 'fn main() -> u8 {' '    println!("Hello, world!");' '    0' …
fn main() -> u8 {
    println!("Hello, world!");
    0
}
hello src/main.rt std
[exit 0]
```

```text
$ cd hello && time nice -n 10 /Volumes/StorSSD/rattle/scratch/rel1/src-guide/rattle/tools/rattle-mac/build.sh h…
rattle-mac: rattle /Volumes/StorSSD/rattle/scratch/rel1/guide/prefix/bin/rattle (sha256 ced78832e9695dd2), stor…
rattle-mac: program hello: 8 Rattle crates, 0 Rust, 0 C
rattle-mac: library bundle /Volumes/StorSSD/rattle/scratch/rel1/guide/prefix/bin/../share/rattle/rattle-lib-aar…
ok 8 / 8; ran 3 steps; adopted 0 crates from selfbuild-2; linked: None
rattle-mac: phase rattle 4.4 s (selfbuild exit 0)
rattle-mac: phase link 4.0 s
rattle-mac: phase mac-link 0.2 s (cc); built /Volumes/StorSSD/rattle/scratch/rel1/guide/work/hello/hello in 11.…
rattle-mac: store /Volumes/StorSSD/rattle/scratch/rel1/guide/rattle-store/store-ced78832e969:  27M (set RATTLE_…

real	0m11.703s
user	0m9.269s
sys	0m1.873s
Hello, world!
[exit 0]
```

The phases are: `rattle` compiles each crate into the store (here only `hello`: the library came from the
bundle); `link` links them into a Mach-O object; `mac-link` links that with the runtime's C half by `cc`
and checks the signature. `--self-link` uses `rattle link --executable` instead of `cc` (here: built in 2.1 s, the same output).
`tools/rattle-mac/README.md` has the rest of `build.sh`'s options (`--help` lists them).

## 3. Calling a Rust crate

A crate line `NAME rust:PATH/Cargo.toml` is a Rust crate, built by `cargo build --offline`. The Rattle side
declares what it calls in an `extern "Rust"` block, with `#[rust_path]` naming the Rust crate. Here
`adler2` from crates.io (already in `~/.cargo/registry`, as `--offline` needs). The command copies
`main.rt` from an earlier folder; `cat` shows it:

```text
$ mkdir -p adler/src && cp /Volumes/StorSSD/rattle/scratch/rel1/gs/adler/src/main.rt adler/src/ && cd adler && …
#[rust_path = "adler2"]
extern "Rust" {
    fn adler32_slice(data: &[u8]) -> u32;
}

fn main() -> u8 {
    let checksum = adler32_slice(b"Wikipedia");
    println!("adler32(\"Wikipedia\") = {:08x}", checksum);
    0
}
adler2 rust:~/.cargo/registry/src/index.crates.io-1949cf8c6b5b557f/adler2-2.0.1/Cargo.toml
adler  src/main.rt std adler2
[exit 0]
```

```text
$ cd adler && nice -n 10 /Volumes/StorSSD/rattle/scratch/rel1/src-guide/rattle/tools/rattle-mac/build.sh adler.…
rattle-mac: rattle /Volumes/StorSSD/rattle/scratch/rel1/guide/prefix/bin/rattle (sha256 ced78832e9695dd2), stor…
rattle-mac: program adler: 8 Rattle crates, 1 Rust, 0 C
rattle-mac: rustc 1.97.1 (8bab26f4f 2026-07-14) (Homebrew) (LLVM version: 22.1.8)
rattle-mac: library bundle /Volumes/StorSSD/rattle/scratch/rel1/guide/prefix/bin/../share/rattle/rattle-lib-aar…
ok 8 / 8; ran 3 steps; adopted 0 crates from selfbuild-2; linked: None
rattle-mac: phase rattle 4.1 s (selfbuild exit 0)
rattle-mac: phase shims 5.0 s (adler)
/Volumes/StorSSD/rattle/scratch/rel1/src-guide/rattle/tools/rattle-mac/build.sh: line 258: 10501 Abort trap: 6 …
/Volumes/StorSSD/rattle/scratch/rel1/src-guide/rattle/tools/rattle-mac/build.sh: line 258: 10502 Abort trap: 6 …
rattle-mac: cargo ~/.rustup/toolchains/stable-aarch64-apple-darwin/bin/cargo (cargo 1.96.0 (30a34…
rattle-mac: cargo: --extern adler2=/Volumes/StorSSD/rattle/scratch/rel1/guide/work/adler/adler.build/cargo/targ…
rattle-mac: phase rust 1.8 s (7163816 bytes; native libs -lSystem -lc -lm)
rattle-mac: phase link 3.7 s
rattle-mac: phase mac-link 0.3 s (cc); built /Volumes/StorSSD/rattle/scratch/rel1/guide/work/adler/adler in 17.…
rattle-mac: store /Volumes/StorSSD/rattle/scratch/rel1/guide/rattle-store/store-ced78832e969:  27M (set RATTLE_…
adler32("Wikipedia") = 11e60398
[exit 0]
```

`rattle shims` writes the glue for the `extern "Rust"` block, cargo builds `adler2`, and both are linked
into the program. If Homebrew's `cargo` does not start, `build.sh` finds rustup's (as here).

## 4. Proving a program

`--prove` runs the proof driver, `tools/prove/rattle-prove`, over the program's Rattle crates: for each crate
it checks the contracts and proofs, and then a verdict over the whole program. The driver then compiles the
crates itself, from the sources that the verdict holds for, and links them; that executable is what `build.sh`
gives you. A crate's folder holds `src/`, and `specs/`, `lemmas/` and `proofs/` beside it. The example is
`tools/arm64-port/M4.3/crates`: a library with a contract, and a program that calls it within it, both on
`std`. Its proofs are in `mylib/proofs/Lib.antt`.

```text
$ mkdir -p proved && cp -R /Volumes/StorSSD/rattle/scratch/rel2/wt/rattle/tools/arm64-port/M4.3/crates/mylib /V…
//! A contracted library crate.
#![total]
pub fn next(n: u8) -> u8 requires { n < 42 } ensures { result ≤ 42 } { n + 1 }
//! The program: it calls mylib within its contract.
#![total]
fn main() -> u8 { mylib::next(41) }
mylib mylib/src/lib.rt std
app   app/src/main.rt std mylib
[exit 0]
```

The first `--prove` also proves the library crates the program needs, `std` included, and the checked logic,
once, into `$RATTLE_PROVE_CACHE`. Here, with `RATTLE_PROVE_ARGS="--threads 4"` (the default is a thread per
core), that took 66 minutes (`phase prove 3933.5 s`: the logic 0.3 min, core 28 min, os to heap 5 min, std
30.5 min, then the program and the objects), and 6.7 GB of cache:

```text
$ cd proved && time nice -n 10 /Volumes/StorSSD/rattle/scratch/rel2/wt/rattle/tools/rattle-mac/build.sh app.cra…
rattle-mac: rattle /Volumes/StorSSD/rattle/scratch/rel2/guide/prefix/bin/rattle (sha256 5b3a72f703b4e45b), stor…
rattle-mac: program app: 9 Rattle crates, 0 Rust, 0 C
rattle-mac: phase prove 3933.5 s (/Volumes/StorSSD/rattle/scratch/rel2/wt/rattle/tools/prove/rattle-prove exit …
rattle-mac: proved: /Volumes/StorSSD/rattle/scratch/rel2/guide/work/proved/next is the driver's executable, com…
rattle-mac: built /Volumes/StorSSD/rattle/scratch/rel2/guide/work/proved/next in 3936.0 s

real	65m35.997s
user	195m25.932s
sys	3m6.423s
next exit 42
[exit 0]
```

After that, a proved build only proves the program's own crates. `next` is the driver's executable, byte for
byte; beside it in `next.build/prove/` are the MIR that the verdict checked (`next.mir`) and the list of the
objects it was linked from (`objects.tsv`):

```text
$ cd proved && time nice -n 10 /Volumes/StorSSD/rattle/scratch/rel2/wt/rattle/tools/rattle-mac/build.sh app.cra…
rattle-mac: rattle /Volumes/StorSSD/rattle/scratch/rel2/guide/prefix/bin/rattle (sha256 5b3a72f703b4e45b), stor…
rattle-mac: program app: 9 Rattle crates, 0 Rust, 0 C
rattle-mac: phase prove 13.6 s (/Volumes/StorSSD/rattle/scratch/rel2/wt/rattle/tools/prove/rattle-prove exit 0;…
rattle-mac: proved: /Volumes/StorSSD/rattle/scratch/rel2/guide/work/proved/next is the driver's executable, com…
rattle-mac: built /Volumes/StorSSD/rattle/scratch/rel2/guide/work/proved/next in 15.5 s

real	0m15.641s
user	0m15.802s
sys	0m4.975s
next exit 42
next is the driver's executable
next
next.mir
next.mir.cache
objects.tsv
stage
work
[exit 0]
```

**Without `--prove`, nobody checks what the language asks you to prove.** Rattle's operators have conditions
(see [the table](../../docs/GUIDE.md)), and they aren't checked at run time either. The one that surprises a Rust programmer
is `as`: the number must fit. So `v as i32` with `v: u32 = 0xffffffe4` is invalid in Rattle, though it gives -28 in Rust.
A proof refuses it, but an unproved build compiles it, and the program goes on with a wrong number.

**A proved build is not the same program as an unproved one.** The proved `std` is compiled with
`--feature std/linux-calls`, as it was proved: it makes Linux's system calls, which the runtime's shim carries
out with libSystem. Without `--prove`, `build.sh` compiles `std`'s libSystem layer, which calls libSystem
directly, and no proof covers it (section 6). Both exit 42 here:

```text
$ cd proved && nice -n 10 /Volumes/StorSSD/rattle/scratch/rel2/wt/rattle/tools/rattle-mac/build.sh app.crates -…
rattle-mac: phase mac-link 0.5 s (cc); built /Volumes/StorSSD/rattle/scratch/rel2/guide/work/proved/next-unprov…
rattle-mac: store /Volumes/StorSSD/rattle/scratch/rel2/guide/rattle-store/store-5b3a72f703b4:  28M (set RATTLE_…
next-unproved exit 42
next and next-unproved differ
[exit 0]
```

With `RATTLE_SHIM_LOG=2`, the runtime's shim logs each Linux call that it carries out. A proved program that
prints, `tests/rattle-mac/prove/hello` (its `main` is `#[unconfined]`, since `println!` may do any IO), shows its
`write` there; the unproved build of the same program calls libSystem's `write` directly, and the shim logs
nothing (`tests/rattle-mac/prove.sh`'s case `io`):

```text
$ build.sh prove-io.crates -o hi --prove; build.sh prove-io.crates -o hi-unproved
$ RATTLE_SHIM_LOG=2 ./hi
Hello, world!
rattle-shim: write(0x1, 0x1154cfe90, 0xe, 0x11020c260, 0x1001, 0x1001) = 14
$ RATTLE_SHIM_LOG=2 ./hi-unproved
Hello, world!
```

A call outside the contract is refused, and nothing is built (`build.sh` exits 5):

```text
$ cd proved && sed -i '' 's/next(41)/next(42)/' app/src/main.rt && cat app/src/main.rt && nice -n 10 /Volumes/S…
//! The program: it calls mylib within its contract.
#![total]
fn main() -> u8 { mylib::next(42) }
rattle-mac: rattle /Volumes/StorSSD/rattle/scratch/rel2/guide/prefix/bin/rattle (sha256 5b3a72f703b4e45b), stor…
rattle-mac: program app: 9 Rattle crates, 0 Rust, 0 C
rattle-mac: phase prove 30.0 s (/Volumes/StorSSD/rattle/scratch/rel2/wt/rattle/tools/prove/rattle-prove exit 1;…
rattle-prove: alloc: proved already (/Volumes/StorSSD/rattle/scratch/rel2/pcache/crates/alloc-1efab0a388c667ade…
rattle-prove: heap: proved already (/Volumes/StorSSD/rattle/scratch/rel2/pcache/crates/heap-2ea3fcc5cd36f380cef…
rattle-prove: std: proved already (/Volumes/StorSSD/rattle/scratch/rel2/pcache/crates/std-07126383da4e559a4c5b)
rattle-prove: mylib: interface
rattle-prove: mylib: contracts
rattle-prove: mylib: theorem
rattle-prove: mylib: typing
rattle-prove: app: interface
rattle-prove: app: contracts
rattle-prove: app: theorem
error: change the statement, or bring in a hypothesis that rules out the values shown — `grind_qf`: the goal do…
 --> /Volumes/StorSSD/rattle/scratch/rel2/guide/work/proved/app/proofs/Lib.antt:5:28
  |
5 | main-next-requires known = grind_qf
  |                            ^^^^^^^^
      The hypotheses hold, and the goal fails, where it asks for `next-requires-as-written {𝓁} record {} known.…
      (to paste this, add: from Rattle.mylib.contracts use next-requires-as-written)

found 1 error
rattle-prove: the theorem step of app failed (exit 1)
build.sh exit 5
ls: next2: No such file or directory
[exit 1]
```

`RATTLE_PROVE_ARGS` passes options to `rattle-prove` (for example `--threads 4`). The cache is
specific to one `rattle` binary and one source folder: its keys hold the compiler's sha256 and the
absolute paths of the sources. A copied cache (`cp -Rc`) hits only with `--key-cache OLD` (or
`RATTLE_PROVE_KEY_CACHE=OLD`), where OLD is where it was made, and `--key-source` (or
`RATTLE_PROVE_KEY_SOURCE`) for a source folder at another path.

A program whose Rattle crates call Rust or C can't be proved for aarch64-macos yet: the verdict there has no
`--image`, so it takes no axioms for foreign code, and `build.sh --prove` stops with exit 5 and says so. Rust
or C that the Rattle crates don't call can be linked to a proved program (`tools/rattle-mac/README.md`).

## 5. Rattle inside a Cargo project

An ordinary Rust project can keep Cargo and crates.io and write only some crates in Rattle, proved or
not: `tools/cargo/rattle-build` is a build-dependency that compiles (and with `.prove(true)` proves) them
from `build.rs` and generates safe Rust bindings. The guide is [tools/cargo/README.md](../cargo/README.md),
and its example is [tools/cargo/examples/cli-parser](../cargo/examples/cli-parser).

Here is the example, copied and built as a user would, with the `rattle` and the caches above:

```text
$ cp -R $RATTLE_SRC/tools/cargo/examples/cli-parser . && cd cli-parser && sed -i "" "s#\"../../rattle-build\"#\…
fn main() {
    rattle_build::Config::new()
        .crate_("parser", "rattle/parser/src/lib.rt")
        .prove(true)
        .compile();
}
[build-dependencies]
rattle-build = { path = "/Volumes/StorSSD/rattle/scratch/rel1/src-guide/rattle/tools/cargo/rattle-build" }
[exit 0]
```

```text
$ cd cli-parser && time RUSTC=/opt/homebrew/bin/rustc nice -n 10 ~/.rustup/toolchains/stable-aarch64-apple-darw…
   Compiling clap_derive v4.6.1
   Compiling clap v4.6.1
    Finished `dev` profile [unoptimized + debuginfo] target(s) in 1m 28s

real	1m28.286s
user	2m0.381s
sys	0m13.326s
numbers: [3, 10, 250]
count: 3
sum: 263
[exit 0]
```


## 6. What is proved, and what is trusted

What a proof gives you, for a program built with `--prove`:

- every Rattle crate of the program, and the library crates it uses, meets its contracts (`requires`,
  `ensures`), and its MIR, the compiler's intermediate form, has no undefined behaviour (memory safety
  included, and no arithmetic overflow), also in `unsafe` code;
- every call is checked against the callee's contract, across crates, and the verdict holds for the
  whole program's MIR (section 4 shows a refused call).

What you trust, and is not proved:

- **AnTT**, the checker that checks the proofs (its Rust implementation), and the `rattle` binary itself,
  which links AnTT and is built without checking proofs. This release was built from a clean
  `git archive` of the commit in `BUILDINFO`, by the stage 2 compiler named there
  (`tools/release/build-native.sh`, with its inputs' sha256 in `BUILDINFO`).
- **The front end**, which turns source into MIR: it is proved memory safe, but trusted to be correct.
- **The arm64 code generator.** For x86-64 Linux, the backend's theorem carries the proof down to the
  executable. For aarch64-macos, the verdict checks the MIR and then the executable is compiled from the same
  sources by the baseline arm64 generator (`object --baseline`, `link`), which is tested (byte-identical
  results, the test suites, `tests/rattle-mac/run.sh`) but not proved. `build.sh --prove` gives you that
  executable, the one the proof driver compiled and linked (`tests/rattle-mac/prove.sh` checks it).
- **The system-call layer, which differs between a proved and an unproved build.** A proved macOS build goes
  through the Linux-call layer and the runtime shim: `std` is proved and compiled with
  `--feature std/linux-calls`, so it makes Linux's system calls, and the runtime's shim
  (`compiler/backend/runtime/darwin/shim.c`) carries each one out with libSystem. What each call may write and
  answer is the logic's table (`logic/linux/signatures/src/Shapes.antt`), the same one x86-64 Linux trusts; the
  shim that turns it into libSystem calls is trusted, unproved C. An unproved build (no `--prove`) uses `std`'s
  libSystem layer (`library/std/src/sys/darwin.rt` and `sys/macos/`) directly: shorter, and covered by no proof.
- **The rest of the platform**: the rest of the runtime's C half (`threads.c`), clang, `cc`/`ld` (or
  `rattle link --executable`, Rattle's own Mach-O writer), libSystem and the macOS kernel.
- **Foreign code**: Rust and C crates are never proved. What the Rattle side assumes about an
  `extern "Rust"` or `extern "C"` function is an axiom.
- **The library bundle** is prebuilt objects. They are selfbuild's own store entries, keyed by the
  `rattle`'s sha256 and the library's sources, so a bundle from another `rattle` is not used; to not trust
  it, build with `RATTLE_LIB=none`, which gives the same program, byte for byte. A `--prove` build does not
  use it: the proof driver compiles the library itself, from the sources it proved.

Without `--prove`, nothing is proved, and an unproved Rattle crate checks no index and no overflow at run
time: the compiled code relies on the proof. A proved program can still stop when it runs out of stack or
heap. The repository's [threat model](../../docs/THREAT_MODEL.md) lists the trusted base and the known holes.
