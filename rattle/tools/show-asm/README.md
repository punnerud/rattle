# Show a function's assembly

**A viewing aid. Nothing here is checked, and no part of [M7](../../docs/STATUS.md).** It changes no byte that the compiler writes.

It prints, for one function, its source, its MIR and the ARM64 instructions it became. You need an Apple Silicon Mac with
Xcode's Command Line Tools (`otool`, Python), Homebrew's Bash and a native `rattle`.

```sh
python3 show.py app.rt total            # a source file
python3 show.py app.crates shop::total  # a program of several crates
python3 show.py ./app total             # a built program: assembly only
python3 show.py ./app total --source app.crates
```

`--compiler` or `RATTLE_BIN` names the compiler, `--generator` is `baseline` (the default), `quick` or `o3`, and `--work` says
where builds are kept (else under `~/Library/Caches/rattle-mac/show-asm`, or `RATTLE_STORE`). The first build takes some
minutes, since it includes the standard library. `quick` and `o3` need a compiler that can build them.

## What is tied to what

**The three parts are separate.** A row of the source column does not pair with the instruction beside it, and the MIR isn't
tied to either. The compiler records no map from instructions to MIR statements or source lines.

- **A note after `;` about a source line** is the one tie that there is. The code of some calls holds a source position as a
  number (`#[track_caller]` and `Location::caller()`). The note says that a number in the code reads as a position inside this
  function. It's a reading of the bytes, so it can be wrong. Most functions have none.
- **`call` notes and the list of calls** come from the branch instructions. Indirect calls aren't named.
- **The definition** is found by scanning the source text. If it finds none, or two, no source is shown.
- **The MIR** is decoded from the file that `rattle mir` writes. If the decoder doesn't end exactly where the item ends, it says
  so and prints nothing. Types, tables and type constructors aren't functions, and have no MIR here.
- **Under Quick and O3** the output says `NOT MAPPED`. The MIR shown is what they started from.
- **A built program** gets source and MIR only if a new baseline build of `--source` has the same instructions for this
  function. Otherwise only assembly is shown. A stripped program is refused.
- A function that was inlined, or that nothing calls, isn't in the program.

## Tests

`python3 test.py` builds a few small programs, and compares the printed addresses and instruction names with `lldb`'s
disassembly. It takes some minutes the first time. `RATTLE_BIN` chooses the compiler.
