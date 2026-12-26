# A proved ARM64 baseline

The compiler for the Mac ([build-native.sh](../../../tools/release/build-native.sh)) has the encoder in `over/`, so its programs have the
proved generator and encoder. The older encoder, `assembler/` and `encode/`, isn't proved. Only builds with one of the experimental
options (`--quick-arm64`, `--m6-...` or `--compact`) have it, and it goes away when they no longer need it. **Releases up to
2026-12-22b were built with the older one.** What nothing here covers in a program from the new compiler:

- what its start code and the runtime's other routines do. That their words are the intended instructions is proved
  ([`runtime_words/`](runtime_words)). The start calls no C of ours: the runtime writes it
  ([`begin.rt`](../runtime/src/macos_arm64/begin.rt)) and it calls libSystem itself. The exception is a compiler with the
  older encoder (`--compact`, `--quick-arm64` and the `--m6-...` options), whose programs start in `threads.c`,
  `RATTLE_STACK_BYTES` sets the main stack's size, as a number of bytes in decimal digits up to 2^40; anything else
  ends the program with a message.
  Three kinds of program still link `threads.c`: one that uses std, whose calls of libSystem make it a program that
  calls C (until those calls are rows of our table), one that C calls, and one built with the older encoder. For now a
  build without a proof links it too, for the report that such a build writes.
  Open: no contract says that the object's imports list each foreign name that the start's words refer to, and no
  other for the start. A wrong name there is found by the link, or not at all if another function has that name.
- what the adapters for calls to and from C do, and the runtime's C code: `shim.c` and `threads.c`,
- Apple's linker and the stubs that it adds,
- `with_hosted_macos_runtime` in `codegen`, which adds the runtime to a Mac program that calls C. The rest of `codegen` is proved.

The original proves its baseline generator over a [small machine](../x86/assembler/specs/Machine.antt), for any
processor that [follows](../x86/assembler/specs/Follows.antt) it. Here each instruction of that machine is a few
words of A64, and AnTT checks that an ARM64 processor follows them.

**The baseline generator is proved for ARM64 down to the words that the proved encoder writes**: its functions write
the code that its specification asks for, and such code does on ARM64 what its MIR says. The
functions of `runtime` and of the tables also write what their specifications ask for.

`codegen`, which puts whole programs together, is accepted too: once the file is loaded and started, each function's code does what
its MIR says, in an image of less than 2 GiB. That is the file of the linker for Linux, and it says nothing about the process.

**This isn't a proof of a finished program yet**: what the runtime's routines do isn't shown, nor that `--compact`, or O3 without
`--proved-quick`, writes what its MIR says, nor how [Quick's functions become a program](#what-quick-leaves-out). Those two use the
older encoder. With it the generator also takes other paths in a few places (`WRITES_A64`), and no proof here covers those. [What isn't shown](#what-isnt-shown) has the rest.

## Where it is from

Copied from [roscopeco/rattle](https://github.com/roscopeco/rattle), `rattle/compiler/backend/arm64`, commit
`da0d20e225849c26dda5ea91d905639adae91786`, under Apache-2.0. Many files under `over/` are changed copies of
Anthropic's originals, and keep their header.

| Folder | What it has |
| --- | --- |
| `model/` | What A64 instructions do. `tests/compare.py` compares it with this Mac |
| `decoding/` | What the assembler's words decode to |
| `processor/` | The model as a processor of the original's, and how it takes a step |
| `theory/` | `arm64_follows`: that processor follows the small machine |
| `loading/` | A linked file, once loaded, is laid out as the original's `runtime/theory` and `codegen/common/linking` ask, of which [a part](#what-is-left-out) is checked here. `can_be_started` |
| `darwin/` | macOS in place of Linux, and `a_whole_program`: see [its README](darwin/README.md) |
| `order/` | The order in which threads see each other's stores, and that they see the fixed words of a table: see [its README](order/README.md) |
| `witness/` | The parts of a small program, which `darwin/` makes a file and a process of |
| `performs/` | Ours: words for the instructions of the O3 passes, with their own [README](performs/README.md) |
| `theorems/` | `arm64_implements` and `linked_implements`: all of the above, with `arm64_follows`. `darwin/` has `add_checked_implements`, which shows that the first isn't empty |
| `over/` | Files that stand in for the compiler's at the same path, in a tree of links that `prove.py` makes. `over/absent` names files to leave out |

Our changes:

- `prove.py` and `check.sh` are ours, written after its `prove.py` and `layer.py`.
- `over/` has 30 files, and is meant to shrink. None of them is from `link`, `object` or `runtime` any more: those are our
  compiler's own ([what that changed](#what-the-older-linker-files-promised)). The original port's optimizing generator, runtime
  gate, launcher and Mach-O writer aren't here.
- `runtime` is one crate for both. What differs is in the assembler's `specs/Targets.antt`: the bytes of its trap, and
  `size_scale`, which bounds on the size of code are multiplied by. It is 1 for x86, and 4 here, as an instruction takes
  at most 15 bytes there and 60 here. So a program can have 2^21 static tables here, and 2^23 on x86.

  The generator and the encoder are the ones in our compiler (see [below](#what-isnt-shown) for what has another encoder).
- `#![targets]` in `theory` and in `over/`'s `lib.rt` files names both targets, as in the rest of our compiler.
- Some names in `witness/lemmas` are `pub` now, for `darwin/`.
- `darwin/` is ours. For its start code `model/` has one more instruction, `add_stack`: `ADD` of a constant where a
  register is SP. It is decoded only where nothing was before. `darwin/tests/run.py` compares it with this Mac.
- `over/` also has our files for O3's emission and what it needs of `x86/assembler/theory`.
- `order/` is ours too, and `arm64_implements` doesn't use it yet.

## Checking it

    RATTLE=... ANTT=... compiler/backend/arm64/check.sh OUT

It first sees, in seconds, whether `over/` still fits the rest of the compiler, and names the files that don't.
It writes only in OUT, which needs 5 GB, and takes one core unless `THREADS` says more. It fails unless

- the crates that `prove.py` lists pass `contracts` and `theorem`, with no axiom and no module marked unproved. Three of them
  pass [without some of their modules](#what-is-left-out),
- each of those theorems then passes `typing`: its MIR has the types that it says, and its statics and thread locals start as
  described. `theorem` only assumes this, and a crate that isn't a program gets no verdict that would check it,
- the modules left out are those in `left_out.tsv`,
- the library's crates have their theorems accepted for `x86_64-linux` and for `aarch64-macos`, as `rattle-prove` checks them
  for a program on each,
- `targets.tsv` names every crate with a theorem that depends on the target, by `cfg`, `#![targets]` or its specs,
- those that they use pass `contracts`, and nothing in `over/` or `arm64/` reaches one that isn't listed,
- each of 3 wrong words is refused in the lemma about it, and a change to a comment is accepted,
- each of 8 wrong limits between two forms of a constant or a sum is refused: 6 since the register would hold another number, and 2 since 4096
  doesn't fit in twelve bits,
- each of 2 wrong functions of the assembler's writer, and of 3 of `codegen`, is refused at its contract,
- each of 17 wrong variants with a proof of their own is refused, at the claim or contract that they break. For 4 of them that says only that the
  model has no instruction for the word,
- 3 more refusals say only that a premise is used, not that anything is wrong: that the image is at most 2 GiB, that the program is closed, and
  that a register holds a word,
- a plain load or store in the place of an atomic one, and a missing or misplaced barrier after a `CASAL`, are refused, since the processor's model
  asks for the right word there. What the order means to other threads is `order/`'s part,
- a stub for an ARM64 reference is refused, and so is a reference whose field may get one,
- the variants that came after that run are in `variants.py` and [`darwin/tests/wrong.py`](darwin/tests/wrong.py), and have no count here before
  they have run and their texts are read: among them those about a branch that is too far,
- a thread local whose description has the wrong first value is refused by `typing`, after `theorem` has accepted it,
- a word of no form, and routines that aren't made of words, are refused in the function that makes them,
- code of one byte is refused where the assembler makes it (see [whole words](#what-the-older-linker-files-promised)),
- each of 183 wrong variants of `order/` is refused, and its litmus tests see no surprise on this Mac,
- the model agrees with this Mac on 13,500 random instructions, 9,000 of them for the optimizer's code,
- this Mac disagrees with each of 27 wrong models. 21 of them are errors in forms that no proof here uses yet.

With `--slow` it also puts the other six errors in the model at once, and sees the proofs refuse each.

The wrong variants here were last run at `4ce453ddd` on 24 December 2026, one at a time and with stored results for what they didn't change, and not by
one run of `prove.py`. `refused.py` can't tell when a refusal only says that a premise is used, so Claude, which also wrote these proofs, read each
text and judged it. Of 40 refusals 37 show that the change is wrong, and 3 that a premise is used. The wrong models, and the variants of the
routines and threads on macOS, aren't among the 40.

Quick has a check of its own, which `check.sh` doesn't run: `quick/prove.py OUT`, with the same settings. It takes about two hours on an
Apple M1, for the contracts of 96 crates, and theorem and typing of 41. With `--wrong` it also tries wrong variants. In the
[run on GitHub](../../../docs/STATUS.md) 35 were refused, but 13 of those refusals show nothing. The 13 have been rewritten since, and a later
run refused all 42 on the list at that time, and all count. The list has 43 now, and [GitHub refused them all](https://github.com/punnerud/rattle-mpe/actions/runs/51739668030) in one run.

### What is left out

`accepted` says nothing about a module that the compiler isn't given. `prove.py` and `quick.py` therefore name each one, with
the crates that it needs and that aren't here, and say `accepted in part: N of M modules of` its crate. They read this from
what they give the compiler (`parts.py`), so it doesn't matter why a module is missing. A run fails if the list isn't
`left_out.tsv`'s, which has every module.

| Crate | Checked | Left out | Why |
| --- | --- | --- | --- |
| `refinement/linux` (`linux`) | 36 of 149 modules, and only `contracts` | All about an x86 process: 97 of the 113 are in `lemmas/Follows/` | They need `x86_processor` |
| `runtime/theory` (`runtime_theory`) | 42 of 72 modules | What Linux's routines and start do on x86: `Built`, `Linux`, `Asking`, `Bridge`, `Claiming`, `Locking`, `File`, `FirstMemory` and `OnLinux` of `Memory/`, `Messages`, `Prepare`, `Report`, `Routines` with `Calling` and `Regions`, `Simple`, `Slots`, `Spawn`, `Startup`, `Theorem`, `Threads`, `Vdso/` | They need `x86_processor` or `assembler_theory`, or `lemmas/Bridge`, which `over/`'s `Follows` doesn't fit |
| `codegen/common/linking` (`x64_linking`) | 27 of 29 modules | `lemmas/Theorem` and `lemmas/Stubs` | The theorem about x86's Linux, and an x86 stub |
| `x86/assembler` (`assembler`) | 31 of 32 modules | `lemmas/Stubs`: code that was given the linker's stubs does what it did before | Not used by the port: see below |
| `codegen` | 138 of 139 modules | `specs/Lemmas/AnyClaim`: a claim that is verified of a program's MIR also holds of the built file | Not used by the port: see below. So it is not shown for ARM64 |

Twelve crates in `statements.tsv` have only lemmas and no function: `arm64_darwin`, `arm64_decoding`, `arm64_loading`, `arm64_processor`,
`arm64_theorems`, `arm64_theory`, `arm64_witness`, `o3_interface`, `runtime_theory`, `table_linking`, `x64_linking` and `x64_refinement`.
Their row `Rattle-CRATE-crate-link.theorem`, that all functions meet their contracts, says nothing by itself. AnTT checks their lemmas. What
those show for a program is in the theorems that use them, as `linked_image` uses `runtime_theory`'s.

The original leaves out neither of the table's last two, as both hold for x86-64. Here both are in `over/absent`:

- **`Stubs`.** Only `x64_linking`'s `Stubs` uses it, which is left out as well. `link` gives stubs only in an image of 2 GiB or
  more. The link for macOS never does, and refuses a program of that size. No theorem here rests on it: `HasCodeOf` is about images of at most
  `MAX_OFFSET`, and `Reaches` in `over/` holds of no reference that has a stub, neither a `NearWord` nor a call's `Branch26`.
- **`AnyClaim`.** Nothing uses it. It widens the original's `meets`, which says that a claim verified of a program's MIR holds of the
  process that runs the file. `IsBuiltFrom` in `over/` has no `meets`, only what each function's code does, so there is nothing to widen.
  That is no missing step in a theorem that is stated here. What is missing is the statement about a whole process on ARM64, which is part of M7.6.

Only the x86 build checks these. So after an edit to one of them, an ARM64 run that ends well says nothing of it. All
modules of the other crates in `THEOREMS` are checked. Of the crates that only pass `contracts`, the modules in `proofs/` aren't read, except `Impls`.

### What Quick leaves out

`quick/prove.py` has a longer list, `quick/left_out.tsv`. No module that it checks names one of these.

| Left out | What ARM64 has instead | Does what Quick ships rest on it? |
| --- | --- | --- |
| `flat`: `Forms/Constants`, `Forms/Floats`, `Forms/Words`, `Heads`, about x86's bytes for a form | `arm64_performs`, `Forms/Rights` and `Forms/Vectors` in `over/` | No |
| `flat`: the answers `AddressOf`, `CallSymbol`, `JumpToSymbol`, `Shift`, `Shuffle`, `Signs`, `Spread` | Answers for the same functions, in `Encode/Control` and `Encode/Vectors` in `over/`. `read_back` isn't in ARM64's encoder | No |
| `flat_emission`: `Forms`, `Forms/Decoding`, `Forms/Near`, `Forms/Rows`, `Spreading` | `Encoding/` and `Own` in `over/`. Code doesn't read its own constants here | No |
| `o3_bytes`: `Items`, `Loading`, `Offsets`, `Ordinary`, `Patched`, `Stubs`, `Unpatched`, `Waiting`, about O3's lines in x86's bytes | Quick has its own lines, and uses only `o3_bytes`' statements about one instruction | No |
| `assembler`: `Stubs`. `assembler_theory`: `Chip` (twice), `Executes`, `Text`, about x86's processor and linker stubs | `arm64_theory`, `arm64_performs`. A `NearWord` can't get a stub | No |
| `linux` and `runtime_theory`: the modules in the first table | What that table says | **Yes, for the whole program** |
| `x64_linking`: the 2 modules above | The other 27, `arm64_loading` and `arm64_theorems`, about each function of a program that `codegen` links | **Yes, for the whole program** |
| `codegen`: `AnyClaim` | Nothing | **Yes, for the whole program** |
| `folded`: `Crates`, `Theorem`, that a build of the program with loads of constant statics folded is a build of the original | Nothing. That the pass folds only what it may is proved | **Yes, for the whole program** |

So each function that Quick compiles has a proof down to its words. Three crates then make a program of them: `specializing`, which also
picks the baseline where Quick gives up, `specialized` and `backend`. `prove.py` doesn't check these for ARM64, as their statements are
about a process of x86's Linux and use the last three rows. What isn't shown here is therefore that they join the right functions, that
the passes before Quick keep a program's meaning as a whole, and that statics and thread locals start with MIR's values in the finished file.

The theorems of `flat_ir`, `static_loads`, `mir_library`, `specializer` and `flat` also have premises about hidden fields of library types. A
program's verdict supplies such premises. There is none for the compiler on ARM64, so here they are assumed.

### What O3 leaves out

`performs/prove.py` leaves out 13 modules, those in `performs/left_out.tsv`. All are about x86's bytes, x86's processor or a linker stub in
x86 code. None is a proof that is missing, and no module that it checks names one of them, as the compiler would then refuse that module.

| Left out | What it says of x86-64 | What ARM64 has instead | Does a word that O3 writes rest on it? |
| --- | --- | --- | --- |
| `o3_bytes`: `Items` | The processor does what a line says, at the line's bytes | `Theorem` in `over/`, line by line, with `Single`, `Atomic`, `Pushing`, `Near` and `Tables` | No |
| `Ordinary` | Each instruction of x86-64-v3 is one that the processor's rule covers | `arm64_performs`: what has words does what they say, and the rest is refused | No |
| `Offsets`, `Waiting` | Where lines lie, and that a line which waits for a distance ends with it | `Theorem` and `Kept`. The distance is in the last word | No |
| `Loading`, `Unpatched` | The image has the linked bytes, and a line that waits for nothing stays as it was | `Linking` (`keeps_byte`) and `Theorem` (`stays_written`) | No |
| `Patched` | A line that waits gets the distance to its symbol, or to its stub | `Linking` (`fills`) and `Naming` | No |
| `Stubs` | What the processor does at a stub | `Linking` (`no_stub`): there is none on the way | No |
| `assembler`: `Stubs` | Code that was given stubs does what it did before | The same: O3's references all have the field `NearWord`, for which `suits_stub` is false | No |
| `assembler_theory`: `Chip` (the statement and the lemma), `Executes`, `Text` | x86-64 is a `Chip` that does what the assembler's instructions say | `arm64_theory`, for the chip and the baseline's instructions, and `arm64_performs`, for O3's | No |

Two wrong variants of `performs/prove.py` give a reference a field that may get a stub, and allow the stub in the proof. Both are refused.
`x64_linking` isn't among O3's crates. What the table above says of whole programs holds for a program compiled with O3 too.

### Where code comes from

The proofs about words hold for what the encoder and `runtime/words` give. That nothing else writes a word rests on four things:

- **Types.** `assembler` takes only instructions, symbols, labels and finished code, as in the original. What isn't the encoder's, in the
  macOS runtime and in the adapters, is made of `runtime_words::Word`. Its field is private, so no other crate can make one from a number.
- **Theorems about finished routines.** Every `Word` is one of 33 forms, with registers, numbers and distances that its fields have room for
  (`IsWord`), and `arm64_runtime_words` proves that the model decodes each, or that it ends the process. `macos_arm64::object` promises that
  each of its definitions has no code, or is made of such words, or is the start: words, the encoder's tables and call of `main`, and words
  (`IsMade`). The routines that `hosted` takes from there, and the adapters' stubs, promise the same of their code. `prove.py` makes five wrong
  routines, and each has to be refused in the function where it gets in. No theorem says it of `hosted`'s whole list of definitions,
  whose other routines are the encoder's. None of this says what a routine does.
- **A check of the source, which proves nothing.** `object::Code::new` and `Code::checked` take any bytes, as in the original. `raw_code.py`
  finds each use of them in `runtime`, `hosted`, `adapters`, `tables` and `codegen`. A run fails if one isn't in `raw_code.tsv`, with its reason.
  `test_raw_code.py` shows that a new use fails.
- **A check of finished programs, which proves nothing either.** `program.py` in [M7-inventory](../../../tools/arm64-port/M7-inventory/README.md)
  looks at every word of a program.

The logic is checked in upstream's three layers and a fourth with our ARM64 model, and a crate gets the lowest that its `BUILD.bazel` and the crates it uses allow (`layers.py`).
So an edit to `model/` doesn't change what the library's steps read. This matters only with a store of results, such as
[rattle-store](../../../tools/rattle-store/README.md).

- `JOBS` is how many steps run at once, and `THREADS` how many threads each has. Both are 1 unless set.
- `COPY_LAYERS=1` starts each layer from a copy of the checked one below, as upstream's build does. The trust in it rests on
  the lower layer being accepted by the same compiler from the same files, which the compiler checks by its list of hashes, and on
  AnTT's rules for reading checked files again.

`python3 quick.py OUT [CRATE or THEOREM...]` is for daily work. It takes the same settings, with 2 `THREADS` unless set, and a store in `RATTLE_STORE`
(`OUT/store` unless set), and runs only the steps for which the store has no result. It tries no wrong variant and trusts
the store, so it is no full check: it ends with 10 when all that was asked for is accepted, never with 0. A refusal gives 1,
and a fault of the store 2. Each theorem needs a `typing` result too, also one from the store: that is kept by the theorem's own hash.

`RATTLE` may also be `rattle-store.py`, with the compiler in `RATTLE_REAL`: the key has that compiler.

**Before a push to `main` or a release, run it in a new OUT, without a store and without `COPY_LAYERS`.** Then each layer is
checked from nothing, and no result is reused.

**For a release, then let AnTT's checker with no elaborator check the terms again**, from the logic up:

    (cd ../../../../antt && cargo build --release -p antt-core)
    ANTT_CORE=.../antt-core python3 recheck.py OUT --wrong
    ANTT_CORE=.../antt-core python3 recheck.py OPTIMIZING_OUT --of performs
    ANTT_CORE=.../antt-core python3 recheck.py QUICK_OUT --of quick

`--of` takes the crates that `performs/prove.py` or `quick/prove.py` proves, and the folder which that script has filled.
Their rows are in the `statements.tsv` beside the script.

A pass has these limits:

- **Definitions.** Only a statement's own words are held to `statements.tsv`. What they mean can change without a
  refusal. The definitions' hashes are in `OUT/recheck.txt`: compare them with the last release's, and read each definition that
  changed, also under a row that didn't.
- **Sealing.** The proof of AnTT's proved kernel says nothing of it, and our theorems use it.
- **Native numbers and texts.** Native code computes with `nat`, `char` and `string`, and is trusted.

Nor does it say that the terms are of today's sources: that rests on `check.sh` having run from nothing just before.
See [the kernel's page](../../../../antt/docs/kernel/proved.md) for the rest. Its authors have tested AnTT mostly on
x86-64 Linux.

It runs AnTT's main kernel and its proved one (`KERNEL=proved` for that alone) on what `check.sh OUT` left. Each
theorem in `statements.tsv` has to be there, rest on no axiom, and have the statement whose hash is listed. If you change
a statement on purpose, `--write` lists the new hash. `--wrong` sees the proved kernel refuse a changed statement, another
theorem's term and files with one bit changed. A bit that changes only a name may pass, with the same statement.

A refusal shows that the proof depends on what was changed. It doesn't prove that the changed encoding is wrong.

## What is proved

- `arm64_follows`: the model follows every instruction of the small machine but `Syscall`, which the machine itself
  doesn't run.
- The assembler in `over/` writes exactly the words that its specification says.
- Atomic accesses are aligned. `Allows` in [`Follows.antt`](over/compiler/backend/x86/assembler/specs/Follows.antt) asks
  it of each, and the model runs none that isn't. A program's own come from the MIR's semantics, where an unaligned
  one faults, and the slots of tables from `is_cache_word`. `Locking` in
  `runtime/theory` is checked here too, but nothing ties it to the locks of the runtime that Mac programs have.
- `arm64_implements`: in a program in memory that has what the generator's specification asks, laid out as
  the original's `Mapped` says, every function's code does what its MIR says.
- `linked_implements`: the same for a file from the linker, once it is loaded and started.
- `can_be_started`: for any loaded image, memory can be as `Started` asks.
- `add_checked_implements`: a program meets every premise of `arm64_implements`, so that theorem isn't empty. It
  is a file that `macho_image` writes, in a process, and has no foreign function.

### Definitions to read under `lemmas/`: none

As in the original, whoever reads what a crate of the compiler promises can skip its `lemmas/`. The original's test, `compiler/lemmas_test.sh`, checks that
no spec or contract uses a definition from there. It passes here for ARM64 and x86-64, also with all our crates. Before this version it failed here.

77 definitions were moved to `specs/` for this, word for word. The statement about whole programs, `HasCodeOf` in
[`Runs.antt`](theorems/specs/Runs.antt), also named proofs, and had to be written anew. How the tables may grow depends on the recipe of every
item, also of one that has none in the file. So the new statement fixes all of them: they are the compiler's own recipes. It then holds for any proofs
of the three facts that it needs (`IsSound`), where the old one held for the proofs that it named.

`says_no_less` in [`Loading.antt`](theorems/lemmas/Loading.antt) shows one direction: whatever has the new statement has the old one. The other direction isn't
shown, so we don't say that the two are equal.

## What is assumed

- **The model.** `model/` is trusted. The comparison with this Mac runs one thread, so it says
  nothing about the order of memory.
  An access whose base is SP faults on a real processor when SP isn't a multiple of 16. The model has no step there
  (`runs`), so a proof about such code has to show the alignment. The Mac's faults are among the cases compared.
- **Memory order, as a part of the CPU model.** The model runs one thread, so what one thread sees of another's
  stores is assumed. Of two accesses of one thread, to any addresses, the first is ordered before the second if
  - the first is an acquire: LDAR, or the load of LDADDAL, SWPAL or CASAL, whether or not CASAL stores,
  - the second is a release: STLR, or the store of LDADDAL, SWPAL or CASAL, or
  - the first is a STLR and the second a LDAR,
  - the first is the store of LDADDAL, SWPAL or CASAL, or
  - a `dmb ish` is between them.

  The last two are only used in [`order/`](order/README.md). They are Arm's rules
  `[range([Exp & R & A]; amo; [Exp & W & L])]; po; [Exp & M | ...]` and `[Exp & M | ...]; po; [dmb.full]; po; [Exp & M | ...]`,
  from `bob` in [aarch64hwreqs.cat](https://github.com/herd/herdtools7/blob/8676ae7090f2faa6bf01e6900ad71d2fc31c65a4/herd/libdir/aarch64hwreqs.cat).
  `order/` has more of Arm's rules, which only its theorem about [threads that take turns](order/README.md#threads-that-take-turns)
  uses. Its README has a table of them, with the lines and the litmus tests.
  `order/` also uses that model's rules for one thread's accesses to one word, and that no other store lands inside a swap.
  `order/tests/litmus.c` looks for a run on this Mac that breaks them, and finds none, which can't prove them.

  An acquire that reads what a release stored comes after it, and so after all that is ordered before it. An
  LDADDAL, SWPAL or CASAL loads and stores with no other thread's store to that address in between. Nothing is
  assumed about two plain accesses. The proofs let only the assembler's locked instructions, `LoadAcquire` and
  `StoreRelease` stand for an atomic access (`Suits` in `Follows.antt`), and lemmas show that their words are SWPAL, LDADDAL,
  CASAL, LDAR and STLR. The processor's model lets no other word make an atomic access, nor an update whose result goes to XZR,
  which wouldn't acquire (`Orders` in [`Chip.antt`](processor/specs/Chip.antt)). It also takes no step at a CASAL whose next word isn't `DMB ISHLD`
  (`IsFollowed`), since one that stores nothing doesn't order as x86's does. LLVM's O3, the older encoder in `assembler/` and the C code
  aren't covered.
- **The kernel's table of pages**, which only [`order/`](order/README.md) uses. All mappings and unmappings in a process happen one at a time, each
  sees the table the one before left, and a page is given out only if it's free there. In xnu-12377.1.9 `vm_map_enter` and
  `vm_map_remove_guard` take `vm_map_lock(map)`. An unmapping is done with the page before the table shows it as free (`vm_map_delete` calls `pmap_remove`
  under the lock). A page given to a process reads as zero, whatever was there before: the kernel stores the zeros at the first access, in
  `vm_fault_internal`, which takes the same lock first. The rule (`in_the_call` in [`Graph.antt`](order/specs/Graph.antt)) orders only the kernel's own two steps in one call, and nothing of the
  program's. We didn't follow `vm_fault_page`, `vm_fault_zero_page`, maps marked `no_zero_fill` or pages zeroed beforehand, and Apple promises none of it.
- **Runs that go on for ever.** The theorem about threads assumes that only finitely many accesses come before any one, so that a
  store is seen after some time. That is our own assumption: we haven't found Arm's words for it. For a run that ends,
  nothing of the kind is assumed.
- **The loader** is the original's model of Linux on x86, with an ELF file.
- **The start code** has to fill in the constants' pointers and say where the tables go (`Started`). No code is
  shown to.
- **How far code can refer.** In code from the encoder in `over/`, every jump, call and address holds a signed 32-bit
  distance, so 2 GiB is the real limit, and an image with such code can't be larger. The exception is a call: it is a BL, which
  reaches 128 MiB. The Mac linker refuses one that doesn't reach and names the function. Then build with `--far-calls`, which
  gives every function the long form of a call that a function above 128 MiB always has: ADR, LDRSW, ADD, a push and BLR
  X17, with the distance as the last word. The option may be used for some crates only.
  The long form takes 24 bytes where ADR, a push and BL take 12, and has two instructions more. It also
  costs one mispredicted return: the address that is pushed is after the distance, one word past the one that BLR gives
  the processor to predict from. With the option everywhere, a
  program that does little but call (fib) took 3.3 times the cycles, a compression 1.14 times, one that counts words 1.47 times and SHA-256 no
  more than before, on an M3 Pro that ran other work too. A program that links without the option shouldn't have it. In the older encoder's code, BL and B
  reach 128 MiB and a conditional branch 1 MiB. ADRP reaches 4 GiB.
- Foreign functions have to come with a proof.
- **C that a program calls** keeps x19 to x29 and `sp`: Arm's AAPCS64 promises that under "General-purpose Registers",
  and Apple's rules follow it. `_call_c` finds `sp` again through x21, and what C calls or starts
  (`_enter`, `_end_thread`, the program's start and a thread's) through x21 and x22. All five put `sp` back, and no other
  code changes it. [M7-apple-abi](../../../tools/arm64-port/M7-apple-abi/) has the rules and how C's compiler was compared.
- The target in the MIR is still `x86_64`, as its layouts and rules for pointers are.

## What the ordered load of a table's part costs

A part of a table is read with LDAR (`TablePart` in the generator's `Internal/Generic.antt`), where a plain LDR was
before. Code reads one when it calls a supertrait's method on a `dyn`, or drops a `Box<dyn>`. Cycles for each turn,
as the median and, in brackets, the middle half of the runs:

| Program | LDR | LDAR | LDAPR |
| --- | --- | --- | --- |
| Trees of boxed `dyn` nodes: build, evaluate twice, drop; per node | 573.2 (571.1–573.9) | 574.7 (572.9–576.1), +0.26 % | 574.5 (572.9–575.8), +0.23 % |
| A supertrait's method in a tight loop | 25.97 (25.95–25.98) | 25.95 (25.94–25.96), −0.07 % | 25.95 (25.95–25.96), −0.06 % |
| Make and drop a boxed `dyn` in a tight loop | 425.4 (420.2–453.2) | 438.4 (424.2–461.9), +3.0 % | 423.4 (418.2–436.6), −0.5 % |

- **Method.** Apple M3 Pro, one thread, 30 rounds with the three in random order. The numbers are cycles on the fast
  cores, from `proc_pid_rusage`, as the Mac was too busy for times. Only runs with over 99 % of their instructions
  on those cores count, which left 27 to 30 of each.
- **Spread.** The last row's differences are smaller than its spread, so they say little.
- **Bias.** The three differ only in those loads. LDAR and LDAPR take no offset, so they need an ADD first, and the LDR
  program has a NOP in its place. Real LDR code is one instruction shorter at each load, which isn't in the numbers.

The limit was 2 % for the trees, so LDAR stays. The alternative that we didn't take is a plain LDR and one more
assumption in the CPU model: that a load comes before the accesses whose address is computed from what it read
(an address dependency).

## What the older linker files promised

`over/` used to have older versions of 50 files of `link` and `object`. Where they said something else than our
compiler's:

| The older files | Ours | What came of it |
| --- | --- | --- |
| The linker refuses code that isn't whole words, unless it is a recipe | It doesn't look at that, as x86's instructions have any size | Nothing assumes it any more: see below |
| An executable's pages are 16 KiB, also for Linux | 4 KiB for Linux. A layout can have either | `linked_implements` is about 4 KiB. A loader with 16 KiB pages needs `FitsPages 16384` too. `fits_pages` in `link` proves it of a layout in such pages, as `macho_image` makes |
| Code may hold a distance or an address | The linker refuses code that holds an address (`slides`) | It asks more |
| Every reference reaches 2 GiB | An ARM64 branch reaches less. The linker asks, for Linux and for macOS, that each reaches its own target in the finished layout (`each_lands`) | It asks more |
| `Call`, `Jump`, `PageHigh` and `PageLow` replace a whole instruction | `Branch26`, `Cond19`, `AdrpAdd` and others set some of its bits | The encoder in `over/` uses only `Branch26`, for a call's BL |
| Code never gets a stub, so an image over 2 GiB is refused | A near reference can have one | The encoder in `over/` uses a field that can't: see below |

- **Whole words.** The assembler shows that what it writes is whole words, and `Meets` rests on that. So no theorem here
  has it as a premise, and `IsLoaded` doesn't say it. Code from elsewhere, such as C, has to come with a proof about its
  own bytes (`HoldsForeign`), and gets no help from the linker with its length. One case did rest on the linker's check:
  when an instruction has no encoding, `finish_short` gave one byte, which the older linker refused. It now gives code
  that holds an address, which our linker refuses, and is proved to.
- **An instruction without an encoding therefore ends in a refused link.** The user sees `` `name` is malformed in its
  object ``, with the function's name. No test with a built compiler shows this yet.
- **Images over 2 GiB.** The linker's stub for a `Near` is x86 code. So what the encoder in `over/` writes has a field
  of its own, `NearWord`, with the same distance. Only a short call's BL has another, `Branch26`. A `NearWord` can't have a stub (`suits_stub`), and code with one such reference
  gets none at all. So the linker refuses an image where it might not reach (`TooFar`), whatever made the image that
  large, and `far_word_is_refused` in `link` proves it. Of a reference through a stub, `IsLoaded` in `over/` says only
  that its field may have one, which `NearWord`'s may not. It doesn't say that the stub leads to the target. If
  `suits_stub` allowed one, `object`'s proof that code with stubs has no near reference left would be refused, and
  `prove.py` checks that.

## What isn't shown

- **That the threads of a program fit together (M7.4, partly open).** A word of a table that is filled before the table is
  shared never changes again, and is read with a plain load. [`order/`](order/README.md) proves that such a load gives
  the filled word, by ARM64's rules for memory, if each exchange on a table keeps to upstream's protocol. That each does is
  proved for one thread at a time, whatever others do by the same rules. Joining the two needs a machine of several
  threads. [`Safe.antt`](theorems/lemmas/Safe.antt) uses the one in `refinement/threads`, with premises that no program is shown to meet
  [so far](order/README.md#threads-that-take-turns), and [`Sourced.antt`](darwin/lemmas/Sourced.antt) does so for threads that are started
  as the run goes, on macOS, also with no program that meets every premise, and not yet as far as a compiled program's threads go. Thread end, join and the
  prefixes of a run that goes on for ever are open too. **It takes of macOS that when `munmap` or `mprotect` returns, the old translations are gone on all
  processors** ([`Calls`](order/lemmas/Calls.antt) says why the rest follows). Neither is joined with the tables' proof. Our compiler relies on the acquire that found the
  table and on the `dmb ish` after each load off the stack (`emit_a64` in `abi/tables/src/line.rt`), so those barriers
  have to stay.
- **Open point "loads after an access that orders" (M7.4).** The proof in `order/` takes as given that compiled code loads
  a table's fixed word only after an access that orders it. No theorem says so of the words that the compiler writes: see
  [its README](order/README.md#what-is-still-open).
- **What a compiler with the older encoder writes.** The generator is the same, but it ends at a list of instructions of the small
  machine. From there on the proofs are about the encoder in `over/`, which is roscopeco's with our changes. No proof here covers
  `assembler/` and `encode/`, which the experimental options still use.
- **That `linked_implements` isn't empty.** No program is shown to meet `CanStart` and to give an `Image` on x86's Linux.
  For macOS there is one: `add_checked_implements`.
- **The functions of the 16 crates that get only `contracts` here**, such as `core`, `std`, `mir` and `base`. That step
  doesn't read their proofs. For those in `library/`, `check.sh` then runs `targets.py`, which proves them. The others' theorems
  are the ones that the x86 build runs, on the same files. Those of `core`, `alloc` and `std` leave out the modules that their
  `BUILD.bazel` lists as `unproved`.
- **The compiler's sources as for `aarch64-macos`.** `prove.py` takes `--target x86_64-linux` in all steps.
  [The next section](#what-the-shipped-compiler-has-and-this-proof-doesnt) says what that leaves out. `targets.tsv` lists every
  crate whose theorem depends on the target, and for which targets `check.sh` proves it.
- **What a Mac program does before `main`, as part of a whole process (M7.8, open).** The original's judgment for this,
  `Start.Prepares` in `refinement/threads`, has no `mmap`, `mprotect` or `sysconf`. [`Early`](darwin/lemmas/Early.antt) is a
  judgment of our own beside it: from the main thread's registers, it gets to a given state or ends with the overflow trap.
  It runs instructions within loaded and mapped memory, and asks the kernel for what comes back and for any outcome that
  the machine's `KernelStep` allows. `on_main_step` says that every step of the machine keeps this and that the thread's own
  steps bring it nearer, so long as no other thread is there. It doesn't say that the kernel ever answers, and it isn't
  joined with the theorem about a whole process, which still asks for `Prepares`.
- Anything about the whole process, and so about `main`'s contract. The result is about each function.
- The original's proofs about a process of x86's Linux. `prove.py` leaves out the modules of `runtime/theory` and
  `codegen/common/linking` that name x86's crates, and those that need them: [30 of 72 and 2 of 29](#what-is-left-out). A
  theorem that needed one would be refused. The rest of the two crates is checked here as the original has it.
- **That a linker's stub leads to its function (M7.7, open).** `Reaches` in `over/` says nothing of where a stub goes, and
  the original's for x86-64 does (`HasStub`). No proof here needs it yet: `linked_implements` is about images without
  stubs, and the original's linking lemmas are used here of images that have none.
- **Images of 2 GiB or more.** The linker may give those stubs of x86 code, so `HasCodeOf` excludes them. On a Mac the compiler refuses a
  program that takes 2 GiB of memory or more. `HasCodeOf` counts 24 bytes more for each pointer in a static, for a list
  that Mac programs don't have. So with the default table space, about 450 MiB of
  statics that are nearly all pointers are too much for the theorem, though the compiler takes them.
- **The file of a Mac program.** `codegen`'s statement is about the file that `link` makes for Linux, which the Mac compiler doesn't write. Both
  linkers check each branch by its own distance (`each_lands`), and refuse a program with one that doesn't reach its target. `arm64_implements` and
  `image_implements` are about any image where each branch reaches its target, so they cover the image of a Mac program too. What is missing is
  the step from the Mac link to them: see M7.6 in [STATUS](../../../docs/STATUS.md).
- **That folding reads of constant statics keeps what a build does.** `passes/statics/executable` runs before Quick, and the original proves that
  a build of the folded crates is a build of the crates as they were. Its `lemmas/Crates` and `lemmas/Theorem` say so of a process of x86's
  Linux, through `linux`, `beside` and `recurred`. For ARM64 it needs a theorem about the whole process of any program, from its start to its
  exit. `darwin/` has one for its own small programs only.
- **`with_hosted_macos_runtime` in `codegen`.** It adds the runtime to a Mac program that calls C and has no contract.
- **The runtime that Mac programs have today.** The routines that `runtime` is proved to write are
  those for Linux. Its macOS code passes too, but promises little about what it does. Mac programs
  ship with that one, `runtime/src/macos_arm64` and `runtime/darwin`. So today's macOS runtime doesn't use
  `clear_locals`, whose stores are STLR here: it gives each thread fresh, zeroed pages. A macOS runtime made from the
  original's routines would run it when a thread takes over an ended one's region. What STLR costs there isn't
  measured yet.
- **The file of a Mac program that `cli` builds.** `macho` links those. Its theorem says that no input file makes it panic or
  reach outside its memory, and [not that the file holds the program](../macho/README.md). `macho_image` is proved to write the program,
  but only one without native objects: see [what it still lacks](../macho/image/README.md).
- **Branches between our code and other code in a Mac executable.** The linker's limits on size count only our own
  objects. The executable also has the runtime's C code and any native objects. The Mach-O linker checks how far
  each branch to them, or across them, has to reach, but nothing is proved about that.
- macOS's calls.

## What the shipped compiler has and this proof doesn't

The theorems about the compiler are about its sources as for `x86_64-linux`: that is the target that `prove.py` gives in all
steps. The compiler for Macs is built for `aarch64-macos`, with the files of `over/` on its sources, as `prove.py` has them
([`M7-proved/enable.py`](../../../tools/arm64-port/M7-proved/enable.py)). So what differs is what a `cfg` chooses. A `cfg` for
macOS takes its code out of a proof for `x86_64-linux` altogether. No `cfg` in the compiler or the library chooses by the
processor.

**These sources ship, and no proof for any target reads them:**

- `library/std/src/sys/macos.rt` and `sys/macos/`, `sys/darwin.rt`, `sys/interpreted.rt`, `os/darwin.rt` and `os/darwin/`, about
  3,260 lines: std's system calls through libSystem, which `sys.rs` and `os.rs` choose on macOS unless std has the feature
  `linux-calls`. The functions of libSystem have no contracts.
- `compiler/cli/src/imports/host.rt`, which `imports.rs` chooses on macOS. `cli` has no theorem on ARM64 at all.

**The compiler's own binary links that layer of std**, and so does a program that is built without `--prove`. The theorems about
the compiler assume the contracts of std as for Linux. A build with `--prove` has std with `linux-calls` instead, and its system
calls go through `runtime/darwin/shim.c`, which is C and isn't proved.

For `aarch64-macos` only the library is proved, and no crate of the compiler. The last run that we know of for `std` and what it
uses (`core`, `access`, `alloc`, `global`, `heap` and `os`) is the step that compares direct and proved programs in
[run 51514347451](https://github.com/punnerud/rattle-mpe/actions/runs/51514347451), of commit 10ccd2378. It reads what a `cfg`
chooses for macOS in `heap/src/host.rs` (large blocks aren't mapped 4 KiB longer than whole units) and in `std/src/env/consts.rs`.
`arena` and `bump` aren't among them: see [ci-proofs](../../../tools/ci-proofs/README.md#the-librarys-proofs-for-macos).

One more file differs by `cfg`, `macho/image/src/sign/digest.rs`. The compiler that we ship has our own SHA-256 there, which is the
one that the proof reads. Only a build with an experimental option uses Apple's `CC_SHA256`. Such a build also has the older
encoder, `assembler/`, which no proof covers, and with its `Instruction::WRITES_A64` other code in
`codegen/baseline/src/statics/main_thunk.rt`, `codegen/baseline/src/memory/routines.rt`, `abi/tables/src/line.rt` and
`runtime/src/lib.rt`.
