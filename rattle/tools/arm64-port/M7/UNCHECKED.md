# Theorems that aren't checked on ARM64

These crates have code and rest on a file that the port changes, and no `prove.py` checks their theorem for ARM64. The original's theorem
about the same crate is for x86-64, where our checks run it. The right column says what isn't known on ARM64 because of it. It is written
from each crate's own description. The work belongs to [M7.8](../../../docs/STATUS.md).

`ci_proofs.py unchecked` fails if such a crate isn't named here, or if one that is named has got its check.

## Passes on MIR. These come first, as they change every program

| Crate | What isn't known |
| --- | --- |
| `mir_optimizer` | that the optimizer's own functions meet their contracts: what it inlines and specializes for O3 |
| `rewrite` | that one run of the MIR optimizer gives what its record says |
| `apply` | that the optimizer's functions are put in place of the crates' own only if they fit |
| `inlined` | that an executable of the inlined program is one of the program as written |
| `recurred` | the same after the pass on recursion |
| `pruning`, `pruned` | that dropping what `main` can't reach is done as specified, and leaves an executable of the same program |
| `specialized` | that an executable of the specialized program is one of the program as written |
| `plain_atomics`, `one_thread` | that making atomics plain is only done where no thread is ever started, and leaves an executable of the same program |

## The build

| Crate | What isn't known |
| --- | --- |
| `backend` | that the stages put together, from a program's MIR to its executable, give an executable of that program. Its statement is about an x86-64 process on Linux |
| `rewrite_theory` | the step from the optimizer's runs to that executable |
| `specializing` | that Quick's build of a proved program (specialize, compile, link) meets its contract |
| `beside`, `assembled` | what a program with code from outside MIR, such as an `asm fn`, does |
| `objects` | only that its functions meet their contracts. It serves builds with no verdict, and the original says that no theorem covers the code it writes |

## Commands

| Crate | What isn't known |
| --- | --- |
| `link_versions` | that an unproved link refuses objects compiled against other interfaces |
| `rattle`, `driver`, `cli`, `prover` | that the commands' own functions meet their contracts when they run on ARM64. What is proved of a program is checked by AnTT, not by these |

## Theory

| Crate | What isn't known |
| --- | --- |
| `assembly_theory`, `x64_routines`, `x64_assembly` | nothing that an ARM64 program uses today: they are about `asm fn`s of x86-64, and a program with one is refused for ARM64. If ARM64 gets them, `x64_assembly` needs its theorem |
| `x64_performs`, `x86_processor`, `linux` | that what these say of x86-64's processor and of a process on Linux still holds with our `x64`, whose arithmetic on floats gives ARM64's NaN and not x86's. None of `prove.py`'s three lists for ARM64 reads them |

## From `dyld` to the source on a Mac

`arm64/darwin/lemmas/Composed.antt`. `start_runs`: every run of a process that has just loaded the file has got to `main`
having shown nothing, or is still in the start, or has ended there, having shown at most a beginning of one of three fixed
texts on file 2. `every_run_from_dyld`: with `named_program_follows` on top, from `main` on the process does what the
source's `main` says. Both accepted with the proof store, not from nothing.

- **No program meets the premises on the built program**, so `every_run_from_dyld` isn't shown to speak of any. No
  concrete instance of the start's own premises (`StartPremises`) exists yet either.
- **A run may stay in the start for ever**, as far as these theorems know. The original's theorem on x86-64 says more
  (`threads/src/Theorem.antt`: `FollowsSource` from the loader's state, by `Prepares`).
- **`prepares` as `Composed.antt` states it can't be met** (`Prepares` from `main`'s state needs a `sets_up` still to come).
  It is being replaced by `IsPreparedWith` at `main`.
- Requests are counted from `main`: the start's own `mmap` of the main stack isn't taken for the source's.
- One thread only. The theorem of threads (`source_theorem`, with its premise `ClosesKeep`) isn't put on the start.

| Premise | Who is to meet it | State |
| --- | --- | --- |
| `is_start` (the start's words) | the runtime crate, of what its Rust makes | not applied to a program |
| `loaded_start`, `linking`, `pointers`, `image_is_there`, settings and bounds writable, `enters`, `code_is_fixed` | our linker | NOT met, to be proved |
| `loaded`, `counts`, `counts_writable`, `writable_is_read`, `sizes_fit` | the loading of the file | NOT met, to be proved |
| `somewhere`, `placement`, `statics`, `is_initial`, `prepares` | our compiler and linker | NOT met, to be proved |
| `built`, `routines`, `traps`, `keeps`, `room`, `of_macos`, `safe` | as `NamedProgram.antt`'s table | as there |
| `may`, `may_room` | how `may_call` is chosen, from the room that `dyld` gives | a choice |
| the first process (`IsFresh`) | `dyld` | assumed; that nothing is mapped is how a run is read |
| `is_darwin`, `darwin` | macOS: libSystem's functions that the program calls take and give back what `specs/System.antt`'s rows say, keep SP and the saved registers, and no other word of the program enters the system | assumed |
| `is_started` | macOS: `signal`, `getrlimit`, `sysconf` and `_exit` behave as `specs/StartCalls.antt` says | assumed |
| `closes_pages` | macOS: `mprotect` with no rights closes the pages that it names | assumed |
| `behaves` | macOS: each row's function does what `specs/Behaves.antt` says of it | assumed |
| `assumed` | macOS: what `read`, `write` and a report answer is as `specs/Assumed.antt` says | assumed |

## The start of a Mac program

This isn't a crate without a theorem but a case that the theorem of the start leaves out: a program with thread-locals in its own Mach-O
sections isn't covered. Nothing is said of the thread register at `main`, nor of what `dyld` gives the main thread's variables.

## Calls by name on a Mac

The theorem about a whole program that calls by name (`named_program_follows`, `arm64/darwin/lemmas/NamedProgram.antt`)
is proved for one thread, under premises that no theorem about a built program meets yet: the table at its head says who
is to meet each. That the runtime's `report` is the 37 words that are proved (`NamedReport.antt`), and the one call
that the link fills in, is shown (`report_agrees`, `report_code` and `has_report` of `NamedWords.antt`), as for a call by
name (`words_agree`, `by_name_code`, `has_named`); that the built file has them there is the link's theorem.
Proved, for the routines that call by name: `report` (`NamedReport.antt`), where libSystem
answers as `IsReporting` says; `read`, `write` and `exit` whole (`NamedMoves.antt`, `NamedExit.antt` of `arm64/darwin/lemmas`), where libSystem behaves
as `IsDarwin` says and answers as `IsAssumedBeyond` does; and a covered row's call (`NamedRows.antt`), where it behaves
as `Behaves` says and there is room for its function. The theorem of the Darwin wrappers
(`program_follows`) is about a start and routines that the compiler doesn't build.

Left out too:

- Which error a failed `report` had: MIR is told `EIO` for every one.
- `readv`, `writev` and the other vectored calls, `sendmsg` and `recvmsg`: their memory is that of a list's buffers,
  which a row's kinds don't say.
- `pread` of no bytes at offset 0: what is assumed of `_pread` there calls it a `read` with no room, so the row's
  assumption can't stand beside it.

## What macOS does that no row says

macOS guards some descriptors that its own libraries open. `close` on one, or `dup2` onto one, stops the program. The rows of both
say only what a call that comes back gives.

## What has been accepted by hand on ARM64

No script checks these, so they stay in the tables above. On 25 December 2026 their theorems were accepted on the ARM64 tree
(`over/`), with the proof store (not from nothing), after `beside` was taken out of the dependencies for the trial: its source
names what an x86-64 executable is.

- `driver`, `prover`, `link_versions`: whole.
- `rewrite`, `apply`, `folded`, `pruning`, `plain_atomics`, `mir_optimizer`: whole.
- In part, with these modules left out: `inlined` (`Lemmas.Hosts`, `Lemmas.Theorem`), `recurred` (`Lemmas.Theorem`),
  `one_thread` (`Lemmas.Chain`), `pruned` (`Hollowing`, `Vacating`, `Lemmas.Crates`, `Lemmas.Hollowed`, `Lemmas.Theorem`,
  `Lemmas.Vacated`), `specialized` (`Driver`, `Lemmas.Linking`, `Lemmas.Theorem`, and of `Lemmas.Items`: `Copies`, `Holding`,
  `Reaching`, `Specializing`, `Theorem`), `rewrite_theory` (`Lemmas.Declaring`, `Lemmas.Joining`). What is left out is what
  composes a pass with the theorem about an x86-64 executable, so no chain from a pass to an ARM64 program follows from this.

## Programs outside the start's theorem

The start's theorem (`Joining.antt`, `Composed.antt`) is stated with `IsStart [] []`: no table is made by the start. A
program with a static that holds `&dyn Trait` is outside it (its start makes one table), and so are the statements built
on it, `NamedBuilt.antt` among them. This is to be widened before M7.5's and M7.8's boxes are ticked. Disassembled
starts with no table: `println!` and a file write (built with proofs), a local `&dyn` and `thread::spawn` with `join`
(built without proofs).

## What the generators' note says

`verdict -O3` for macOS prints how many functions came from O3, from Quick and from the baseline. The function that prints
is `#[unconfined]`: it takes the three numbers and returns nothing, so neither the objects nor the verdict depend on it.

## What a macOS verdict says that isn't macOS

A verdict for `aarch64-macos` reads `IsVerified x86_64 limits macos_calls linux_loader code main guarantee`. Only the table of
calls is macOS's in it.

| Part | What isn't known |
| --- | --- |
| Page size | `x86_64` has 4096 bytes and a Mac 16384, so the statement allows unmapping or remapping a part aligned to 4096, which macOS doesn't do as stated |
| Past a mapping | nothing promises a fault: an access past a mapping's end, or in an unmapped part, is a fault of the MIR, which a verified program is proved never to make, and the theorem says nothing of what the machine does there. A part that a program unmaps is so no guard page on a Mac, and the statement never said that it was |
| Target | the fix is an `aarch64_macos` target through the backend's proofs, which rewrite the target to `x86_64` in many places (237 by roscopeco's count). Not done |
| Loader | nothing `linux_loader` says is false of macOS's data, but the claim it makes about the start is proved for Linux's start. On a Mac a reader has to trust the start, which this verdict doesn't cover: a `macos_loader` of its own isn't written |
| Executable | the theorem is about MIR. The executable comes from the runtime and, per function, from the baseline generator or, with `-O3`, from O3, Quick or the baseline |
