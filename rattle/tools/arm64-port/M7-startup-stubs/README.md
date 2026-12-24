# Darwin startup imports on Apple Silicon

**Not checked today:** the proofs here import none of the C helper's, but M7-validate takes them only together with
[M7-startup-policy](../M7-startup-policy/), and clang's helper has another layout now.


```sh
ANTT=/path/to/antt nice -n 10 python3 -B check.py /path/to/entry --mutations
```

Use a retained baseline entry with the ObjectLayout and ObjectRecipes
profiles. After those two profiles are staged, `supports(binary)` selects
the 159-stub, 162-GOT-entry layout. `limitation(binary)` describes a skip.
`render(binary)` adds StartupBindings and StartupStubs. A match still
requires successful checking. The standalone script checks all
dependencies with one worker and no proof cache on the positive run.

## What is checked

The symbol names used to be external assumptions at calls in
StartupHelper, StartupPrefix and StartupPolicy. The optional result here
checks the helper PC from the same startup register state. It scans all
291 words covering Darwin start and its local complaint routine, identifies
all 28 direct calls and excludes ordinary BLR in that span. One BL reaches
the named local complaint routine. The other 27 reach 12 distinct
libSystem imports, including strlen, memcpy, mmap and write.

For each of those 27 sites AnTT checks the call instruction and target,
the executable bounds and alignment of its stub, and the fetched
ADRP X16, LDR X16 and BR X16 words. It computes the page-relative slot
address at every admitted slide. The checked GOT index determines a row
of the binding stream. The stream is re-encoded from **all** proposed
names and ObjectRecipes' decoded sites, including the extra DATA bind
before GOT index 9. The dylib command and ordinal identify libSystem.
The proof uses the instructions and bind stream directly. It does not
depend on indirect-symbol annotations from a disassembler.

`linked z m f fits small` uses an arbitrary resolver from import names
to 64-bit addresses. The resulting GOT reads equal the resolver's value
for the declared service, including after later binding writes. The
modeled rebases and binds preserve the settings and input bounds, and
every memory byte at or above the upper bound of file-backed DATA. A
saved stack slot needs to lie in that range to use this last result.

The address supplied by the system, its callability, interposition,
the behavior of libSystem, and execution of the loader and CPU remain
external assumptions. This is a translation check for the observed
helper profile, independent of whether a particular input visits a call.
A different SDK may need a different set of offsets and imports.

## Architectural register effects

With `--registers`, stage `render_registers()` after the two modules
above. The optional result `registers z m f fit small` starts each of
the 27 external calls with an arbitrary register bank. It applies the
actual BL and fetched stub words using the verified forms, ADRP page
arithmetic, a 64-bit load from the bound image and BR's register field.
At entry to the imported routine, PC and X16 equal the address supplied
by the resolver for the import. X30 is the address immediately after
the individual BL, with a successful shifted instruction fetch there.
SP (slot 31) and every other bank index except 16 and 30 are unchanged.
This is the transfer into the imported routine. Its actions, return and
callee-save compliance remain assumptions.

With `--mutations`, the signed image pages in a disposable project are
changed to corrupt the library path, import name, BL, ADRP, LDR and BR.
The register option also checks five incorrect transitions including
a truncated pointer load, a stack clobber and an off-by-one instruction
return address.
