# M4.1: stage 2's full `rattle` runs on x86-64 Linux, prover included

Goal (M4 step 1, W9.1 section 4 step 2): run W9.1's stage-2 `rattle` on real x86-64 Linux and get
reference outputs. That binary is the whole CLI (209 crates: prover, O3 and quick generators), compiled on
the Mac by the native x86-emitting stage 1 and linked with `link --unproved --image`. Until now it had
never run.

The binary is `scratch/w9-W9.1/stage2/rattle`: ELF 64-bit LSB pie, x86-64, static-pie, 134,031,120 bytes,
sha256 `94eab04dea98b954ae70ff6ef045d3c500146c768eff7264323b5bdd5325187b`. Its sources are HEAD's
(`9b80a34b6`, which is `cfb560c11` plus W9.1's `patch.diff`): `diff -rq` of W9.1's `tree-fix` against
`git archive HEAD` finds no difference in `compiler/`, `library/` or `logic/`. Its `compiler_source`
hash is `21184f3b0d99dd6d`.

Everything ran on Modal (profile `rattle`, gVisor `4.19.0-gvisor`, x86_64, plain `debian_slim`) on
2026-12-19. Spend: **$1.01 of the $2 budget**, over 12 runs plus the image build (`ledger.tsv`). No app is
left running (`modal app list`: every `rattle-m41-*` app is stopped).

## Answer in short

- **(a) It runs.** `rattle --help` exits 0 and prints the full CLI's usage, 10,826 bytes, byte for byte
  `USAGE` of `compiler/cli/src/arguments.rt:11` plus a newline. There is no `--version`: `rattle --version`
  exits 1 with the usage on stderr, as any unknown first word does. The binary's identity is its sha256
  and its `compiler_source` hash.
- **(b) `rattle build --unproved`** of core plus `fn main() -> u8 { 42 }` works at both levels: `--baseline`
  in 9.6 s and the default dev build in 9.2 s, on 8 threads with a peak RSS of 441 and 412 MiB. Both
  programs are static-pie x86-64 ELFs, and both exit with **42**.
- **(c) The prover runs, and it is right on every case tried.** `logic` checks the 42 libraries of
  `//bazel:linux_logic` in 14 s (1.4 GB). A library crate with a contract goes through `contracts`, then
  `theorem`, then `typing`, and a program that calls it through `contracts`, `theorem`, `typing` and
  `verdict`. The verdict's program exits **42**. Each step takes 1 to 2 s. The three wrong cases are
  refused as they should be: no proofs, a call that breaks `requires`, and an `ensures` that the body
  breaks. In the last two, `grind_qf` names the counterexample. Upstream's own tests of these steps,
  `tests/prover/recorded.sh` and `tests/prover/linking.sh`, pass unchanged; they check the verdicts and
  the exact refusal texts that their authors recorded. Two runs (c3 and c4) wrote byte-identical
  contracts, theorems, typings and program.
- **(d) library/core is proved in full**, as `bazel/proofs.bzl` proves a shared, sliced, large library
  crate, on 16 cores: `contracts` in 136 s (peak 4.6 GiB), `theorem` in 383 s (CPU 2,344 s, peak
  **10.3 GiB**), and `typing` in 19 s (3.9 GiB). All three exit 0 with no output. That is the reference for
  the native prover on the Mac.
- **No bug in what stage 1 compiled showed up.** Every failure on the way was a gap in my image or
  driver, and each is fixed in the scripts here (section 5). No tracked file needed a change, so there is
  no `patch.diff` and no claim was taken.
- **All 22 of upstream's prover tests pass**: every `logic_test` of `tests/prover/BUILD.bazel`, run
  unchanged by the stage-2 binary (section 4). Together they run for 70 minutes on 8 cores and peak at
  3.9 GiB.

## 1. Commands

All of it is in this folder. `W=/Volumes/StorSSD/rattle/scratch/m4-M4.1`.

```sh
# what goes up: the ELF and a git archive of HEAD (antt/third_party too: antt/lib's files link into it)
mkdir -p $W/up
cp /Volumes/StorSSD/rattle/scratch/w9-W9.1/stage2/rattle $W/up/rattle
git -C /Volumes/StorSSD/rattle archive --format=tar.gz HEAD rattle antt/lib antt/port antt/third_party x86-model > $W/up/src.tar.gz
# one run each (run.sh: MODAL_PROFILE=rattle, ledger budget guard, stops its app afterwards)
./run.sh --test a --tag a2 --size s --timeout-s 300
./run.sh --test b --tag b1 --size m --timeout-s 3000
./run.sh --test c --tag c4 --size m --timeout-s 2400                 # own crates + recorded.sh, linking.sh
./run.sh --test d --tag d1 --size l --timeout-s 2700                 # library/core
# upstream's other 20 prover tests (c5 hit its 2700 s limit inside paths.sh, so c6 and c7 ran the rest)
./run.sh --test c --tag c5-all --size m --timeout-s 2700 --upstream "advice assembly claims collisions cutoff doubled facts futures hidden hypotheses imports inherited large owed paths printing refusals slices swapped unstated"
./run.sh --test c --tag c6-refusals --size m --timeout-s 2400 --upstream refusals
./run.sh --test c --tag c7-rest --size m --timeout-s 2400 --upstream "paths printing slices swapped unstated"
```

Sizes (`m41_modal.py`): s = 2 cores and 4 GiB, m = 8 cores and 16 GiB, l = 16 cores and 48 GiB. Results come
back to `$W/results/TAG/`: `out.txt`, `steps.tsv` (status, wall, user, sys and max RSS of each command,
from GNU time), `TAG.out` and `TAG.err` per command, `work.sha256`, and the small outputs. A copy of a2, b1,
c4 and d1 (without the large files) is in `results/`, and so are the summaries of c5, c6 and c7.

Files:

| File | What |
|---|---|
| `tests.sh TEST OUT` | the tests, a to d, as bash on any x86-64 Linux; `RATTLE`, `SRC` (the rattle/ folder), `THREADS`, `UPSTREAM` |
| `logic-env.sh RATTLE_DIR OUT` | what Bazel's `//bazel:linux_logic` hands a proof step, without Bazel: the call table (upstream's `write_call_table`, taken from `bootstrap/steps.sh`), `logic.hashes` (`bazel/hash_library.sh` per library) and the `--logic NAME=FOLDER` words, from the four `logic()` blocks of `bazel/BUILD.bazel` |
| `m41_modal.py` | the Modal app: debian_slim + GNU time, file, binutils; the ELF and the archive in the image; this folder mounted at run time |
| `run.sh` | one run; refuses to start once `ledger.tsv` reaches `STOP_AT` (1.80); stops its app |
| `stage2-x86.yml` | the GitHub workflow (copy to `.github/workflows/`; not pushed) |
| `make-release.sh` | the `gh release create` that the workflow's asset needs (not run) |
| `ledger.tsv` | cost of each run, as cores x s x $0.0473/h + GiB x s x $0.008/h, with 60 s of start-up added |

`logic-env.sh` was checked against what is compiled into the binary. Its first 37 lines (compiler_logic and
stated_logic) are byte for byte the `HASHES` of W9.1's generated `compiler/proving/logic-hashes` crate.
The other 5 libraries (`text`, `RattleChecker`, `RattleLinuxDescriptors`, `RattleReordering` and
`RattleLinuxHost`) aren't compiled in; `logic` accepted them.

## 2. Outputs

### (a) usage, runs a1 and a2 (2 cores; a2 adds the exit-1 check)

```
$ file rattle
rattle: ELF 64-bit LSB pie executable, x86-64, version 1 (SYSV), static-pie linked, BuildID[sha1]=4d0df10fee00fb1ca57ccf9d9fe1457d5841f9c9, not stripped
$ rattle --help          # exit 0, 0.00 s, max RSS 108 MiB; stdout 143 lines, sha256 5b9d1b04...e6fb
usage: rattle STEP --crate-name NAME --output FILE [OPTION]... INPUT...

steps:
  build NAME=ROOT[,DEPENDENCY]...
  ...
  logic                   check the logic into a folder, for the steps below
  contracts ROOT          check the crate's specs/, and write what other crates' proofs rely on
  theorem ROOT            check the crate's proofs/ and any --spec, and write its theorem
  typing THEOREM          type check a theorem's MIR and check how its statics start; ...
  verdict THEOREM...      link the theorems, with dependencies first, and compile their MIR
  test-list ROOT          write each test's id and name, and how it has to end
$ rattle                 # exit 1, the usage on stderr
$ rattle --version       # exit 1, the usage on stderr (there is no such option)
$ rattle frobnicate --crate-name x --output x   # exit 1, the usage on stderr
```

### (b) build --unproved, run b1 (8 cores)

```
$ echo 'fn main() -> u8 { 42 }' > main.rt
$ rattle build --unproved --baseline --threads 8 --crate-name app --output app-baseline \
    --library-crates core core=$SRC/library/core/src/lib.rt app=main.rt,core
note: this build checks no proof, so no theorem covers it          # exit 0, 9.56 s, user 35.3 s, 441 MiB
app-baseline: ELF 64-bit LSB pie executable, x86-64, version 1 (SYSV), static-pie linked, BuildID[xxHash]=9f451ad89d3ca8f9
$ ./app-baseline; echo $?
42
$ rattle build --unproved --threads 8 ...same... --output app-dev   # exit 0, 9.18 s, user 33.2 s, 412 MiB
$ ./app-dev; echo $?
42
```

### (c) the proof steps, run c4 (8 cores, `--threads 8`)

Common words: `P=(--library-crates core,global --threads 8 --logic-hashes logic.hashes --logic std=... (42 of them) --checked-logic logic)`,
as `tests/prover/linking.sh` gives them.

```
low.rt:  #![total] pub fn next(n: u8) -> u8 requires { n < 42 } ensures { result ≤ 42 } { n + 1 }
app.rt:  #![total] fn main() -> u8 { low::next(41) }
low's proofs/Lib.antt (what the compiler's own error suggests, for both goals):
  from RattleGenerated.Prelude use ThisTarget
  mod proofs ⦃this_target : ThisTarget⦄ where
  from Rattle.low.crate.needs use next-overflow_add-result-goal
  from Rattle.low.crate.needs use next-returns-goal
  pub next-overflow_add-result {𝓁} : next-overflow_add-result-goal {𝓁}
  next-overflow_add-result known = grind_qf
  pub next-returns {𝓁} : next-returns-goal {𝓁}
  next-returns known = grind_qf
app's: the same for main-next-requires.
```

| step | command (after `rattle`) | exit | wall | user+sys | max RSS |
|---|---|---|---|---|---|
| logic | `logic --crate-name core --library-crates core --threads 8 --output logic` + the 42 `--logic` | 0 | 14.3 s | 100 s | 1,413 MiB |
| low interface | `interface --crate-name low low.rt` | 0 | 0.03 s | | 110 MiB |
| low contracts | `contracts $P low.rt` | 0 | 1.06 s | 2.6 s | 422 MiB |
| low theorem | `theorem $P low.rt --contracts low.contracts --antt Lib.antt=low.Lib.antt` | 0 | 1.80 s | 5.5 s | 634 MiB |
| low typing | `typing $P low.theorem` | 0 | 1.19 s | 3.3 s | 411 MiB |
| app contracts | `contracts $P --interface low.interface --contracts low.contracts app.rt` | 0 | 1.05 s | 2.4 s | 403 MiB |
| app theorem | `theorem ... --contracts app.contracts --antt Lib.antt=app.Lib.antt app.rt` | 0 | 1.90 s | 5.8 s | 626 MiB |
| app typing | `typing $P --contracts low.contracts app.theorem` | 0 | 1.23 s | 3.3 s | 415 MiB |
| **verdict** | `verdict --crate-name app --output app $P --fuel 0 --no-fallback low.typing app.typing` | **0** | 1.57 s | 4.4 s | 584 MiB |
| run the verdict's program | `./app` (static-pie x86-64 ELF, 79,000 bytes) | **42** | | | |
| bare theorem (low without proofs/) | expected: refused | 1 | 1.80 s | | 646 MiB |
| bad theorem (`low::next(200)`) | expected: refused | 1 | 1.87 s | | 654 MiB |
| wrong theorem (`ensures { result < 5 }`) | expected: refused | 1 | 1.85 s | | 669 MiB |
| `tests/prover/recorded.sh` (upstream, unchanged) | expected: exit 0 | **0** | 35.6 s | 148 s | 1,406 MiB |
| `tests/prover/linking.sh` (upstream, unchanged) | expected: exit 0 | **0** | 268 s | 736 s | 1,398 MiB |

The refusals, verbatim:

```
bare.theorem:  error: `next` has goals that proofs/ doesn't answer
                 goal overflow_add-result, line 1 : (args.n + 1) < (2 ^ 8)
                 goal returns, line 1 : ⟦result ≤ 42⟧ where result = args.n + 1
bad.theorem:   error: change the statement, or bring in a hypothesis that rules out the values shown — `grind_qf`: the goal does not follow.
                --> bad.Lib.antt:5:28   main-next-requires known = grind_qf
                 The hypotheses hold, and the goal fails, where it asks for `next-requires-as-written {𝓁} record {} known.this-call 200`, ...
wrong.theorem: error: ... `grind_qf`: the goal does not follow.
                --> wrong.Lib.antt:8:22   next-returns known = grind_qf
                 ... where it asks for `next-ensures-as-written {𝓁} record {} known.this-call known.args.n (known.args.n + 1)`, at `known.args.n` = `4`
```

`recorded.sh` checks that a verdict sees a spec file, a module file or a contracts side file that changed
after its step, and refuses it with "out of date" or "wasn't made with". `linking.sh` checks verdicts
over crates that define what a crate below them declares (`#[unsafe(defines(...))]`, inherited impls,
machine code, slices, linked types' layouts): 14 verdicts that must hold and 10 that must be refused with
the texts the test records ("no crate defines", "`gives` and `app` both define", "uses `app::step`", ...),
plus `interpret` refusing a body that is defined twice.

Reference outputs (sha256; c3 and c4 are identical, `results/c4/work.sha256`; the files are in
`results/c4/work/`):

```
995f8419d8863b858625691db747e6318df493ba98d1d305aeed52efe8acadc6  low.theorem
408dcfb925a88b3bd02c49b596eb97286ee8d23c2f7c400b673e26212983eb23  low.typing
439e7f6e4ab541307dbbc3df83d6e7b78a860c45bfd98da522a1150e9312bfdd  low.contracts
ad3f629e483742c8002a35c1e079864da628254d8dbd25f0f09300b93be869f4  app.theorem
32889c5b8723485294ecbfb272428682b1e63782054488abf668b7605ef6c464  app.typing
d0f581b4486e6c2ba40aac2ce486af72ba4c6c0a92993a4ff04d8269e2fde0b4  app   (the verdict's program)
```

They hold absolute paths (`/tmp/out/work/...`, `/src/rattle/...`). A Mac run that compares them byte for
byte needs the same paths, or `--untracked` (which `d` uses, as Bazel does).

### (d) library/core, run d1 (16 cores, `--threads 16`)

The words are `bazel/proofs.bzl`'s for `library/core/BUILD.bazel` (`large`, `needs_type_depth = 2`,
`sliced`, four `unproved` modules): `P=(--library-crates core --threads 16 --logic-hashes ... --logic ... --checked-logic logic --untracked)`.

```
contracts --crate-name core --output core.contracts $P --max-type-depth 2 \
  --antt NAME=specs/NAME (328 files) --antt ../proofs/Impls.antt=... --antt ../proofs/Impls/*.antt (7 files) library/core/src/lib.rt
theorem --crate-name core --output core.theorem $P --max-type-depth 2 --contracts core.contracts \
  --unproved-module any-outline-unproved --unproved-module mem-unproved --unproved-module object-unproved \
  --unproved-module slice-disjoint-unproved --antt NAME=proofs/NAME (641 files) --sliced library/core/src/lib.rt
typing --crate-name core --output core.typing $P core.theorem --sliced
```

| step | exit | wall | user | sys | max RSS | output |
|---|---|---|---|---|---|---|
| logic | 0 | 12.3 s | 71.7 s | 67.1 s | 1,998 MiB | |
| core contracts | 0 | 135.6 s | 538.0 s | 20.8 s | 4,717 MiB | `core.contracts` 518,031,892 bytes, sha256 `690fa662...79aa7` |
| core theorem | 0 | 383.2 s | 2,344.1 s | 38.0 s | **10,586 MiB** | `core.theorem` 881,077,007 bytes, sha256 `c0491bf7...26ea9` |
| core typing | 0 | 19.3 s | 33.2 s | 4.1 s | 3,996 MiB | `core.typing` 7 bytes (sliced: only that it passed), sha256 `27001659...ac27` |

All three steps wrote nothing to stdout or stderr. The run cost $0.20 (16 cores and 48 GiB for 563 s).
For comparison, Bazel reserves 3,100, 7,900 and 2,500 MB for a large library crate's contracts, theorem
and typing (`bazel/proofs.bzl:49`). So this baseline-compiled prover's theorem takes about a third more
than upstream's own figure for its optimized build. Upstream's README says that the logic and the whole
standard library take "about 5 minutes on 12 cores" with the O3 stage 5.

## 3. The workflow and the release (not pushed, not created)

`stage2-x86.yml` (workflow_dispatch; input `tests`, default `a b c`) runs on `ubuntu-latest`. It
downloads the asset `rattle-stage2-x86_64-linux` of release `stage2-x86_64-linux-2026-12-19` with
`gh release download` and checks it against the pinned sha256 `94eab04d...187b` before it runs. It then
runs `tests.sh` for each test, using the checked-out repository as `SRC` (it needs `antt/` and `x86-model/`,
which the fork tracks), and uploads the outputs. GitHub's runner has 4 vCPUs and 16 GB. (c) took 5.7 minutes
on 8 cores here, so expect some 10 to 15 minutes there (an estimate). `tests: a b c d` also proves core there: the theorem's 10.3 GiB peak fits, but it takes
some 25 minutes on 4 threads (an estimate, not run). The YAML parses (Ruby's YAML), but the workflow
itself has not run: that needs the release and the push.

For the integrator:

```sh
bash rattle/tools/arm64-port/M4.1/make-release.sh     # gh release create stage2-x86_64-linux-2026-12-19 --repo punnerud/rattle-mpe --target 9b80a34b6... --prerelease
cp rattle/tools/arm64-port/M4.1/stage2-x86.yml .github/workflows/stage2-x86.yml
gh workflow run stage2-x86.yml --ref arm64-macos
```

## 4. All of upstream's prover tests (runs c4, c5, c6, c7; 8 cores)

These are the 22 `logic_test`s of `tests/prover/BUILD.bazel`. Each one runs as `bazel/logic.bzl`'s
`logic_test` runs it: `env RATTLE=rattle LOGIC_HASHES=logic.hashes bash tests/prover/NAME.sh WORK NAME1
FOLDER1 ...`, with the 42 libraries. Each checks itself and passes if it exits 0. Each runs its own
`logic` step first, and some also run `contracts` of library/core.

| test | exit | wall | user+sys | max RSS |
|---|---|---|---|---|
| `recorded.sh` (c4) | 0 | 36 s | 148 s | 1406 MiB |
| `linking.sh` (c4) | 0 | 268 s | 736 s | 1398 MiB |
| `advice.sh` | 0 | 357 s | 964 s | 3937 MiB |
| `assembly.sh` | 0 | 143 s | 324 s | 1249 MiB |
| `claims.sh` | 0 | 689 s | 1407 s | 3905 MiB |
| `collisions.sh` | 0 | 364 s | 950 s | 3940 MiB |
| `cutoff.sh` | 0 | 48 s | 181 s | 1410 MiB |
| `doubled.sh` | 0 | 49 s | 197 s | 1409 MiB |
| `facts.sh` | 0 | 36 s | 171 s | 1425 MiB |
| `futures.sh` | 0 | 276 s | 845 s | 3813 MiB |
| `hidden.sh` | 0 | 32 s | 145 s | 1420 MiB |
| `hypotheses.sh` | 0 | 22 s | 125 s | 1449 MiB |
| `imports.sh` | 0 | 18 s | 67 s | 1014 MiB |
| `inherited.sh` | 0 | 25 s | 129 s | 1446 MiB |
| `large.sh` | 0 | 150 s | 336 s | 1762 MiB |
| `owed.sh` | 0 | 143 s | 395 s | 1388 MiB |
| `paths.sh` (c7; in c5 it was cut off by the time limit) | 0 | 477 s | 1102 s | 3872 MiB |
| `printing.sh` (c7) | 0 | 38 s | 131 s | 1285 MiB |
| `refusals.sh` (c6; 947 lines of refusals) | 0 | 788 s | 2070 s | 1416 MiB |
| `slices.sh` (c7) | 0 | 95 s | 279 s | 1380 MiB |
| `swapped.sh` (c7) | 0 | 36 s | 149 s | 1407 MiB |
| `unstated.sh` (c7) | 0 | 75 s | 235 s | 1404 MiB |

`tests.sh` runs only `recorded` and `linking` by default (`UPSTREAM` picks others). That keeps the
workflow's (c) within about 10 minutes on GitHub's runner.

## 5. Failures and their causes

None was in what stage 1 compiled. All were in my driver or image, and all are fixed in this folder's
scripts:

| what failed | cause | kind | fix |
|---|---|---|---|
| `logic-env.sh`: `cat: antt/lib/src/Bool.antt: No such file` (62 files) | 62 files of `antt/lib` link into `antt/third_party/lean4/`, which my first archive lacked | image | the archive has `antt/third_party` |
| c1: `low.theorem` exit 1, "`next` has goals that proofs/ doesn't answer" | my crate had no proofs/; the default tactic answers neither the overflow goal nor `returns` | driver (my test) | a `proofs/Lib.antt` with `grind_qf`, as the error suggests. The refusal is now a check of its own ("bare") |
| c1: `app.contracts` exit 1, "this step needs `--contracts` for each `--interface`" | I gave low's interface without its contracts | driver | both, as `linking.sh` does |
| c2: theorem exit 1, "a `from` line stands at the top of its file" | my generated Lib.antt put a `from` line after a declaration | driver | all `from` lines first |
| c2: "a false ensures is refused" passed for the wrong reason | the check grepped `returns`, which the `from` error contains too | driver | the check now needs `next-returns known = grind_qf` and "the goal does not follow" |
| `run.sh`'s budget sum read 0 | `awk` under `nb_NO.UTF-8` reads `0.0021` as 0 | driver | `LC_ALL=C` |
| c5: `status None` after 2700 s, in `paths.sh` | my time limit for 20 tests in a row was too short; the 14 tests before it had passed | driver | c6 and c7 ran the other 6 in parallel |

What is left open (no fix here, as these are outside M4.1):

- **There is no Bazel-free proof driver** in the repository (W9.1's A8; `compiler/cli/rattle/src/build.rt:4`
  says that `build` "checks no proof"). `logic-env.sh` and `tests.sh`'s `d` are the pieces such a driver needs:
  the logic's hashes and folders (`bazel/BUILD.bazel:36-113`, `bazel/logic.bzl:31-61`), and a crate's
  words (`bazel/proofs.bzl:226-285`: `--max-type-depth` from `needs_type_depth`, `--sliced`,
  `--unproved-module`, `--antt` names from `antt_name`, `proofs.bzl:185-192`). The natural home is
  `selfbuild.py` (W9.1 section 4, step 7).
- **`rattle` has no `--version`** (`compiler/cli/rattle/src/main.rt:129-131` checks only for `--help`;
  `compiler/cli/src/arguments.rt:762` prints the usage for any unknown step). That is upstream's design,
  not a port bug, so the workflow identifies the binary by its sha256.
