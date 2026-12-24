# Mach-O files for arm64 macOS

`link_macho_object` writes a program's items as one relocatable object, laid out by the `link` crate.
`link_macho_executable` links Mach-O objects into a signed executable. The signature is that of
[`macho_image`](image/README.md), the crate that writes programs without native objects.

**Its theorem says that its functions meet their contracts.** Rattle has no bounds checks at run time, since the proofs replace
them. So for any input files, no function panics, overflows, or reads or writes outside its memory, and what `reader` accepts has its
sections, relocations and names inside the file. Nothing says that a function ends.

What it doesn't say:

- That the file holds the program: neither that the object holds what `link` lays out, nor that the executable holds its inputs. For
  the writer of [`macho_image`](image/README.md) that is proved, and this one is only compared with `ld`.
- That some refusals can't happen. Those that begin with `internal:` stand where the layout already sees to it, as far as we can tell,
  but no proof says so. The object writer's `misplaced` and "a GOT slot of a local is an import" are the same. No input is known
  that gives one, so no test does.

`check.py` proves the crate over the store of `../arm64/prove.py`, and sees that wrong variants of four of its modules are refused.

The tests are `tests/rattle-mac/macho_link.py`, which compares with Apple's `ld` and damages objects, and `tests/rattle-mac/self-link`.
Some limits take GiB of input to reach. `macho_link.py` tests these in a copy of the crate, where it calls the function by itself, gives
it a smaller limit or changes one constant: the size of the common symbols, the symbol table, the end of the file's other parts, and
the number of stubs and GOT slots. These have no test:

- the object writer's limits, 4 GiB of names and 1 TiB in one part,
- the end of the signature at 4 GiB, which comes after the same check of all that is before it.
