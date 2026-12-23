# W6.3: selfbuild.py, a DAG-parallel self-build driver on the native stage 1

`selfbuild.py` builds Rattle's crates with a native stage-1 compiler, two processes per crate, the way
`bootstrap/steps.sh`'s `compile` calls the steps for stage 2:

    STAGE1 STEP --library-crates core,os,access,heap,global,alloc,std --crate-name NAME --output NAME.STEP \
      [--codegen-output NAME.rtc] (--interface DEP.interface --codegen-interface DEP.codegen-interface)... [--baseline] ROOT

with STEP `interface` (with `--codegen-output`: one run writes the interface and the codegen interface,
as Bazel's `rules.bzl` runs it) and `object` (with `--baseline`), and at the end `link --crate-name TOP
--unproved *.object`. The store keeps the three outputs as `NAME.interface`, `NAME.codegen-interface` and
`NAME.object`. Before SPEED1 each output was its own process; the bytes are the same
(`../SPEED1/README.md`), so the keys and the stores did not change. It uses only the Python 3 standard library (3.9 or later).

- **Target.** `--compile-target NAME` gives stage 1 `--target NAME` for every step and the link. Without
  it stage 1 takes its host, and a native arm64 binary's host is `aarch64-macos`; stage 1's own crates
  are `#![targets("x86_64-linux")]`, so self-building them needs `--compile-target x86_64-linux` (as
  `steps.sh` gets for free on an x86-64 Linux host).
- **Graph.** It reads `BUILD.bazel` as `steps.sh`'s `dependencies`, `root` and `crates` do (default top:
  `compiler/cli/bootstrap`, 76 crates), or a `.crates` file (`--crates`). `--override NAME=ROOT` builds a
  crate from another root (a touched copy, or later the A64 assembler crate).
- **Scheduling.** A crate's steps start as soon as the interface and codegen-interface of each of its
  dependencies exist; at most `--jobs` (default 2) processes run. Among ready steps the one with the
  longest remaining chain goes first (bottom level, from the store's measured times when it has them);
  objects are sinks, so they fill the gaps.
- **Keys, with early cutoff.** A crate's outputs live in `STORE/crates/NAME/KEY/`. KEY (`selfbuild-3`)
  hashes the stage-1 binary (sha256), the crate's name and root file name, every file of its source
  folder (path and contents; a symbolic link as the file it points to plus its target path, since
  hundreds of the sources are links into `third_party/`), the step options (`--compile-target` among
  them), and the sha256 of each dependency's `interface` and `codegen-interface` outputs. Those two are
  what the steps read of a dependency: `source_step` gives every step (interface, codegen-interface and
  object) both files of each direct dependency, and `compiler/cli/src/steps.rt`'s `load` reads both for
  every step, so one key covers the three steps. The compiler's own output decides: a dependency that
  is rebuilt but whose interfaces come out byte-identical leaves the keys above it as they were, and
  those crates stay cached (a body-only edit of heap rebuilds heap, not std). A key is therefore known
  only when the crate's gate opens, after its dependencies' interface steps have run or been found in
  the store. A crate whose key is in the store, with outputs whose sha256 matches their record, is not
  run again. `selfbuild-2`'s keys hashed the dependencies' keys instead, so any change below rebuilt
  everything above it.
- **Old stores.** The version is in the key, so a `selfbuild-2` store is never read under the new keys
  as it is. It is taken over entry by entry (`--no-adopt` turns this off): when a crate's new key is not
  in the store, the driver computes its `selfbuild-2` key (the same sources, binary and options), and
  links that entry's outputs under the new key for the steps whose recorded dependency files are this
  build's (the built-against check below). `last-build.json` lists them under `adopted`.
- **The built-against check.** `meta.json` records, for every step, the sha256 of each dependency file
  it was given, and (`own`, `key_inputs`) what the key hashed. A crate is taken from the store only if
  the recorded files are the dependency files of this build; otherwise it is reported as `STALE` and
  fails (or is rebuilt with `--rebuild-stale`). With the new keys this holds by construction, so the
  check guards the key itself: a cutoff that ignores a change a step reads (`--ignore-dep CRATE:DEP`, or
  `CRATE:DEP:codegen-interface` for one file, makes one on purpose) and a store whose files were changed.
  `selfbuild.py verify` runs the same check over a whole store, and also reports a key that is not the
  hash of its recorded inputs or that leaves out a file its steps read.
- **Slot.** `--slot DIR` is taken with `mkdir` before the first process starts and removed as soon as none
  runs, and on every exit path (normal end, failure, SIGTERM, SIGINT). `--yield-every S` drains and gives
  the slot up for `--yield-pause` seconds after holding it S seconds, so a peer that waits gets a turn.
  The slot of a run that was killed is taken over once its compilers have ended (`tools/prove/lock.sh`).
- **Logs.** `STORE/log.jsonl` has a start and an end event per step: wall, user and system time, max RSS
  (from `wait4`), output size, exit status. A failed step's command, stdout and stderr are kept in
  `STORE/failed/`. `last-build.json` has the verdict per crate.
- **Plan.** `selfbuild.py plan --store S [--metric wall|cpu] [--procs 1 2 4] [--table]` gives the work, the
  critical path (unlimited processes), the chain on it, and the makespan of list scheduling with N
  processes, from the measured times.

The stage-1 binary is a parameter (`--stage1`), so the same driver runs W6.1's arm64-emitting stage 1.

## Files

| File | What |
|---|---|
| `selfbuild.py` | the driver: `build`, `graph`, `plan`, `verify`, `predict` |
| `generate.sh` | writes the two generated crates (table_listings, compiler_source) under `build/`, as `generate_sources` does |
| `touch-test.sh` | with a real stage 1: no-change rerun, one touched crate, and the wrong-key negative control |
| `predict-test.sh` | with a real stage 1: `predict` (the region model) against the key-based skip and the outputs, on two touches |
| `test/driver_test.py`, `test/fake-stage1.py` | the driver's own test on the real 76-crate graph with a stand-in compiler (seconds, no slot) |
| `gen-workflow.py` | writes `.github/workflows/arm64-selfbuild.yml` |
| `patch.diff` | the workflow file, for `git apply` at the repository root (this folder's files are copies beside it, so the patch leaves them out) |
| `source-fixes.diff` | the 11 crates' fixes that let all 76 build with stage 1 (see Results); not applied in the clone |

## Use

```sh
S=/Volumes/StorSSD/rattle/scratch/w6-W6.3
python3 selfbuild.py graph --check $P24/stage1.crates          # the graph against P2.4's list
nice -n 10 python3 selfbuild.py build --stage1 $S/stage1/bootstrap --store $S/store \
    --jobs 2 --slot /Volumes/StorSSD/rattle/.buildlock-i --target std     # the library crates
nice -n 10 python3 selfbuild.py build ... --compile-target x86_64-linux --jobs 4 --link   # all 76, link
python3 selfbuild.py plan --store $S/store --metric cpu --procs 1 2 4 --table
python3 selfbuild.py verify --store $S/store
python3 selfbuild.py predict --target std --override global=$TOUCHED/lib.rt \
    --stage1 $S/stage1/bootstrap --store $S/store --graph-dir /Volumes/StorSSD/rattle/rattle/tools/arm64-port/graph
```

`predict` plans a rebuild before hashing anything: it diffs each `--override` folder against the tree's,
turns the diff into claims with `graph/regions.py`'s `derive_file`, and asks `regions.invalidated` (crate
level, with early cutoff where a crate's interfaces stay the same) which crates rerun. It prints that next
to what the keys rebuild and, with `--store` and `--stage1`, what the outputs show: a crate is *needed*
if its own source changed or a dependency that reran got an interface or codegen-interface with other
bytes (exact early cutoff; it needs both keys' outputs in the store, so build the touch first). With a
store, "the keys rebuild" is computed as the build does, from the outputs there, so it equals *needed*;
without one it assumes that every change reaches everything above it. It exits 1 when a needed crate
was not predicted. `graph.json` is not in git; `--graph-dir` names a folder that has
it. The region model reads the files a change does not touch from its own work tree, and `predict` lists
the built crates whose source differs there.

Name the binary's copy `.../stage1/bootstrap`: `tools/arm64-port/quiet.sh` lets only commands ending in
`stage1/bootstrap` (or antt) onto a performance core, and a copy named otherwise stays on the efficiency
cores (in this run: 4% CPU under load, against 100% once renamed).

## CI

`.github/workflows/arm64-selfbuild.yml` (from `gen-workflow.py`) runs the driver on GitHub's arm64 macOS
runners. A `plan` job lists the crates by DAG level; jobs `L00`..`L25` each take one level, with one matrix
entry per crate, `--target CRATE --objects-only-for-targets --deps-cached-only`. Each entry uploads its
interfaces (`iface-NAME`, with `meta.json` and its log) and its object (`object-NAME`); the next levels
download every `iface-*` into the store, so the keys and the built-against check work across jobs. A
`link` job puts the objects back, takes every crate from the store and links the top crate. `sources`
generates the two generated crates with antt.

The stage-1 binary is a release asset: by default `stage1-bootstrap-arm64-macos` of release
`stage1-arm64-macos-2026-12-19` on `punnerud/rattle-mpe`, fetched with `gh release download` together with the
release's `SHA256SUMS`. The `stage1` job checks it against the `SHA256SUMS` line for the asset and against
the pinned sha256 input (default `6678f0ef...3829`), so a swapped asset with a rewritten `SHA256SUMS` is
still refused, then checks that it is an arm64 Mach-O. Another stage 1 (W6.1's) is the same workflow with
`-f stage1_tag=... -f stage1_asset=... -f stage1_sha256=...`. Not run on GitHub: nothing was pushed. The
download-and-check commands were run locally against the real release (and refused a wrong pin and a
changed byte).

## Results on the M3 Pro (2026-12-19)

Stage 1: release `stage1-arm64-macos-2026-12-19` (sha256 `6678f0ef...3829`), an arm64 Mach-O that
emits x86-64 ELF. All runs: `nice -n 10`, slot `.buildlock-i`, while other agents' builds and Spotlight
(`mds`/`mdworker`, up to ~460% CPU) loaded the machine (load average 20-47), and with `quiet.sh` keeping
all but one process on the efficiency cores. Wall times are therefore upper bounds; CPU times (user+sys)
are the steadier measure.

**Generated sources.** `generate.sh` (26 s): `table_listings` and `logic_hashes` are byte for byte
P2.4's; `compiler_source`'s hash differs (`c590dcd925332d4f` here, `56520ac8a547e7a3` in P2.4), as it
must: it hashes the compiler's sources, and P2.4's tree was another commit.

**Per crate, HEAD's sources** (`--compile-target x86_64-linux --jobs 4`): 55 of 76 ok, 4 fail, 17 blocked.
- `x64_theory`, `x64_refinement`, `table_linking` fail all three steps with `this crate supports
  aarch64-macos, but one of its dependencies doesn't`. They are proof-only crates with no `#![targets]`,
  so they take the edition's default targets, which commit b21e9598d (wave 1) widened from
  `[x86_64-linux]` to `[x86_64-linux, aarch64-macos]`; their dependencies (`x64`, `machine`, `object`,
  ...) say `#![targets("x86_64-linux")]`. Stage 0 does not make this check, so P2.4 built them. Seven
  more crates of the same kind (`x64_performs`, `x86_processor`, `assembler_theory`, `o3_interface`,
  `linux`, `runtime_theory`, `x64_linking`) are blocked behind them and fail the same way once those
  are fixed (seen for `x64_performs`; the others found by checking `#![targets]` over the graph).
- `link` (the Mach-O object writer from wave 1) passes its interfaces but fails `object` with 5
  borrow-check errors in `macho/object.rt`: a `Resolver` (no `Drop`) is lost at line 84 and at the end
  of the function, and `push_zeros(&mut file, (X - file.len() as u64) as usize)` reads `file` while
  `&mut file` is taken (lines 260, 262, 265; Rust's two-phase borrows accept this, stage 1 does not).
- the 17 blocked crates are the dependents of those, up to `bootstrap`.

**With `source-fixes.diff`** (10 lines `#![targets("x86_64-linux")]`, `#[derive(Drop)]` on `Resolver`, and
the three paddings bound by `let` first; given to the driver as `--override` copies, not committed):
76 of 76 ok, and `link --unproved` gives `bootstrap`, an x86-64 ELF static-pie of 24 MB (sha256
`5e997332813d9b74...`). An incremental build (HEAD's 55, then the rest) and a clean one gave the same
bytes, and so did the clean 2-process run. It was not run: this Mac runs no x86-64 Linux.

**Times** (76 crates, 228 steps, then the link):

| | wall | against stage 0 (P2.4, 14254 s) |
|---|---|---|
| measured, 4 processes, clean store | 631 s (link 15.6 s) | 22.6x |
| measured, 2 processes, clean store | 933 s | 15.3x |
| simulated from the 4-process run's wall times, 2 / 4 processes | 1074 s / 613 s | |
| simulated from its CPU times, 1 / 2 / 4 processes | 1604 s / 802 s / 476 s | |
| simulated from the 2-process run's wall times, 2 / 4 processes | 914 s / 531 s | |

Critical path (unlimited processes): 341 s of CPU, 389 s of wall: `core.codegen-interface` (108 s) >
`os` > `access` > `heap` > `std.codegen-interface` (91 s) > `std_lemmas` > `goal_lemmas` > `limits` >
`base` > `encoding` > `object` > `assembler` > `table_linking` > `recipes` > `x64_backend` >
`o3_interface` > `x64_linking` (or `o3_graph`) > `codegen` > `mir_library` > `driver` > `cli` >
`bootstrap`, all interface steps after `std`. With 2 processes the build is bound by work (1604 s / 2),
not by the path; with 4 it is still bound by work (476 s against 341 s). The library is 6 of the 10
heaviest steps: `core` and `std`'s three steps take 70-109 s each, the largest other step is
`resolve.object` (47 s); the peak RSS of any step is 281 MB.

## Driving W6.1's arm64-emitting stage 1

- Locally: `--stage1 PATH` (name the copy `.../stage1/bootstrap` for `quiet.sh`). In CI:
  `-f stage1_tag=... -f stage1_asset=... -f stage1_sha256=...` once it is a release asset with a
  `SHA256SUMS` line. The keys hash the binary, so its outputs never mix with this one's in a store.
- `--compile-target x86_64-linux` works with it as with this one (same graph, same fixes).
- For arm64 output, `--compile-target aarch64-macos` (or none: it is the host). Then 55 of the 76
  crates refuse it, since they say `#![targets("x86_64-linux")]`: they have to list `aarch64-macos`
  too, or the graph has to be the arm64 one (`--top`, or `--crates` with W6.1's list, with the A64
  backend crates in place of the x86 ones). An `object` step also needs that binary's assembler to
  encode A64 (`check_target`).
- For `aarch64-macos`, `stage1 link` writes a Mach-O object, not a program: the driver's link step then
  needs `cc prog.o shim.o -o prog` and an ad hoc `codesign` (see `link_inputs` in
  `compiler/cli/src/steps.rt`). Not written yet; `--link` stops at the object.
- The CI's last check (`file`) prints whatever comes out; nothing in it assumes ELF.

## Which additions change an interface

Measured for `graph/regions.py`'s rule on added items (2026-12-19, native stage 1, `--target
x86_64-linux`): each edit is a copy of the crate's sources with one change, its `interface` and
`codegen-interface` steps run against store4's dependency files, and the bytes compared with store4's
(scratch/cutoff/probe/probe.py; not in the repo). "changed" means both files changed; no edit changed
only one.

| Edit | Bytes | The model |
|---|---|---|
| none; a comment (controls) | same | same |
| `pub const` at heap's root (lib.rt) | changed | changed |
| `impl Heap { fn private_method(&self) .. }` (`Heap` is `pub`) | changed | changed |
| the same with a `pub fn` | changed | changed |
| private `const`, `static`, `struct`, `fn`, `const fn`, generic `fn`, `#[inline] fn`, `macro_rules!` | same | same |
| a private `fn` at the top of a file, before the existing items | same | same |
| `pub(crate) const` | same | same |
| a private method added to private `Heaps`; a private struct with `#[derive(Clone, Copy)]` and an inherent impl | same | same |
| `pub const`, `pub fn` in the private module `hints` | same | changed (whether a `pub use` reaches them is not read) |
| body edits: a trait method of `Heap`, a private method of `Heaps`, a generic `#[inline]` method of alloc's `Vec`, alloc's private generic fn added | same | same |
| a body edit of heap's `#[inline(always)] pub unsafe fn deallocate<level l>` | same | changed (the function parser ends it at `total_if { .. }`, so the line is in a gap) |

So an item reaches the interface when another crate can name it, and a type's inherent impl is part
of the type: even a private method changes it. Generic and `#[inline]` bodies do not reach the stage-1
interfaces. 22 of the 25 verdicts are exact; the other 3 err toward a rebuild.

## Tests that ran

selfbuild-3 (keys over the dependencies' interface outputs) and the region model's rule for additions,
2026-12-19, in a scratch copy of HEAD (`scratch/cutoff`, with `generate.sh`'s sources), native stage 1,
`COMPILE_TARGET=x86_64-linux JOBS=4`, slot `.buildlock-e`, each case on its own `cp -c` copy of the
selfbuild-2 store `w6-W6.3/store4`, which every case first took over (adopted) without running a step:

- `test/driver_test.py WORK` (stand-in compiler, real 76-crate graph): 32 checks, 0 failed. New: 9. a
  body-only edit of global (a leaf) rebuilds global only, its interface the same bytes, the 70 crates
  above keep their keys; one of heap rebuilds heap only and std keeps its key; a change of global's
  codegen interface alone rebuilds the 70 above. 10. with interfaces that copy nothing of their
  dependencies, an interface change of global rebuilds global, alloc, std and cli (its direct
  dependents) and not the 67 above them. 11. a wrong cutoff (alloc's key without global's codegen
  interface) is reported by `verify` and, once that file changes, stopped as `STALE`. 12. a selfbuild-2
  store: all 76 adopted; an entry whose recorded object input is not today's has only its interfaces
  adopted, and its object is built.
- `predict-test.sh`: PASS.

| touch | `regions.invalidated` predicts | the keys rebuild | outputs with other bytes | needed (exact cutoff) | CPU |
|---|---|---|---|---|---|
| b. `pub const` added to global | global (interfaces yes), alloc, std (codegen interface yes) | global, alloc, std | global's interface and codegen-interface; std's codegen-interface | global, alloc, std | 348 s |
| d. a `let` in heap's `count_filled` | heap | heap | none | heap | 8.7 s |

  With selfbuild-2 and the old model, on the same store (HEAD's tools): b predicted only global (it
  missed alloc and std: an added item never counted), and the keys rebuilt the same three (311 s of
  CPU); d rebuilt heap and std, 270 s of CPU, std's 259 s for nothing.
- `touch-test.sh`: PASS. a. a rerun runs nothing; b. global touched rebuilds global, alloc and std;
  c1/c2. alloc keyed without global (its key's entry adopted from store4), then global touched: alloc
  keeps its key, and the built-against check stops it (`STALE alloc ... global.interface was
  b3850bcc3fd4, is 1d0b7e76edd2`), exit 1. `verify` on that store reports `alloc: its key leaves out
  global.interface, which alloc.interface read` and the built-against mismatches.
- All 76 crates (with `source-fixes.diff`'s 11 crates as overrides, as store4 was built): the base build
  adopted 73 crates and ran compiler_source (its hash of the compiler's sources differs at this commit),
  cli and bootstrap, 47 s of CPU. Then heap's `count_filled` touched: only heap ran, 8.3 s of CPU; the
  69 crates above it stayed cached. selfbuild-2 would have rebuilt all 69, 1269 s of CPU by store4's
  measured times (computed, not run). `verify` on the store: 3588 inputs, 0 bad.
- `graph/claims.py selftest`: 0 failed, with the new `invalidated` cases (the `pub const` in global
  reruns global, alloc and std; private and `pub(crate)` additions rerun their crate only; a private
  method of `pub` `Heap` changes heap's interface, one of private `Heaps` does not; a field inserted
  into an existing struct is a signature change). With HEAD's regions.py the first case gives global
  only.

Before (selfbuild-2, store4's clean 2-process copy): `touch-test.sh` PASS, and `predict-test.sh` showed
the two findings above (b: alloc and std not predicted; d: std rebuilt for nothing, 240 s of CPU then).
