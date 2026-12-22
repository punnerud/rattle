# A proved ARM64 baseline

`assembler/` and `encode/` are what the compiler uses. **Everything else here is an experiment beside
it: no build reads it, and the compiler's output doesn't depend on it.**

The original proves its baseline generator over a [small machine](../x86/assembler/specs/Machine.antt), for any
processor that [follows](../x86/assembler/specs/Follows.antt) it. Here each instruction of that machine is a few
words of A64, and AnTT checks that an ARM64 processor follows them.

## Where it is from

Copied from [roscopeco/rattle](https://github.com/roscopeco/rattle), `rattle/compiler/backend/arm64`, commit
`da0d20e225849c26dda5ea91d905639adae91786`, under Apache-2.0. Many files under `over/` are changed copies of
Anthropic's originals, and keep their header.

| Folder | What it has |
| --- | --- |
| `model/` | What A64 instructions do. `tests/compare.py` compares it with this Mac |
| `theory/` | The model as a processor, and `arm64_follows` |
| `linking/` | `arm64_implements` |
| `loading/` | `linked_implements`, and `can_be_started` |
| `darwin/` | macOS in place of Linux, and `a_whole_program`: see [its README](darwin/README.md) |
| `witness/` | A program that meets the premises of `arm64_implements` |
| `performs/` | Ours: words for the instructions of the O3 passes, with their own [README](performs/README.md) |
| `over/` | Files that stand in for the compiler's at the same path, in a tree of links that `prove.py` makes. `over/absent` names files to leave out |

Our changes:

- `prove.py` and `check.sh` are ours, written after its `prove.py` and `layer.py`.
- `over/` has 117 files, and is meant to shrink. 30 of them are the older versions of link and object files that the compiler has newer ones of. Its optimizing generator, runtime gate, launcher and Mach-O
  writer aren't here.
- Our compiler has changed the linker, the object format, the baseline generator and the runtime for macOS. Those changes don't fit
  these proofs, so `over/` has the original's files in their place, and `absent` leaves out some of ours:
  - in `link`: `src/lib.rt`, `src/layout.rt`, `src/reach.rt`, `src/references.rt`, `lemmas/Owners.antt`,
    `lemmas/References.antt` and the `References.antt` of `proofs/Answers` and `proofs/Invariants`,
  - in `object`: `lemmas/Stubs.antt`, `specs/Lemmas.antt`, `proofs/Invariants.antt` and the `Stubs.antt` of
    `proofs/Answers` and `proofs/Invariants`,
  - in `codegen/baseline`: `proofs/Answers/Memory/Routines.antt` and `specs/Lib.antt`,
  - in `codegen/baseline/src`: `lib.rt`, `generic.rt`, `intrinsic.rt`, `prologue.rt`, `thunks.rt`,
    `call/results.rt`, `long/division.rt` and `statics/main_thunk.rt`,
  - in `runtime`: the lists `specs/Lib.antt`, `specs/Lemmas.antt`, `proofs/Answers.antt` and
    `proofs/Invariants.antt`, without our macOS runtime's proofs.

  So what is proved is the original's generator with roscopeco's changes, not the one our compiler uses.
  `division.rt` is adapted from compiler-builtins, whose license is in `third_party/compiler-builtins`.
- `#![targets]` in `theory` and in `over/`'s `lib.rt` files names both targets, as in the rest of our compiler.
- Some names in `witness/lemmas` are `pub` now, for `darwin/`.
- `darwin/` is ours. For its start code `model/` has one more instruction, `add_stack`: `ADD` of a constant where a
  register is SP. It is decoded only where nothing was before. `darwin/tests/run.py` compares it with this Mac.
- `over/` also has our files for O3's emission and what it needs of `x86/assembler/theory`.

## Checking it

    RATTLE=... ANTT=... compiler/backend/arm64/check.sh OUT

It first sees, in seconds, whether `over/` still fits the rest of the compiler, and names the files that don't.
It writes only in OUT, which needs 5 GB, and takes one core unless `THREADS` says more. It fails unless

- the six crates below pass `contracts` and `theorem`, with no axiom and no module marked unproved,
- each of 8 wrong encodings is refused, in the lemma about it, and a change to a comment is accepted,
- the model agrees with this Mac on 6,000 random instructions, 1,500 of them for the optimizer's code,
- this Mac disagrees with each of 6 wrong models.

With `--slow` it also puts those six errors in the model at once, and sees the proofs refuse each.

The logic is checked in three layers, as upstream has them, and a crate gets the lowest that its own `BUILD.bazel` allows (`layers.py`).
So an edit to `model/` doesn't change what the library's steps read. This matters only with a store of results, such as
[rattle-store](../../../tools/rattle-store/README.md).

- `JOBS` is how many steps run at once, and `THREADS` how many threads each has. Both are 1 unless set.
- `COPY_LAYERS=1` starts each layer from a copy of the checked one below, as upstream's build does. The trust in it rests on
  the lower layer being accepted by the same compiler from the same files, which the compiler checks by its list of hashes, and on
  AnTT's rules for reading checked files again.

**Before a push to `main` or a release, run it in a new OUT, without a store and without `COPY_LAYERS`.** Then each layer is
checked from nothing, and no result is reused.

A refusal shows that the proof depends on what was changed. It doesn't prove that the changed encoding is wrong.

## What is proved

- `arm64_follows`: the model follows every instruction of the small machine but `Syscall`, which the machine itself doesn't run.
- The assembler in `over/` writes exactly the words that its specification says.
- Atomic accesses are aligned. `Allows` in [`Follows.antt`](over/compiler/backend/x86/assembler/specs/Follows.antt) asks
  it of each, and the model runs none that isn't. A program's own come from the MIR's semantics, where an unaligned
  one faults, and the slots of tables from `is_cache_word`. The runtime's locks aren't covered, as `runtime/theory` isn't here.
- `arm64_implements`: in a program in memory that has what the generator's specification asks, laid out as
  `linking/specs` says, every function's code does what its MIR says.
- `linked_implements`: the same for a file from the linker, once it is loaded and started.
- `can_be_started`: for any loaded image, memory can be as `Started` asks.
- `add_checked_implements`: a program meets every premise of `arm64_implements`, so that theorem isn't empty. It
  has no foreign function.

## What is assumed

- **The model.** `model/` is trusted. The comparison with this Mac runs one thread, so it says
  nothing about the order of memory.
- **Memory order.** Plain LDUR and STUR stand for atomic accesses, and threads see each other's writes as on x86.
  ARM64 doesn't give that. Until LDAR and STLR take their place, nothing here holds for memory that threads share.
- **The loader** is the original's model of Linux on x86, with an ELF file.
- **The start code** has to fill in the constants' pointers and say where the tables go (`Started`). No code is
  shown to.
- Foreign functions have to come with a proof.
- The target in the MIR is still `x86_64`, as its layouts and rules for pointers are.

## What isn't shown

- **That `linked_implements` isn't empty.** No program is shown to meet `CanStart` or to give an `Image`. The witness has
  no start routine, which `CanStart` asks for.
- Anything about the whole process, and so about `main`'s contract. The result is about each function.
- The original's proofs about a process of x86's Linux: 14 modules of `codegen/common/linking` are left out
  (`WAITS` in `prove.py`), and nothing here uses them. `runtime/theory` isn't here at all.
- That other crates in `over/` pass `theorem`. `object`, `link`, `runtime`, the tables and the generator pass
  `contracts`, which checks their specifications and lemmas. Their code isn't proved here.
- The optimizing generator, and macOS's files and calls.
