# Mach-O files for arm64 macOS

`link_macho_object` writes a program's items as one relocatable object, laid out by the `link` crate.
`link_macho_executable` links Mach-O objects into a signed executable. The signature is that of
[`macho_image`](image/README.md), the crate that writes programs without native objects.

**This crate has no theorem yet**, and so no `theorem_test`:

- Neither the object nor the executable is proved to hold the program that `link` lays out.
- The whole crate is marked `#![never_panics]`, as `cli` is, which calls it. Until all of its functions are proved, a theorem
  of `cli` rests on that mark.
- Rattle has no bounds checks at run time, since the proofs replace them. So in the functions that `BUILD.bazel` lists, an index
  that is wrong for some file isn't a panic: it can read or write other memory. The tests below look for that only as far as
  it changes the output or crashes.
- `link` and `codegen` don't depend on this crate, so their theorems don't rest on it.

On the way there, `format`, `reader`, `exports` and `commons` are proved as a crate of their own: no file makes them panic,
overflow, or read or write outside their memory, and what `reader` accepts has its sections, relocations and names inside the
file. The functions of the other modules are proved too, but for `executable::write`, which calls most of them: what they
require holds in the linker only when it is proved as well. `BUILD.bazel` lists the functions that are left, and `check.py`
sees that the list is exact and that wrong variants are refused.

The tests are `tests/rattle-mac/macho_link.py`, which compares with Apple's `ld` and damages objects,
and calls the size check of `commons` by itself (a file that reaches it takes about 256 MB by estimate, and is not linked in any test),
calls the executable's symbol table with a limit of about 300 bytes in the place of 4 GiB (it is an argument, so the error comes
from the same code, and no test makes a table of 4 GiB),
and `tests/rattle-mac/self-link`.
