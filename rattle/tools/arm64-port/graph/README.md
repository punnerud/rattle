# arm64-port/graph: a planner driven by the code's dependency graph

The next waves of the arm64 macOS port come from the code's own graph, not from a hand-made list.
`extract.py` reads the tree into `graph.json`. `frontier.py` combines it with `status.json` and gives
the ready set, the critical path and a wave plan. `impact.py` shows what a change affects and which
tests to rerun. `coverage.py` lists target-specific code that no test covers and no package owns.

The scripts use only the Python 3 standard library. They read the repo and run git read-only (`log`,
`diff`, `show`, `status`). They write only into this folder. They start no build. Run them with
`nice -n 10`. A full extract takes about 30 s.

## Use

```sh
cd tools/arm64-port/graph
nice -n 10 python3 extract.py                  # graph.json (about 43 MB)
nice -n 10 python3 frontier.py plan            # wave4.plan.json: ready set, critical path, packages
nice -n 10 python3 frontier.py plan --after-doing --out wave4-ahead.plan.json   # look-ahead
nice -n 10 python3 coverage.py                 # coverage.json and a list of the gaps
nice -n 10 python3 impact.py --worktree        # what the changes in progress affect
nice -n 10 python3 impact.py --report          # affected set per recent commit, as a table
nice -n 10 python3 impact.py --commit C --cutoff   # also the crates to rebuild, cut off at unchanged boundaries
nice -n 10 python3 claims.py check tasks.json  # can these tasks run at once? conflicts and lanes
nice -n 10 python3 claims.py history           # the same for the past waves, against their real patches
nice -n 10 python3 claims.py selftest          # the negative controls
python3 frontier.py show P3.6 mod:compiler/backend/runtime/src/calls.rt   # status and the reason
```

### After a wave

1. Rerun `extract.py`, because the code changed.
2. Record each package's result, with the test that proves it:
   ```sh
   python3 frontier.py mark P3.6 --status done --evidence "ladder m1.2 16/16, oracle replay 0 diffs" \
       --test "tools/arm64-ladder/run.sh m1.2"
   python3 frontier.py mark P3.8 --status failed --evidence "threads ladder: dekker hangs"
   ```
   `mark` stores the node's `own_hash` and `hash` and the commit. For a package that is done, it also
   marks every file the package owns as done, with that file's hash.
3. `frontier.py plan --wave wave5` gives the next wave. A done node whose hash has changed since
   then is listed under `stale_since_green`: rerun its tests.
4. `impact.py --git <green>..HEAD` gives the smallest set of tests to rerun.

`frontier.py seed --force` rewrites `status.json` from what was known on 2026-12-19:
- M0 and M1 are done, and so are the packages of waves 1 and 2 (wave1.json, wave2.json,
  ARM64-MACOS.md).
- P2.1, P2.3, P2.4, P3.6, P3.8, P3.9, P4.1 and P4.3 are `doing`.
- Each file of a done package gets its hash at the commit of its last green wave (`git show`).
  Files that wave 3 has edited since then show up as stale.

After that, edit status.json only with `mark`.

## Files

| File | What it is |
|---|---|
| `graphlib.py` | Shared code: a lexer for `.rt` that keeps offsets, use-tree expansion, Tarjan SCC, and the graph loader. |
| `extract.py` | Writes `graph.json`. With `--mir DIR` it reads MIR from the given stage0 WORK folders. By default it finds them under `scratch/`. `--no-mir` skips this. |
| `frontier.py` | The `plan`, `mark`, `seed` and `show` commands. |
| `impact.py` | The affected set and the tests to rerun, for files, `--git A..B`, `--commit C`, `--worktree` or `--report`. |
| `coverage.py` | The "have we covered everything" check. |
| `regions.py` | The region model as a library: a region's nodes and boundary, the claims a diff makes, conflicts and lanes, and the crate build steps a change invalidates. `claims.py`, `impact.py --cutoff` and a build scheduler import it. |
| `claims.py` | Claims for agents working at once: `claim`, `release`, `list`, `check`, `callers`, `derive`, `verify`, `merge`, `history`, `selftest` (below). |
| `merge_check.py` | Which branches merge, what to check again, and what collides (below). `merge_check_test.py` has its tests. |
| `claims.json` | The live claims. Only `claims.py claim` and `release` write it, under a lock, atomically. |
| `status.json` | Status per node: `todo`, `doing`, `done` or `failed`, with evidence, tests, hashes and the green commit. `in_flight` lists the files git showed changed at seeding time. |
| `wave4.plan.json`, `wave4-ahead.plan.json` | The plans for wave 4, strict and look-ahead. |

## The graph

Each node has an `id`, a `level`, a `kind`, a `path`, `class`, `evidence` (`file:line` plus the text),
`own_hash` and `hash`. Each edge has `from`, `to`, a `kind` and `approx` (true when the edge is
inferred). Edges point from the dependent to its dependency.

| Level | Id | What it is | Source | How exact |
|---|---|---|---|---|
| package | `pkg:P3.6` | A work package of PLAN.md, its plan dependencies (`plan-dep`) and the files it owns (`owns`) | PLAN.md tables, wave1.json, wave2.json | The dependencies are as written. The P5 dependencies are inferred from the text (P3.10) and marked approx. File names are matched by suffix, preferring files near the row's other paths. Misses are in `files_unresolved`. |
| crate | `crate:compiler/backend/x86/assembler:assembler` | `rattle_library`, `rattle_binary`, `rattle_test` and `printed_crate` targets. `depends` comes from `deps`, plus core unless `uses_core = False`. It also covers the AnTT projects (`crate:antt:bootstrap/backend`, `crate:antt:bootstrap/backend-a64`) and groups of plain files (`files:*`). | BUILD.bazel. This is the same list `bootstrap/steps.sh` reads for stage0. | Exact as declared. Generated crates (`table_listings`, `logic-hashes`, `source-hash`) have no sources here. |
| module | `mod:<path>` | Every `.rt` file in a crate's `mod` tree, and every `.antt` file of the two AnTT backends. Also the scripts, C and Rust files the port touches (bootstrap/*.sh, stage0.sh, bootstrap/image, runtime/darwin, backend-a64/container and runtime, tools/a64-harness). | `mod` (with `#[path]` and inline modules) and `use` trees resolved through modules and `pub use` re-exports. AnTT `from X use` / `use X as`, with mounts. | The `mod` tree is exact. `use` resolution is close: it ignores `cfg` and macros. `path-ref` (a qualified path in a body) and `calls` (module-level calls from the function level) are approximate. |
| function | `fn:<path>::<Type>::<name>` | Functions and methods of the crates under `compiler/backend/**` (about 20k). With `--fn-level stage1`, also those of every other crate of stage 1. Reading `scratch/stage1-work`'s MIR (740 MB) then took over 20 minutes, so that is not the default. claims.py and regions.py parse functions straight from the source, so claims are at function level in every `.rt` file anyway. | Its own brace-matching parser. It skips `ensures`/`requires` clauses and `ghost` blocks. | **Approximate** (below). `calls-exact` edges come from MIR, where a WORK folder has it. |
| test | `test:rung:m1.1`, `test:feature:floats`, `test:oracle:add`, `test:harness:calls`, `test:crate:<pkg>`, `test:port:P3.2` | The test map: `exercises` edges to what a test reaches | catalog.json (crate lists, `needs`), x86-oracle vector families, a64-harness folders, crate `tests/` folders and their stage0 `crates` lists, tools/arm64-port/P*, runtime/darwin/tests | Approximate. Ladder features are matched to backend nodes by words. Oracle families are matched to the lowering functions in arm64/assembler by name. Harness folders are matched by module name. |

### The approximate call graph

- A free call `f(..)` resolves in the module's scope: local functions, named imports, then glob
  imports.
- `path::f(..)` resolves through modules and re-exports. `Type::f(..)` and `Self::f(..)` resolve to
  methods of that type in the crate.
- `self.m(..)` resolves to methods of the enclosing `impl` type. Rattle spreads `impl Codegen` over
  many files, so the whole crate is searched.
- Any other `.m(..)` links to every method named `m` in the crate and the crates below it, if there are
  at most 6. With more candidates, the call is recorded in `unresolved_calls`.
- A function name used as a value gives a `refs` edge (function pointers).

Not followed: closures passed in and called later, `dyn` and trait dispatch (other than by name),
generic instantiation, macros (`macro_rules!` bodies), `cfg`, and calls from inside macro invocations
whose tokens hide the call. Nested functions count as part of their parent.

**Measured against MIR.** stage0 WORK folders hold MIR for every function they compiled. In
`scratch/w3-P3.6/s0/x86.work` that is the baseline backend, object, layout, abi, mir and types, plus
the arm64 encode/assembler/runtime folders. The MIR ids map to names through the `Crate_*` records
(`id`, `name`, `parent`, `crate`), and each WORK crate maps to a repo crate by the contents of its
`pieces/`. `M.function ID` gives exact direct calls. `M.method` (trait calls) and instance ids of
generics are left out, and their counts are reported. This is cheap (about 1 s) and done by default.
On 2026-12-19 it gave 5,838 exact edges:
- 72% of them are also in the approximate graph (recall).
- Precision depends on how the call was resolved: `local`, `path`, `method-self` and `assoc` are 99-100%
  right; `method-name` is 46% right (it over-links on purpose).
- Most misses are calls through fields (`self.x.m()` with more than 6 candidates), calls inside
  closures, and helpers reached through traits.

MIR covers only what the WORK's app reached, and the folder may be in use. Each run reads whatever is
there.

## Classification

Each module and function gets a `class`:

- **target-specific**: evidence is found. The kinds are
  - `x86_direct`: it uses a crate in compiler/backend/x86 other than the assembler;
  - `x86_impl`: it is inside compiler/backend/x86;
  - `x86_api`: x86 register or instruction names from the x86-shaped `assembler` crate. That alone
    gives `severity: x86-api`.
  - `linux_syscall`: `#[system_call]`, syscall names or numbers, `os::linux`, futex, statx, ...;
  - `elf`;
  - `proc` (`/proc/`);
  - `page4k`: 4096, 4095, 0xfff or a shift by 12, on a line that also mentions pages;
  - `target_name`: an `"x86_64..."` string or `target_arch`;
  - `inline_asm`;
  - `host_linux` in scripts: musl, nproc, rust-lld, `--build-id`;
  - `x86_isa_antt`: the x86 AnTT backend.

  Every mark has `file:line`. Weak kinds such as `page4k?`, `a64_aware`, `ghost_x86` (spec references
  that matter only for proofs) and `bash4?` are recorded but do not make a node target-specific.
  `#![targets("x86_64-linux")]` lines are ignored, because P3.1 handles them with sed.
- **ported**: it lives on the arm64 side (compiler/backend/arm64, runtime/darwin, runtime macos_arm64,
  link macho, bootstrap/backend-a64, tools/a64-harness, mac-env.sh, stage0-cache.sh). Files that done
  packages own also count as done through status.
- **target-neutral**: parsed and no evidence. **unknown**: generated or external (AnTT mounts).

Each node also gets a milestone:
- crates in the closure of `compiler/cli/bootstrap` are M3, and the rest of `compiler/cli/rattle`'s
  closure is M4;
- library is M2;
- codegen/quick and the x86 inst/encode/machine/support crates are M5, since their twins are P5.1 and
  P5.2;
- optimizing is M6;
- refinement, proofs, specs, lemmas and theory are M7.

The plan output lists the target-specific crates in stage 1's closure that the milestone rule defers
(`stage1_crates_deferred_by_path`). Check that stage 1 does not call them on its arm64 path.

## Status, readiness and the plan

The effective status of a node is resolved in this order, and `frontier.py show` prints the reason.

1. An entry in status.json.
2. Neutral if the node is target-neutral.
3. If packages own it: `doing` if any owner is doing. Otherwise the status of the first owner in plan
   order that is not done. `done` once all owners are done.
4. `doing` if git status shows the file changed now (`--no-git-locks` turns this off).
5. `done` if the node is ported.
6. `covered`:
   - x86-api-only code is covered by the A64 twin of `assembler` (P3.4a-c);
   - library code with only Linux evidence is covered by the shim, because std stays Linux-shaped
     (P2.2);
   - bootstrap/backend is covered by its twin backend-a64 (M1);
   - other nodes are covered by a twin path (`x86`→`arm64`, `elf`→`macho`, `linux`→`macos_arm64`/
     `darwin`) once that twin is done.
7. `deferred` if the milestone is after `--max-milestone` (default M4).
8. Otherwise `todo`.

An unowned target-specific module gets an inferred owner: the packages that own other modules of the
same crate.

**Units** are the remaining modules and packages (todo, doing or failed).
- A unit depends on the modules it uses or calls. Through target-neutral modules, it depends on the
  non-neutral ones they lead to.
- A unit also depends on the plan dependencies of the package now responsible for it.
- If the owner is only inferred and that owner is doing, the unit also waits for the owner.
- A package depends on its plan dependencies and on the modules it is responsible for.

Strongly connected components are one unit (`cycles`).

- **Ready**: a todo component whose dependencies are all done, neutral or covered.
- **Critical path**: the longest chain of remaining components, weighted by the lines of their
  target-specific functions, or the PLAN.md line estimate for a package.
- **Priority**: critical path first, then the number of remaining components that depend on the unit
  (`unblocks`).
- **Packages**:
  - Ready components that share a file, or the same owner or crate, go into one package, up to
    `--max-lines` (1,500).
  - A blocked component of the same crate goes into the package after its prerequisites when its only
    open dependencies are already there (`absorbed_after_ready`).
  - A component that touches a file of a doing package, or a file git shows changed, is left out
    (`ready_locked_out`).
  - Each package lists `may_edit`, `must_not_edit` (doing packages' files, in-flight files and the
    other wave packages' files), `deps_satisfied`, `suggested_tests` (tests that exercise its nodes,
    with the smallest ladder programs) and `tests_to_write` (target-specific functions no test
    exercises: one small oracle-style program each).
  - A `warning` names any doing package that shares a crate with it.
- **--after-doing** plans as if the doing packages pass, but only those whose own plan dependencies
  are done. P4.1, for example, waits for P3.11. Their files stay locked.

The plan also lists:
- `plan_vs_code_inversions`: code that uses a file a later package changes;
- `unowned_target_specific`;
- `shared_blockers`: one node that blocks several units, and so is done once for all of them;
- `stale_since_green`.

## Hashes

- `own_hash` covers a node's own source: the file for a module, the text of a function, the row for
  a package.
- `hash` combines `own_hash` with the hashes of what the node depends on (all dependency kinds),
  computed over strongly connected components, the way Bazel and Nix do it. A cycle shares one
  component hash.

"Unchanged since the last green run" is then `status.nodes[n].own_hash == graph.nodes[n].own_hash`,
or the same test with `hash` to include the dependencies. `frontier.py` uses `own_hash` for
`stale_since_green`.

## Impact and coverage

`impact.py` maps changed lines to functions, using the hunks of `git diff -U0`. For a commit, it
does this only if the file is unchanged since then; otherwise the whole file counts. It then takes the
reverse closure:
- functions over `calls`, `calls-exact` and `refs`;
- modules over `uses`, `calls`, `path-ref` and `imports`;
- crates to rebuild over `depends`.

It is conservative in these cases:
- A change outside every function changes the module, and so every function of every module that
  uses it.
- A changed function also pulls in every function with an unresolved call or method of the same name
  in a crate that can reach it.
- `macro_rules!` affects the whole crate.
- A BUILD.bazel change affects the crate and all crates above it.
- A changed test file reruns its own test.

The tests to rerun are the tests that exercise anything affected.

`--cutoff` adds the rebuild set with early cutoff from `regions.invalidated`, which is described
below under "The region model as a library":
- A body-only edit rebuilds only its own crate's object.
- An exported header, a type or a `pub use` reruns the direct dependents. It goes further only where
  their own interface changes.

On the last 15 commits, P3.6 (386b5cd36) has a full closure of 140 crates (10,069 functions). With
cutoff it reruns 71 crates (the direct dependents of the two assemblers), and the interface changes
in 4 of them. For 4B.3 the numbers are 80 crates against 5, and for 4B.2/4B.4 79 against 1.

Synthetic cases:
- a body-only edit of a leaf backend function: 1 crate;
- a body edit of a plain library/core function: 1 crate;
- a body edit of a `const fn` in core (`Option::unwrap`): every crate reruns, because core's codegen
  interface carries its MIR. The interface changes in 2 crates;
- a signature edit of the most called pub function (`mid_func` `reg`, 738 sure callers): 13 crates
  rerun and 1 interface changes;
- a change of `enum Option`: all 1,124 crates rerun, and the interface changes in 322.

Retest and reprove with cutoff are not built.

`coverage.py` checks each open target-specific module and function. For each one it asks whether a
test reaches it (exact, through its module, or only through its crate) and whether a package owns it
(or an inferred owner exists).

## Claims: several agents on the same code at once

`claims.py` tells whether two pieces of work can run in parallel, and if not, what the two agents
have to agree on. It is optimistic, like MVCC. Rattle type-checks everything, so a conflict that the
claims miss shows up when the patches are merged and built, and one side redoes its part. A missed
conflict costs rework, not safety. So claims are hints at function level, nothing is widened to a
whole crate, and the guesses of the graph give a score, not a block.

### A claim

A claim is a region and a kind.

- Region: `fn:<path>::<Type>::<name>` (the graph's id), `<path>:<line>` or `<path>:<a>-<b>`, a file
  (`<path>` or `mod:<path>`), or `crate:<label>` (avoid it: it takes every file of the crate).
- Kind:
  - `body`: only the inside of function bodies, comments and private `use` lines;
  - `add`: new functions or items. It is public or private: `derive` marks each one (`"public"`), and
    `claim --kind add --private` says so for a claim. An exported addition changes its crate's interface
    (dependents rebuild), a private one only its object; neither changes anything another claim depends
    on, since nothing names the new item yet, so the conflict rules treat both alike. `verify` reports a
    `--private` claim whose change adds an exported item;
  - `contract`: `requires`/`ensures`/`decreases` clauses, `#[total]`, module-level `ghost` lines,
    `specs/*.antt`;
  - `signature`: a function header (name, parameters, result, generics, attributes), a type, trait,
    const, static, `pub use` or macro, and removing a function;
  - `build`: a BUILD.bazel file;
  - `file`: a whole file that is not Rattle source (scripts, C, the AnTT backends, docs).

A line outside every function belongs to a gap, named by the functions around it
(`gap:<path>@<before>|<after>`). A struct or an impl header lives in a gap.

### When two claims conflict

Two claims conflict for sure (score 1) if one of these holds:

- (a) They take the same function or gap, one takes a whole file and the other a part of it, or their
  line ranges overlap. Two body claims on different functions of one file never conflict, because
  `git apply -3` or `patch` merges them.
- (b) One changes a boundary that the other's region depends on, by an edge the graph is sure of:
  - a caller, by a MIR call (`calls-exact`), a call resolved by scope or path, or a function value;
  - a function that names a changed type, trait or const from a module that uses the type's module;
  - a method of a changed type, or an impl of a changed trait;
  - BUILD files of two crates where one depends on the other.
  - A contract change conflicts for sure only with a contract or signature claim on a caller, since
    that agent is rewriting the proof that leans on it.

They conflict perhaps (likely, score below 1) for what the graph only guesses. The score is the
chance of a real collision, from the edge's measured precision where there is one:

| Guess | Score |
|---|---|
| A call matched only by method name (46% precise against MIR) | 0.46, or 0.05 when the caller has MIR and MIR shows no such call (only a trait call is left) |
| `Type::f` matched by type and name | 0.6 |
| An unresolved call with the same name | 1 / (functions with that name), at most 0.5 |
| The name in the other's text with no edge | 0.3 |
| A contract change under a caller's body edit | 0.3 |
| A changed macro, and an edit elsewhere in its crate | 0.3 |
| A whole-file edit of an AnTT or C module, and a module that imports it | 0.3 |
| A BUILD change, and an edit in that crate | 0.1 |

A pair's score is 1 if any reason is sure, else 1 - Π(1 - s) over its distinct reasons. Each
reason names the boundary, who changes it (the claim's task), the package that owns the boundary's
file (`owns` edges), and who depends on it.

Body-only claims on different functions never conflict, even in one crate.

### The protocol

1. **Planner.** Write the wave's tasks as a JSON list, `[{"task": "W6.1", "claims": [{"region": ...,
   "kind": ..., "items": [...]}]}]`. Then run `claims.py check tasks.json`. It prints the pairs that
   conflict and the lanes:
   - **lanes**: connected parts of the sure-conflict graph. Each lane is done in order, and lanes need
     no coordination with each other;
   - **rounds**: a greedy colouring, so the tasks of a round can all start at once;
   - **expected rework**: the likely pairs that still run at once, as score × the smaller task's
     changed lines.

   It also prints the same numbers for the conservative scheme (likely counts as sure), for file
   level, and for what `frontier.py` does today (a shared file or crate merges two packages).
2. **Agent, before editing.**
   ```sh
   claims.py claim --agent a1 --task W6.1 --kind body fn:compiler/backend/link/src/macho/symbols.rt::write_symbols
   claims.py claim --agent a1 --task W6.1 --kind signature --with-callers fn:...::emit_pair
   claims.py callers fn:...::emit_pair    # what a signature change has to edit
   ```
   - A sure conflict with another agent's claim refuses the claim (exit 3) and says what to agree on.
     `--force` records it anyway, for a pair that has agreed.
   - A likely conflict is only printed.
   - `--with-callers` also claims the bodies of the sure callers, which a signature change edits.
   - Claim more as the work grows. A body claim that starts calling something new is fine. If that
     thing's signature is claimed by someone else, the call is your coordination.
3. **Agent, before handing in.** Run `claims.py verify --agent a1 --worktree PATH...` (or
   `--patch FILE`). It derives the claims from the real diff and lists every change outside your
   claims, or of a stronger kind than you claimed (a header changed under a body claim). Then run
   `claims.py release --agent a1 [--task W6.1]`.
4. **Merge.** `claims.py merge A.diff B.diff ...` applies the patches in order on `--base` (HEAD by
   default) in a temporary folder. Nothing in the repo or in git changes. A patch that does not apply
   is a textual conflict: that task redoes its part on top of the others. Then the cheap boundary
   check runs: for each signature change, it looks at the functions the other patches changed, and
   flags a call with the old argument count or a name that a patch removed. It names the task to
   redo. Last comes the real type check. `--typecheck CMD` runs CMD once per touched crate in the
   merged tree, with `{crate}`, `{root}` and `{dir}` filled in, for example the native stage-1
   `bootstrap interface` and `mir` steps (`tools/arm64-port/P2.4/test.sh` shows the arguments). The
   cheap check takes under a second. The native `interface` step of core takes about 15 minutes, so it
   is not run by default. First applied wins: the redo goes to the later patch.

`claims.json` holds `{"claims": [{"id", "agent", "task", "region", "kind", "keys", "items", "path",
"since", "head"}]}`. Write it only with `claim` and `release`. They take `claims.json.lock` (a folder,
made atomically; a lock older than 60 s counts as stale), then write a temporary file and rename it.

### The region model as a library (regions.py)

The claims check and a build scheduler share one model. These are plain functions over graph.json.
An `Index` holds the graph and the caches of one run, and there is no other state.

```python
import regions
idx = regions.load()                                   # or regions.load(path), regions.load(graph)
r = regions.resolve(idx, "fn:compiler/backend/codegen/baseline/src/target.rt::emit_pair", "signature")
regions.region_nodes(idx, r)       # the graph nodes inside it
regions.boundary(idx, r)           # {kind, items, exported, dependents: [(node, score, why)]}
t = regions.task_from_worktree()   # or task_from_commit(c), task_from_patch(name, file), derive_file(path, old, new)
regions.invalidated(idx, t["claims"], t["texts"])   # the crate build steps to rerun
regions.conflicts(idx, task_a, task_b)              # (score, reasons)
regions.independent_lanes(idx, tasks)               # {lanes, rounds, likely}
```

`invalidated` works at crate level, and only for interface versus object:

- A crate reruns its three steps (interface, codegen-interface, object) when its own source changed,
  or when a direct dependency's interface or codegen interface changed. Those are the files each step
  reads.
- Its interface output changes for any of these:
  - a header or contract of an exported function (plain `pub`, or a trait method);
  - a gap item: a type, trait, const, `pub use` or macro;
  - an added item that other crates can name (`add_exposed`): a plain `pub` item (also inside a private
    module, since whether a `pub use` reaches it is not read from the text), a `pub use`, an impl of a
    trait, an exported macro, a crate attribute, a foreign item, and any item of an inherent impl of a
    type the crate declares `pub`, private methods included. Not: private and `pub(crate)` items,
    private macros, private generic, `#[inline]` and `const fn` functions, items of an impl of a private
    type. Lines inserted into an item that was there before (a field, a variant) are a change of that
    item, not an addition;
  - a BUILD change;
  - a dependent's public header that names a changed type of a dependency, or a `pub use` of a changed
    item. The interface copies what its public names reach.
- Its codegen interface output also changes for these:
  - the body of a `const fn`, whose MIR it carries;
  - a dependent's private field or const that names a changed type;
  - a change of core's or std's interfaces, for every crate that depends on them directly, and of any
    dependency's, for std: a codegen interface records the checksums of those files
    (`driver/src/session.rt`, `library_checksums`).
- A body edit of any other function changes only its own crate's object. The stage-1 build is the
  baseline. Generic and `#[inline]` bodies reach other crates only in the optimizing build's `export`
  step, and those are flagged as `export_changed`.
- Where a crate's interface outputs stay the same, propagation stops. Its dependents do not rerun.

How exact it is:
- The decision is made from the text: the header before and after, and names matched as words.
- The rule for additions was measured: 25 edits of heap and alloc (W6.3/README.md, "Which additions
  change an interface"), each built with the native stage 1 and its interface bytes compared. The model
  is right on 22 and errs toward more on 3: a `pub` const and a `pub fn` in a private module (not
  reachable, so the bytes stay), and a body edit of heap's `deallocate`: the function parser ends that
  function at its `total_if { .. }` clause, so the body's lines lie in a gap, and a line inserted there
  counts as a change of the item around it. It missed none. Before, an added item never counted, and W6.3's predict test missed alloc and std after
  a `pub const` was added to global.
- It errs toward more in three places:
  - a contract change of an exported function counts as an interface change;
  - any type change counts as a layout change;
  - a BUILD change counts as a change of the crate's interface.
- Its dependents' interfaces are then cut off unless they name a changed item.
- A runtime scheduler should still compare output hashes. The prediction says what to schedule, the
  hash says what changed.

### Measured on the past waves (2026-12-19)

`claims.py history` treats each commit as a task, as if they had all started from the same parent.
It derives the claims from the real patches and predicts the conflicts. Then it checks each pair
against the patches themselves:
- B's patch is applied to its parent with A's change reverted. A failure is a textual conflict.
- Then the boundary check runs: B calls a signature that A changed, or B names an item that A
  changed or added. The item counts as added when `git grep` does not find it at A's parent.

| Set | Tasks (pairs) | Lanes: optimistic / conservative / file / frontier.py | Real redos | Missed by optimistic | Order needed (B used A's new item) |
|---|---|---|---|---|---|
| Wave 4 and 4b (W4.1-2, 4B.1-4, P3.6, P2.3, P2.4) | 7 (21) | 7 / 7 / 7 / 7 | 0 | 0 | 2 (4B.1 and 4B.3 use P3.6's `WRITES_A64`) |
| The last 15 commits (11 that touch rattle/) | 11 (55) | 9 / 9 / 9 / 9 | 0 | 0 | 2 (the same) |
| Wave 5 in progress (W5.C, W5.D, the rest of the work tree) | 3 (3) | 3 / 1 / 3 / 3 | 0 (the patches merge cleanly; the check finds no break) | 0 | 0 |

- The past waves were planned file-disjoint by frontier.py, so function-level claims add no lanes
  there.
- The two real dependencies were new items, not changed signatures. That is a plan order, which a
  planner gives before anyone claims.
- In wave 5 the conservative scheme would serialize all three tasks, through two likely pairs
  (scores 0.58 and 0.17). The cause is W5.D's contract changes on `open_frame`, `close_frame` and
  `is_a64`, which functions in the other tasks name. The optimistic scheme runs them at once, and the
  merge confirms that nothing breaks.

The gain is in what frontier.py does not let start. `claims.py frontier-gain` counts it:
- frontier.py makes a unit wait for every module it uses that has work left.
- The boundary rule makes a unit wait only for plan dependencies and for modules whose boundary is
  changing now (the work tree's signature changes).

| Max milestone | Remaining components | Ready (frontier.py) | Ready (boundary rule) | Still blocked: plan dep / changing boundary |
|---|---|---|---|---|
| M4 (default) | 28 | 0 | 0 | 12 / 0 |
| M7 | 173 | 5 | 138 | 13 / 6 |

The boundary rule assumes that the work left below is body-only. In the past waves, 12 of about 475
derived claims (2.5%) changed a signature. A unit started early redoes its part only when the module
below changes a signature it uses, and the merge check names it.

### How exact it is

- The function parser is extract.py's, so the ids are the graph's. A header is everything from its
  attributes and `pub`/`const`/`unsafe`/`extern` to the body's `{`. The contract is the clause part
  of it, plus `#[total]`. A header change of any other kind counts as a signature change, including
  `#[inline]`, generics and `where`.
- Gap lines are sorted by their text. Comments, blank lines and private `use` lines count as body.
  `ghost` lines count as contract. Anything else counts as a signature change of the item the line
  names, or of the item above it (struct, enum, impl, ...).
- Sure edges miss calls that the graph does not see: about a quarter of the exact calls in crates
  without MIR, trait calls (MIR's `M.method` is not mapped), closures and macros. Those pairs show up
  as likely or not at all. The merge check is the backstop.
- The merge check knows names and argument counts, not types. A changed parameter type with the same
  count passes it. Only the Rattle type check catches that.

## Merging several branches: merge_check.py

`merge_check.py` says of branches that exist: which can be merged as they are, what has to be checked again, and
where someone has to choose. Two edits in one file are no collision. Two different edits of one function are.

> [!WARNING]
> It helps with merging and proves nothing. After it, `main` still needs its full check.

```sh
python3 merge_check.py main a b c                  # a queue: main+a, then b against that, then c
python3 merge_check.py main a b c --pairs          # each pair by itself
python3 merge_check.py main a b --out DIR          # also write the merged tree to a new folder
RATTLE=... python3 merge_check.py main a b --check # also run the checks that it asks for, and no others
RATTLE=... ANTT=... python3 merge_check.py main a b --check --prove   # and try the contracts
python3 merge_check_test.py                        # the tests; with $RATTLE, the compiler is asked too
```

| Exit status | Meaning |
|---|---|
| 0 | Everything merges, or it does after the checks that `--check` ran |
| 1 | A collision: someone has to choose |
| 2 | A usage error |
| 3 | Something has to be checked again, or we can't say what and the whole crate has to be |
| 4 | Types and borrows are settled, but a contract isn't checked |

With several results, 1 counts before 3, and 3 before 4. A branch that collides is left out of the queue. It changes
no branch, and new objects go to the `--work` folder and not into the repository. The first run reads each source
file once and keeps its words in `--index`, so later ones start faster.

### The rule

Each branch is a transaction. The items are what `regions.split_items` cuts a file into: functions, types, constants,
impls, macros, imports, ghost code and AnTT definitions.

- Its **write set** is the items it changed, each with the promise that changed, if any: a signature, a contract, a
  type, a constant's value, an inline body, an impl, an AnTT definition. A change of just a body has none.
- Its **read set** is every promise that its changed items use.

1. Both wrote the same item. If the tokens are equal, without comments and spaces, it's no collision. Nor is it if a
   function has the same header and the same MIR. Otherwise it is one.
2. One wrote a promise that the other reads: check the reader again. It's a collision only if that check fails, and
   each side passes alone.
3. An item that **neither** changed reads a changed promise of both: check it again. If it reads only one's, that
   branch's own check has covered it.

What can't be named exactly falls back to the whole crate, as "unknown".

A queue needs one check for each branch, since each is compared with all that was merged since its base.
The sets and the queue follow the intent ring and the footprints of [mpedb](https://github.com/punnerud/mpedb)'s
design. There too, the conflict test isn't used in production, so that isn't evidence that this one is right.

### Equal MIR

The merged tree is compiled twice, once with each version of the function, and the crate's **whole** MIR has to be
equal: every item's id, name and bytes, for both targets. Ids are hashes of paths, so a new item doesn't move them. But
items in a block and closures are numbered, and a nested function can change while the bytes of the one around it
don't. Comparing the whole crate finds that.

MIR has no contracts, ghost code or code that `cfg` left out. So the headers have to be equal, and a body with a clause,
an attribute, `cfg`, `debug_assert`, `line!` or the like is never settled by MIR. What a macro hides with `cfg`
for another feature isn't seen.

### What each check says

- `mir`: the crate parses, and its types and borrows fit, for `aarch64-macos` unless `--target` says otherwise. It
  says nothing of contracts. The compiler has no step for one function, so this is for the crate.
- `theorem --trial --only NAME` (`--prove`): the functions named have proofs, given the contracts of the rest. It's a
  trial, not a theorem. It runs only for crates that `compiler/backend/arm64/prove.py` knows, for x86-64 as there. An
  AnTT file, or a reader that we only may have found, needs the whole crate. A refused proof counts as a collision,
  though we don't try each side alone, as we do for types. It unpacks the merged tree, which takes a while.
- With neither, a changed contract gives "contract not checked", never "merges".

`$RATTLE` may be a wrapper that keeps proofs in a store, so that only what the merge changed is proved.

### What it handles, and what is "unknown"

| Case | Answer |
|---|---|
| A new name that shadows another | Found, if the reader's file has a glob or takes it by a path; methods and macros always |
| A `use` of all names | Unknown for the items of that file, or of all crates above if it is `pub` |
| Macros | Its users are readers. If a macro that writes items changed or uses what changed, unknown |
| Impls of one trait | Two for the same type are found, in any two files. An impl for many types: unknown for all above |
| Types that aren't named | Followed through signatures, fields, aliases and constants, and then unknown |
| Generic functions | Their header is a promise. Their body isn't, since each is checked once, for all types |
| Inline bodies | A promise, though only the machine code of others copies them |
| Constants, `const fn` | A promise, also through other constants |
| Ghost code, `specs/`, `proofs/`, `lemmas/` | By definition and name. AnTT of a crate and code of the same crate with no name in common: unknown |
| AnTT names from other modules | By the module's name in the import. Two modules of one name are taken as the same, since scripts here copy files to other places |
| Files in `over/` | Unknown if the other side changed the file that it replaces |
| Renamed files | By git's detection. The old module name is a promise. An item moved to another file and changed by the other side is a collision |
| Deleted and used, deleted and changed | Check again; collision |
| BUILD.bazel, `#![..]` | Unknown for that crate |
| Other files | git's text merge decides. A script that reads a changed file isn't found |

Where git reports a conflict but no item collides, the file is put together by items. Where git merges without a word
but an item would be lost or doubled, that is found too. The result is used only if it has exactly the items
that both sides ask for. Of comments that both changed, the first side's stay.

Two branches with several merge bases are compared with those merged, as git does. A crate that has to be checked
whole is named with a few of its items, not all. Following names stops at 100, and then the answer is unknown for each
crate that sees the changed one. So branches that are far apart often get "check nearly everything".

It can still miss: a reader whose link isn't in the text, such as a name that a macro makes from pieces; effects on
time and memory; files that a program reads while it runs; anything only a test would show. C, Python and shell files are only text to it.

### How it was tested

- **Pairs made for it** (`merge_check_test.py`): for each case above, a pair that has to be found and a near twin that
  must not be, in both orders. With `$RATTLE`, the compiler also checks A, B and the merged tree. When only the merged
  tree is refused, the tool may not have said "merges".
- **The 32 merges in the history of `main`** when it was written: git had conflicts in 2, and it found collisions in the
  same 2. Of the rest, 13 merge, and 17 ask for checks: 9 of them for at most 6 crates, 8 for about 400 to 550. We
  compared each result with the merge commit, item by item. All that people changed by hand was in those two, and in
  places that the tool had named.
- **The 21 pairs of seven live branches**: git had conflicts in 11, and it found collisions in the same 11. In 7 of
  these it also found items that git merges without a word. In six, both branches add a field `link` to the record
  `Chip`, in different places and with different values, and git's text has the field twice.
- **The checks, on real code**: `--check` on one past merge, which passes for its 5 crates. `--prove` on two pairs made in
  `compiler/limits`: one side changes the contract of `max_type_depth`, and the other lets `is_same` rely on it. git
  merges both. Where the contract got weaker, the proof of `is_same` is refused, so it's a collision. Where it says
  the same in another way, the trial passes.

The first version of the tool missed some of these, and each miss is a test now: AnTT libraries outside any crate, a
deletion when there are two merge bases, and a contract that changed together with a signature.

## A periodic full run stays necessary

The graph is approximate. The call graph misses about a quarter of the exact edges, and `use`
resolution ignores macros and `cfg`. The test map is matched by names and words. So `impact.py` can
leave out a test that a change breaks, and `frontier.py` can call a unit ready when a dependency it
cannot see is still open. Treat them as a way to order work and to choose the tests for a quick
check, not as proof.

Run the whole ladder (`tools/arm64-ladder/run.sh`), the oracle replay and the harnesses regularly: at
least once per wave, and before a milestone is called done. Rerun `extract.py` after every wave. Each
miss a full run finds is an edge the graph lacks. Add it: a test-map entry in `extract_tests`, a
covering rule, or a better resolver.
