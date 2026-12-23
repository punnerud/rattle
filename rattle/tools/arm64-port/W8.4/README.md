# W8.4: the cross route to an arm64-emitting compiler, and diverse double-compiling

**Status (2026-12-19 17:30).** I could build the cross route and run it from start to finish, but the
native compiler it gives **does not work yet**. It crashes at start-up, in the table runtime (see
**Blocker**). For that reason there is no `READY` file.

What does work:
- **C2.** C2 builds on the Mac. It is an x86-64 ELF of the arm64-emitting compiler.
- **Compiling on Linux.** C2 runs on x86-64 Linux on Modal. It compiled all 58 crates for
  `aarch64-macos` (174 steps) and linked them into a Mach-O object.
- **The Mac link.** On the Mac, `cc`, the shim, `threads.o` and the signature turn that object into a
  signed arm64 program.
- **A small program.** C2 also cross-compiled core plus an app, and that program runs natively with
  exit 42.

The comparison with W6.1's stage 1 is dropped, because W6.1's rebuild was stopped. It still ran
before the fixes, on the tree as it then was: **174 of 174 outputs were byte-identical** between
- W6.1's stage0-built stage 1, run natively on the Mac, and
- C2, run on x86-64 Linux.

## Blocker: the table runtime's listings assume x86 calls

The native program `scratch/w8-W8.4/native/stage1/bootstrap` (sha256 `f7d9d44f...dd0b`) exits 139 with
`--help`. From the crash report (`~/Library/Logs/DiagnosticReports/bootstrap-2026-12-19-172017.ips`):
- `EXC_BAD_ACCESS` at address `0xe`;
- pc at `_table_114+4`, called from `_table_0+32`, called from `_main`.

The disassembly (`objdump -d`) shows the cause:

```
_table_0:   sub sp, sp, #0x590 ; stur x0,[sp,#-0x10] ; stur x1,[sp,#-0x18] ; ... ; mov x8, sp
            mov x2, #0 ; bl _table_114 ; add sp, sp, #0x590 ; ret
_table_114: ldur x3, [sp, #-0x8] ; ldrh w3, [x3, #0xe]      <- [sp-8] was never written
```

The table routines are the listings in `table_listings`, generated from
`compiler/backend/abi/tables/assembly/src/Print.antt` and assembled by `tables/src/line.rt`. They are
x86 code: 280 `Refer(Call, ..)` and 296 `Ret`. They lean on x86's `call`, which pushes the return
address, so a callee's `[rsp-8]` is the caller's `[rsp-16]`, the arguments the caller left below its
own rsp. The A64 assembler lowers `Call` to a plain `bl`, which has two effects:
1. The callee reads the wrong slots.
2. A routine that calls another loses x30, so its own `ret` goes wrong.

The x86 behaviour cannot be copied with sp. macOS enforces 16-byte sp alignment: `sub sp,sp,#8;
str x0,[sp]` dies with SIGBUS, checked here (exit 138).

Nothing in the `tables` crate is specific to A64. No other code path ran these listings on A64 before:
stage0's backend-a64 has its own runtime, and the core-only app never enters a table routine.

Possible fixes. None is done; this is a design choice for the port:
- **(a) A virtual stack pointer for table code (my proposal).** In `tables/src/line.rt`, when
  `Instruction::WRITES_A64` holds, let table code address its stack through a register that is free
  in the port's map (x9 to x15) instead of sp:
  - *Entry from compiled code* sets it to `sp - 8` and moves sp below the routine's frame.
  - *`Call`* becomes: lower it by 8, store x30 there, `bl`, load x30, raise it by 8.
  - *rsp-based addresses, and `mov r, rsp`*, use it.
  - The x86 offsets then stay as they are.
- **(b)** Write A64 listings in `Print.antt`.
- **(c)** Change the listing convention so that it does not share the red zone across calls.

## The route, as run

### 1. C2 (`build-c2.sh`)

**Sources:** `scratch/w8-W8.4/c2src`.
- git archive of 2a2075b (`git -C /Volumes/StorSSD/rattle archive 2a2075b`), then `patch -p1` of:
  - `W6.1/patch.diff`
  - `W6.3/source-fixes.diff`. It applies cleanly. Of the 58 crates, it touches only `link`'s
    `macho/object.rt` and `macho/symbols.rt`. Its other 10 files are proof-only crates, not in the
    list.
  - `scratch/w8-shared/relocations-fix.diff` (W6.1's WordLow/WordHigh fix). It applies to the
    2a2075b tree, and the result is byte-identical to `relocations.rt.w6-1-fix`.
  - `relocations-subtractor.diff` (mine, below).
- Without the two relocation fixes, the result equals `scratch/w6-W6.1/tree/rattle/compiler`
  (`diff -rq`), except for the source-fixes.

**Generated crates:** `generate.sh` with `RATTLE_TARGET=aarch64-macos`.
- This is W6.3's script, with `assembler()` also extracted from `steps.sh`. W6.3's version fails with
  `assembler: command not found` on W6.1's `steps.sh`, which hashes the wrong crate set.
- With `RATTLE_TARGET=aarch64-macos`, it reproduces W6.1's own `compiler_source` exactly:
  - `0fc68132f1393925` for W6.1's first tree;
  - `059c9165ee576dde` for its tree with the relocations fix.
- C2's final `compiler_source` is what the script writes for C2's own sources: `27328e0ba6a8bbad`.

**Compiler:** the native x86-emitting stage 1, `scratch/w6-W6.3/stage1/bootstrap`, sha256
`6678f0ef...3829`. It ran as a `cp -c` copy named `.../stage1/bootstrap`.

**Crate list:** `c2.crates`. This is W6.1's 58-crate `bootstrap.crates`, with roots moved to the
clone.

**Command:**

```sh
W=/Volumes/StorSSD/rattle/scratch/w8-W8.4 tools/arm64-port/W8.4/build-c2.sh
```

It runs `selfbuild.py build --compile-target x86_64-linux --jobs 4 --link` under `.buildlock-i` with
nice 10. The first clean build: 58/58 ok, 174 steps, 514 s wall, 1540 s user, link 14.5 s. Later
fixes rebuild only `link`, `compiler_source` and `cli`, 9 steps in 35 s.

| C2 | sources | sha256 |
|---|---|---|
| first | no relocation fixes, `compiler_source` pinned to W6.1's | `bba22ad69df27f091eb6694ad492753532c853a47f1dc916ef2efd959cfe2a6e` |
| with W6.1's fix | pinned to `059c9165ee576dde` | `275706c1753f30426c823673c41a1182b4894545a72335f48151ea2ca31d2e33` |
| **C2b (current)** | + SUBTRACTOR fix, own `compiler_source` | **`2cb13735a80bdacaafec96daece928e2bc38e4881c73c9984b32b16042bbc235`** |

C2b is at `scratch/w8-W8.4/c2b/c2-arm64-emitting-x86_64-linux`. It is an ELF 64-bit LSB static-pie
for x86-64, 24 MB.

### 2. C2 on x86-64 Linux (Modal: `ddc_modal.py`, `run-modal.sh`)

**What goes up:** C2, `tree-upload.tar.gz`, `selfbuild.py` and the crate list.
- The tarball holds the W8.4 tree's `rattle/{compiler,library,third_party,build}`; see `TREE.md`.
- The tree unpacks at the Mac's own path, so every path the compiler sees is the same.
- What comes back is the selfbuild store.

**The container:** Debian slim, 8 cores and 8 GiB. `uname -m` gives `x86_64`, kernel
`4.19.0-gvisor`. gVisor is a sandboxed kernel; the CPU is real x86-64, not emulated.

```sh
cd tools/arm64-port/W8.4
ENTRY=main ./run-modal.sh run4 --c2 $W/c2b/c2-arm64-emitting-x86_64-linux --tree $W/tree-upload.tar.gz \
  --crates $PWD/tree.crates --out $W/modal/run4-store.tar.gz --jobs 8
ENTRY=link ./run-modal.sh TAG --c2 C2 --store STORE --out OBJ    # C2's link step alone, on a local store
```

| run | what | result |
|---|---|---|
| run1 | first C2, tree with 47 `targets` | 50 crates ok; `table_listings` fails (`this crate doesn't support aarch64-macos`: its `line.rt` says x86 only) |
| run2 | the same, `line.rt` fixed too | 58/58 ok, 289 s; link fails: `adapters::Error::impl-Drop::drop is malformed in its object` |
| neg1 | negative control (below) | ok |
| run3 | C2 with W6.1's fix, fixed tree | 58/58 ok, 163 s; the same link error |
| dbglink1/2 | a debug C2 whose link names the case | `WordLow/WordHigh from a Recipe to a Descriptors in section Data`: W6.1's fix takes only text-to-text |
| **run4** | **C2b** | **58/58 ok, 165 s; link exit 0, 6.1 s** |
| app1 | C2b on core plus `tools/arm64-ladder/ci/base-core/main.rt` | ok, link exit 0 |

W6.1's stage 1, run natively on the Mac, gives the same link error on C2's run2 objects
(`link-store.sh`). So the malformed object did not come from C2.

**`relocations-subtractor.diff`** is in `link/src/macho/{format,relocations}.rt`. When a recipe's
`WordLow`/`WordHigh` (one 64-bit distance from the `WordLow`'s start) points outside `__text`, the
`WordLow` now gets two relocations, `ARM64_RELOC_SUBTRACTOR` (the recipe's own symbol) and
`ARM64_RELOC_UNSIGNED` (the target), over the 8 bytes. Those bytes hold `-offset` as the inline
addend. I checked the pattern first with clang and ld (`.quad _d - Lrec - 8` in `__text`, `_d` in
`__data`: exit 42), and `ld` takes the objects with it (run4).

**Cost:** the ledger (`ledger.tsv`) estimates $0.157 in all against the $3 budget. No app is left
running (`modal app list`). `~/.modal.toml` was never read and the profile was never switched.

### 3. Link on the Mac (`link-mac.sh`, the reusable step)

```sh
source rattle/bootstrap/mac-env.sh          # MACOSX_DEPLOYMENT_TARGET=13.0
tools/arm64-port/W8.4/link-mac.sh $W/modal/run4-store.tar.gz $W/native
```

It unpacks the store and takes `store/link/*/bootstrap`, a Mach-O MH_OBJECT for arm64. Then it runs
the tree's `P3.9/link.sh`, which does `cc -arch arm64 OBJ shim.o threads.o -o OUT` (ld signs ad hoc)
and checks `codesign -v`. `shim.c` and `threads.c` come from the tree.

| file | sha256 |
|---|---|
| bootstrap.o (from run4) | `dd238d1f4190206f683b3515e8fafa88081897bbe515034330d730a24aab1971` |
| bootstrap (signed executable, 28 MB) | `f7d9d44f930a652e10ead23aea9482e237305e7eee8a496560e7888363b9dd0b` |
| shim.o | `e89ec25293af747b8b3b921f006e30c8eaa9f6bb1792f8e0d6157acd67e54125` |
| threads.o | `630fcabd83b42dc69386f8c7260c2a94191e87590d348242116fa845c616d937` |

**Runs:**
- `bootstrap --help` exits 139 (see **Blocker**).
- The cross-compiled core plus app (app1's `store/link/*/app`, linked the same way) runs natively:
  `./app42; echo $?` gives `42`.
- `run-app.sh COMPILER OUTDIR` (the native compiler on core plus an app, then link and run) is
  written, but was **not run**, since the native compiler crashes.

### 4. Comparisons

- **W6.1 against C2, before the fixes** (`ddc-w61-vs-c2-pre-fix.txt`): 174 same, 0 different.
  - The two sides: W6.1's stage 1 (sha256 `77fe12b3...b82f`, stage0-built), run natively with
    `selfbuild.py --compile-target aarch64-macos --jobs 4` on the run2 tree; and C2 (first) on Modal,
    run2.
  - All 58 crates' interface, codegen-interface and object are byte for byte the same.
  - **It shows** that two compilers from the same source, built by different compilers (stage0 with
    backend-a64, and the native stage 1) and run on different machines (arm64 macOS, x86-64 Linux),
    give the same bytes.
  - **It does not show** anything about the link (failed then) or about the later fixes.
- **Paths:** the outputs do not depend on the source path. `global`'s three steps from a copy at
  another path came out byte-identical.
- **Modal run to run:** run1 and run2 were separate containers. The 49 crates with equal keys gave
  147 of 147 identical files.
- **Negative control** (`negative-control.txt`): one string in `limits/src/effort.rt` was changed
  (`"...added to it"` to `"...added to it!"`), built with `--target limits` (neg1).
  - Against run2: 29 files the same, among them `limits.interface` and `limits.codegen-interface`.
  - `limits.object` differs at byte 121372: `a60480d2` against `c60480d2`, which is `movz x6, #37`
    against `#38`, the string's length.
- **W8.1's stage1b** was not compared: it does not exist (no `W8.1` folder, no `scratch/w8-W8.1`).
  The coordinator now plans the fixpoint (stage2 = stage3) instead, which needs the blocker fixed
  first.

## The tree (`TREE.md`, `patch.diff`)

`patch.diff` applies with `patch -p1` at the repository root, on top of `scratch/w8-src/tree`
(HEAD + W6.1's patch + relocations-fix). I checked that it reproduces the W8.4 tree exactly
(`diff -rq` on `compiler`, `library`, `third_party`). It contains:
- `#![targets("x86_64-linux", "aarch64-macos")]` in the 47 crate roots that said x86 only:
  - `sparse_file`'s root is a link into `third_party/rust/...`, so the change is in that file;
  - the other 11 of the 58 crates name no targets, and so take the default (both);
- the same in `compiler/backend/abi/tables/listings/line.rt`, the head of the generated
  `table_listings`;
- `relocations-subtractor.diff`;
- `.github/workflows/w8-ddc.yml`.

All these crates are compiler crates with no inline assembly or target `cfg`. They build for
`aarch64-macos`, and the objects link.

`TREE.md` lists the changed files (sha256 before and after), the generated files, selfbuild.py's
folder hash per crate, and the sha256 of every file in the 58 crates' source folders. The tree's own
`compiler_source` is `b927bf2d69cfeda9`. The tarball's sha256 is `a406880d...15f4`.

## GitHub Actions (not run)

`w8-ddc.yml` (in `patch.diff`) runs on ubuntu-latest:
- downloads C2 and the tree tarball from a release;
- checks both against `SHA256SUMS` and against pinned sha256 inputs;
- unpacks the tree at the Mac's path;
- runs `selfbuild.py --compile-target aarch64-macos --link` with C2;
- uploads the store as the artifact `w8-ddc-store`.

`make-release.sh` makes the assets and refuses a wrong C2 or tree. I ran it locally; it refused W6.3's
stage 1 given in place of C2. It needs this folder committed, because the workflow reads `tree.crates`
and `selfbuild.py` from the checkout.

## Files

| file | what |
|---|---|
| `build-c2.sh` | step 1 (slot, nice, pinned stage 1) |
| `generate.sh` | W6.3's, plus `assembler()` |
| `selfbuild.py` | snapshot of W6.3's working copy at 16:30 (sha256 `c113b68b...2d7d`), the one used everywhere here |
| `c2.crates`, `tree.crates` | crate lists for C2's sources and the W8.4 tree (absolute paths under `scratch/w8-W8.4`) |
| `ddc_modal.py`, `run-modal.sh`, `ledger.tsv` | Modal: the full build (`ENTRY=main`), the link alone (`ENTRY=link`); $3 stop |
| `link-mac.sh` | step 3, the reusable Mac link |
| `link-store.sh` | any compiler's link step over a store's objects (native) |
| `run-app.sh` | core plus exit-42 app with a native compiler, link, run |
| `compare.py` | byte comparison of two stores or folders, first difference |
| `tree-manifest.py` | writes `TREE.md` |
| `make-release.sh`, `w8-ddc.yml` | release assets and the GitHub workflow |
| `relocations-subtractor.diff` | the Mach-O link fix |
| `patch.diff` | the tree changes and the workflow |
| `ddc-w61-vs-c2-pre-fix.txt`, `negative-control.txt` | comparison outputs |

## For the integrator (not run by W8.4)

```sh
cd /Volumes/StorSSD/rattle/rattle/tools/arm64-port/W8.4
./make-release.sh /Volumes/StorSSD/rattle/scratch/w8-W8.4/c2b/c2-arm64-emitting-x86_64-linux \
  /Volumes/StorSSD/rattle/scratch/w8-W8.4/tree-upload.tar.gz /tmp/w8.4-release --create
# after committing tools/arm64-port/W8.4 and applying patch.diff's workflow, on branch arm64-macos:
gh workflow run w8-ddc.yml --repo punnerud/rattle-mpe --ref arm64-macos
```
