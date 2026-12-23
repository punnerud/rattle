# Programs of 2 GiB or more on macOS

macOS starts no program that takes 2 GiB or more of memory, so the link refuses one with its size and the limit.
From 2.04 GB it warns, since starting then depends on where macOS happens to load the program.
[large-memory.sh](large-memory.sh) tests both. Upstream's `config:large_code` (a 6 GB object) and
`config:large_data` (over 8 GB of statics) are left out on macOS for this reason.

## What was measured

On an M3 Pro with macOS 26.7.2 and Apple's `ld` 27106.1, in December 2026. The programs are C, so none of this is
specific to Rattle. [start.sh](large-programs/start.sh) and [link.sh](large-programs/link.sh) measure it again.

A program with one array of zeros, at the usual load address:

| Bytes | Started |
|---|---|
| 1.95, 2.00 and 2.04 GB | 40 of 40 each |
| 2.06 GB | 39 of 40 |
| 2.08 GB | 21 of 40 |
| 2.10 GB | 27 of 40 |
| 2.13 GB | 6 of 40 |
| 2.14 GB (10 MB below 2 GiB) and 2.2 GB | 0 of 3 each |

The program loads at 4 GiB plus a random distance of up to about 80 MB. The system's shared libraries are at 6 GiB in
every process. A program that covers that place ends in `dyld` with "syscall to map cache into shared region failed".

- **A higher load address helps.** With the segments moved to 16 GiB, programs of 3, 3.9 and 6 GiB started 3 of 3
  times. At 64 GiB they were killed. Apple's `ld` ignores `-image_base` for such a program and caps `-pagezero_size` at
  4 GiB, so only our own linker could do it.
- **Splitting the output into smaller objects isn't enough,** since the program's total is what counts.
- A dylib with 3 GiB of zeros loads, and `calloc` of 8 GiB works.

Apple's `ld` with objects of data that is in the file:

| Input | Result |
|---|---|
| Objects below 2 GiB, 3 or 3.9 GiB together | `ld` crashes (a trap) |
| Objects below 2 GiB, 4.5 GiB together | refused: a section's file end goes past its segment's |
| One object with a relocation above 2 GiB | refused: it reads `r_address`, 32 bits with a sign, as another kind |

The format has limits of its own. A relocation's place in its section has to be below 2 GiB, and the offsets of
sections, symbols and the signature in the file have to be below 4 GiB. An `adrp` reaches 4 GiB each way.

## If larger programs are wanted

Not planned now. In this order, each step is useful without the next:

1. **A higher load address in `--self-link`**, for programs up to 4 GiB of memory. The proofs about loading assume where
   a program loads, so they change with it.
2. **Several sections for code and for data**, each below 2 GiB, for objects with more code or data than one
   section's relocations reach.
3. **Dylibs**, for a program whose file would reach 4 GiB, such as `large_code`.
