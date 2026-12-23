# Mach-O files for arm64 macOS

`link_macho_object` writes a program's items as one relocatable object, laid out by the `link` crate.
`link_macho_executable` links Mach-O objects into a signed executable. The signature is that of
[`macho_image`](image/README.md), the crate that writes programs without native objects.

**Nothing in this crate is proved.** It has no theorem, no contracts and no `theorem_test`:

- Neither the object nor the executable is proved to hold the program that `link` lays out.
- The two public functions and `MachImport::text` are marked `#[never_panics]`, since `cli` calls them and makes that claim
  for all of its functions. Until that is proved, a theorem of `cli` rests on it. The other functions
  here make no claim.
- `link` and `codegen` don't depend on this crate, so their theorems don't rest on it.

The tests are `tests/rattle-mac/macho_link.py`, which compares with Apple's `ld` and damages objects,
and `tests/rattle-mac/self-link`.
