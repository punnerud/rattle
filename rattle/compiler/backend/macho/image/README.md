# Executables for arm64 macOS, with a proof

`write` makes a signed executable of a program that `link` lays out, with no other tool. The program has no native
objects. It reaches libSystem by a table of pointers, which `dyld` fills in when the program starts.

## What is proved

`write` ensures `IsLinked objects names file` of every file that it returns (`specs/Image.antt`):

- `link`'s layout of the objects has pages of 16 KiB, and no item is aligned to more than that.
- `body` holds each section as that layout has it, and the plan's sizes and entry point are the layout's.
- Each ARM64 branch reaches its target in that layout, and `write` refuses a program with one that doesn't (`can_join`).
- `IsWritten plan body file` (`specs/Writing.antt`): the headers, which ask for a stack of 16 MiB, the body, the table and the names are at their
  places in the file, byte for byte.

[`arm64/darwin`](../../arm64/darwin/README.md) proves the other half: what the model of macOS reads from such a file. For two
programs it goes on to the end of the process: `a_whole_program` and `sum_ends_with_55` are about every file that
`write` makes of them.

The whole crate is also proved not to panic, the signature's code included.

## What isn't

- **That the signature is right.** `write` makes it as long as the plan says and puts it after all the other bytes, so
  it can't change them. macOS refuses to start a file with a wrong one. It can't make the program do something else.
  `arm64/darwin/tests/programs.py` checks it with `codesign` and by running the files.
- **Which programs are refused.** `write` may give an error for a program that would fit. `Error` lists the reasons.
- That `cli` uses this. It still links every program with [`macho`](../README.md), which is proved not to panic or reach outside its memory,
  but not that its file holds the program.

## What ordinary programs still need

A program built by `cli` can't take this path yet. These are missing:

| Missing | Why |
|---|---|
| The runtime's calls of libSystem | [`arm64/darwin`](../../arm64/darwin/README.md) has proved routines for `read`, `write`, `exit_group`, pages, waiting and threads. The runtime that ships still makes these calls through its own C code, and other calls have no routine. |
| Thread locals | The start code gives `main` one page for them and doesn't fill it. |
| C and Rust objects | The compiler's own Rust half and every `extern` library are Mach-O objects. Reading and relocating those is `macho`'s work. |
| Symbols and unwind tables | Debuggers and profilers want names. The file has none. |
| Constants that are read-only | Constants with pointers lie among the variables and stay writable. An `mprotect` after the start code's loop would change that. |

## Origins

`commands.rt` is adapted from `macho.rt` in roscopeco/rattle at da0d20e22, by way of `specs/Writing.antt`. The changes are
in both files' headers. The layout, the body and their proofs are upstream's `link`.
