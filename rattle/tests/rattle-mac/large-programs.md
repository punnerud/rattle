# Programs of 2 GiB or more on macOS

macOS starts no program that takes 2 GiB or more of memory, so the link refuses one with its size and the limit.
From 2.04 GB it warns, since starting then depends on where macOS happens to load the program.
[large-memory.sh](large-memory.sh) tests both. A Rattle program's memory includes its `--table-space`, which is 256 MiB
unless it is set, so its statics have to stay below about 1.88 GB. Upstream's `config:large_code` and
`config:large_data` (over 8 GB of statics) are left out on macOS for this reason.

`config:large_code` passes only if its code takes 2 GiB or more, and the link counts code and statics together. So it can
only end in a refusal here. The development build was seen to: its link refused the 6 GB object, since a section would
reach 2 GiB. The baseline's refusal wasn't seen. On 24 December 2026 its compile was ended after 2 hours and 14 minutes on
a busy M3 Pro, 88 minutes of them on the processor, and it had written no object. An older compiler did write one, but
couldn't read it back. `large-memory.sh` shows the refusal of 2 GiB with a program whose statics are too large, both with
`ld` and with `--self-link`.

## What was measured

On an M3 Pro with macOS 26.7.2 and Apple's `ld` 27106.1, in December 2026. The programs are C, so none of this is
specific to Rattle. [start.sh](large-programs/start.sh) and [link.sh](large-programs/link.sh) measure it again.

A program with one array of zeros, at the usual load address, started 40 times in each of two runs:

| Bytes | First run | Second run |
|---|---|---|
| 1.95, 2.00 and 2.04 GB | 40 each | 40 each |
| 2.06 GB | 39 | 40 |
| 2.08 GB | 21 | 24 |
| 2.10 GB | 27 | 25 |
| 2.13 GB | 6 | 13 |
| 2.2 GB | 0 of 3 | 0 |

The program loads at 4 GiB plus a random distance of up to about 80 MB. The system's shared libraries are at 6 GiB in
every process. A program that covers that place ends in `dyld` with "syscall to map cache into shared region failed".

- **A higher load address helps.** With the segments moved to 16 GiB, programs of 3, 3.9 and 6 GiB started 40 of
  40 times. At 64 GiB none started, not even a small one. Apple's `ld` ignores `-image_base` for such a program and caps `-pagezero_size` at
  4 GiB, so only our own linker could do it.
- **Splitting the output into smaller objects isn't enough,** since the program's total is what counts.
- A dylib with 3 GiB of zeros loads, and `calloc` of 8 GiB works.

Apple's `ld` with objects of data that is in the file:

| Input | Result |
|---|---|
| 1,073,725,440 bytes (65,535 pages of 16 KiB) of data with a pointer in it | links and runs |
| 16 bytes more | `ld` crashes (a trap) |
| 1,900,000,000 bytes without a pointer, or with one and `-no_fixup_chains` | links and runs |
| 4.5 GiB in three | refused: a section's file end goes past its segment's |
| One object with a relocation above 2 GiB | refused: it reads `r_address`, 32 bits with a sign, as another kind |

The crash is in `ld`'s writer of chained fixups, its format for the pointers that `dyld` adjusts. The format counts the
pages of a segment in 16 bits, so 65,535 pages of 16 KiB is all that it can describe. The older format, which
`-no_fixup_chains` asks for, has no such limit, and our own linker uses it too. So above 1,000,000,000 bytes of input
`build.sh`, `library.sh`, Quick and `rattle-build` give `ld` that option, and `build.sh` says so. C and Rust crates,
native libraries and unwinding work as before. Programs below that are linked as they always were. `ld`'s manual
doesn't mention the option, so a later `ld` may drop it. [large-link.sh](../../tools/rattle-mac/large-link.sh) tries it on
a small program first. If `ld` refuses it, `build.sh` links with our own linker, unless the program has Rust, which
needs `ld` for its unwind tables and native libraries. Rust, Quick, `-O3`, dylibs and Cargo then stop with a message.

`-O3` is slow with much data: a program with 26 MB of it took 142 seconds to build and one with 256 MB 493 seconds, on
a busy Mac. In a profile with 256 MB, `mir2ll.py` took 197 seconds and 6.7 GB of memory, and
clang 9 seconds: the translator handles data a byte at a time and writes about 6 bytes of LLVM text for each. It hasn't been tested with
more than 256 MB, so its link with the option hasn't either.

The option doesn't change the minimum version in the load commands, and for macOS 11 `ld` chooses the older format
itself. With it, `dyld` adjusts every pointer before the program starts: about 3 ms more for each million pointers.

`rattle link` can't know who links the object that it writes, so there it is a warning.
[large-data.sh](large-data.sh) tests both sides of the limit, C and Rust crates, `--self-link` and the largest sizes.

The format has limits of its own. A relocation's place in its section has to be below 2 GiB, and the offsets of
sections, symbols and the signature in the file have to be below 4 GiB. An `adrp` reaches 4 GiB each way.

## If larger programs are wanted

Not planned before M7 is done. What follows is a design. Nothing in it is built or measured, except that a dylib with
3 GiB of zeros loads.

### First choice: several files

The program is split into files of less than 2 GiB each, and a reference from one to another is a file number and a
byte offset.

- **Within a file**, code uses distances, as today.
- **Across files**, a small table holds the address where each file was loaded, and is filled in at start. A reference is
  then one load and an add. Nothing is looked up by name, as all the files are built together.
- **A hash of each file**, checked at start, keeps an old file from being mixed with a new one.

It can come in two steps:

1. Large read-only data in a file of its own, which is mapped at start.
2. Code in several dylibs, with functions that call each other kept in the same one.

It needs:

- one runtime that all the files share. Today two Rattle dylibs in a process have one each;
- a signature on every file;
- a proof about loading that covers several images.

It also suits hot swap, where one file is replaced, and reuse, since a file that hasn't changed isn't linked again.

### Otherwise: one larger file

The original has no such limit on x86: from 2 GiB it lays the program out again with stubs, up to about 5.3 TiB. The
shortest way to almost 4 GiB here may be the two steps below with the code placed between two halves of the data, since
an instruction in the ARM64 encoder that the proofs use reaches 2 GiB each way.

1. **A higher load address in `--self-link`**, for programs up to 4 GiB of memory. The proofs about loading assume where
   a program loads, so they change with it.
2. **Several sections for code and for data**, each below 2 GiB, for objects with more code or data than one
   section's relocations reach.

A program whose file would reach 4 GiB, such as `large_code`, needs several files in any case.
