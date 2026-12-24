# M7.1 · Native encoder review

[Browse the inventory](INVENTORY.md) for every function in
[arm64/encode/src](../../../compiler/backend/arm64/encode/src).
Run `python3 -B check.py` here. Python 3.10+ suffices on macOS or Linux.

The checker scans all six Rattle modules, including private declarations.
Each qualified function must occur exactly once in [families.txt](families.txt).
A public `word` entry constructs an instruction, including aliases and
selectors that can return an optional word. Helpers include immediate and
field encoders and private functions shared by several public encoders.
The review groups are editorial. One function can select multiple opcodes,
widths or operand forms, and several functions can encode the same operation.

**No row certifies complete verification.** Evidence links point to related
models, tests or individual cases. Some models use the bootstrap encoder
or Apple assembly fixtures. They do not by themselves establish equivalence
with the native function. A dash means no evidence link was assigned.
There is no instruction coverage percentage. The inventory excludes code
outside this crate, including words emitted directly elsewhere.

## Maintenance

The scanner expects the crate's current top-level function syntax. It
rejects unfamiliar `fn` lines. It is a review gate, not a Rattle parser.
The checked-in report pins normalized source text by SHA-256 so a changed
opcode, new enum variant or comment also requires review. Five in-memory
mutations exercise missing entries, unsupported syntax, duplicates, broken
evidence links and a changed branch opcode.

After reviewing the source diff and updating classifications or links, run
`python3 -B check.py --refresh`, inspect the generated report diff and rerun
without the flag. CI should never refresh the report.

## What the generators write

`words.py` answers for the compiled code itself, which the review above doesn't. It takes objects for `aarch64-macos`:

    python3 -B words.py --all baseline@generated=baseline.o baseline@runtime=baseline.o
    python3 -B words.py --model ANTT
    python3 -B blocks.py quick.o
    python3 -B corpus.py COMPILER TREE OUT --baseline

It decodes each word, has `llvm-mc` assemble the text again, and tells tables and embedded distances from code. For each form it
gives the share of words and functions, the model's meaning, a decoding theorem, whether the proved encoder in `arm64/over` can
write that very word, and how many cases `arm64/prove.py` runs of it on this Mac. An object doesn't tell which encoder wrote it:
a word that the proved encoder could have written isn't proved when another wrote it. `covers.py` repeats the model's decoder
and `words_of` by hand. `--model` compares the first with the model in AnTT, and `encoding.py` the second with `Encoding.antt`. `every.rt` prints what `arm64/assembler`
writes for each kind of instruction. `corpus.py` builds the test programs. `blocks.py` counts the functions that what is
missing in O3's and Quick's proved encoders sends to the baseline.

## Is every word of a program proved?

    python3 -B program.py --words --compiler RATTLE --c shim.o --c threads.o PROGRAM
    python3 -B test_program.py PROGRAM shim.o threads.o

This is the check behind M7.1's box for the baseline. PROGRAM is what the compiler wrote, linked or not. The exit code is 0 only when each
word of its code is one of these:

- **data that is read to its end:** a recipe, padding, or a distance, which has to lead to an instruction of its function or to a symbol
- **a load of a pointer to a C function,** which `adapters` puts between fixed words of generated code. Its contract says that this is a `Word`
- **C's:** the same words as in an object given with `--c`, but for the fields that a linker fills in
- **from a source in the script's `SOURCES`:** an encoder with a theorem in this tree about its words
- **the start code of a file by `macho_image`:** word for word the list that its theorems are about

`--words` asks for what M7.1 is about: a proved decoding and a writer with a name. A linker's stub passes then, by the theorems about
its three words, and is printed as "linking, M7.5". Where a stub leads is linking, so without `--words` every stub is refused.

Anything else is listed by function and form, with exit code 1, so a new form can't slip in.

- **With `--words` it passes** for all 22 programs of `tests/rattle-mac/run.sh`, as the default compiler built them, with C's and Rust's objects
  given. Without it, it still refuses the linker's stubs. It says nothing about what the runtime's routines do, which is M7.6.
- A file by `macho_image` has no symbols, so nothing in it says whose its code is, and it fails for that.
- Words can't show which encoder wrote them. `--compiler` checks the compiler's hash against its build record, and that it lacks the
  unproved encoder's crate.
- A recipe has numbers that may have any value. A wrong word there passes, as 256 of 1,948 did.

`test_program.py` plants wrong words in a program and sees that they are found.

[REPORT.md](REPORT.md) has the result of 2026-12-23.
