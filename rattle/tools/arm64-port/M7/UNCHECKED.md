# Theorems that aren't checked on ARM64

These crates have code and rest on a file that the port changes, and no `prove.py` checks their theorem for ARM64. The original's theorem
about the same crate is for x86-64, where our checks run it. The right column says what isn't known on ARM64 because of it. It is written
from each crate's own description. The work belongs to [M7.8](../../../docs/STATUS.md).

`ci_proofs.py unchecked` fails if such a crate isn't named here, or if one that is named has got its check.

## Passes on MIR. These come first, as they change every program

| Crate | What isn't known |
| --- | --- |
| `specialized` | that an executable of the specialized program is one of the program as written |

The other passes are checked by `quick/prove.py`, as what a Mac's `-O3` build rests on. `inlined`, `recurred`, `pruned`,
`one_thread` and `rewrite_theory` are checked in part: their theorems that join a pass to an x86-64 executable are left out
(`compiler/backend/arm64/quick/left_out.tsv`). What the passes keep for a Mac program is said by `mac_objects`' theorem.

## The build

| Crate | What isn't known |
| --- | --- |
| `backend` | that the stages put together, from a program's MIR to its executable, give an executable of that program. Its statement is about an x86-64 process on Linux |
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

## What has been accepted by hand on ARM64

No script checks these, so they stay in the tables above. On 25 December 2026 their theorems were accepted on the ARM64 tree
(`over/`), with the proof store (not from nothing), after `beside` was taken out of the dependencies for the trial: its source
names what an x86-64 executable is.

- `driver`, `prover`, `link_versions`: whole.
- In part, with these modules left out: `specialized` (`Driver`, `Lemmas.Linking`, `Lemmas.Theorem`, and of `Lemmas.Items`:
  `Copies`, `Holding`, `Reaching`, `Specializing`, `Theorem`). What is left out is what composes the pass with the theorem about
  an x86-64 executable, so no chain from it to an ARM64 program follows from this.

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
