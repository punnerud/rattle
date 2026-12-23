# What is missing before M7.1 is done

Measured 2026-12-23 with `words.py` and `blocks.py`, on branch `m7-instructions`. The model is that of commit f439efe5c.
[Every form of every generator](#every-form) is at the end.

**The baseline box is the nearest.** All code that the opt-in compiler generates is words of the proved encoder. What is left
there is the runtime's routines. Quick's and O3's proved encoders have accepted theorems, but refuse most functions.

| Code | Words | Meaning in the model | Decoding theorem fits | Proved encoder can write it | Functions wholly of its words |
| --- | --: | --: | --: | --: | --: |
| Opt-in baseline, generated | 1,393,304 | 100 % | 99.85 % | 100 % | 4,435 of 4,435 |
| Opt-in baseline, runtime | 29,847 | 100 % | 74.15 % | 74.16 % | 128 of 437 |
| Shipped baseline, all | 11,201,993 | 100 % | 11.91 % | 11.36 % | 4 of 74,215 |
| Shipped Quick, generated | 3,826,014 | 100 % | 35.44 % | - | 0 of 20,039 |
| Experimental native O3, generated | 14,801,883 | 100 % | 15.24 % | 13.41 % | 0 of 8,231 |

"Meaning" counts UDF and BRK, which have no step in the model. The proofs rely on that. **A fitting theorem says only how the word is
decoded.** It proves nothing about the shipped generators: their encoder has no contract about words. "Can write it" is about the
word, so in the runtime it doesn't show that the proved encoder wrote it.

Compilers: opt-in c-p3 (4fe8a89ca, `--baseline --feature std/linux-calls`), shipped cand-7d48a0493, O3 d8ba41658. The corpora are
the whole compiler with std (shipped baseline), `bootstrap` with std (Quick and O3), and one program with the back end and std (opt-in).

## Baseline

The proved encoder can write 112 forms. All have a meaning. All have a decoding theorem but UDF, which is meant to stop, and
`BLR X28`. 51 of the forms were never seen in this corpus, mostly floats and atomics of 8 and 16 bits. `BLR X28` is one of them. It
is the system call of `runtime/src/linux.rt`, and `arm64_follows` treats it as never executed. No macOS output had it, so it
isn't in the way of the box. `arm64_decoding` and `arm64_follows` passed `theorem` on this model.

What the runtime has outside the proved encoder, 25.8 % of its words:

| Form | Words | Functions | Shortest way |
| --- | --: | --: | --- |
| `STP` and `LDP` X at an offset from SP | 12.4 % | 70 % | write the routine with the encoder's own instructions |
| `STP` and `LDP` Q at an offset from SP | 8.2 % | 70 % | the same |
| `ADD` and `SUB` with SP, and `BL` | 3.1 % | 70 % | the same. A call into libSystem still needs its own rule |
| `MOV W, W` | 1.9 % | 58 % | write `UXTW`, which is covered |
| about 20 forms in `_main`, `_spawn` and `_overflow` | 0.2 % | under 1 % | the same, or a lemma for each |

The shipped baseline needs none of this for the box. Its largest forms without a theorem are in the list below.

## Quick

`flat` was accepted by `theorem` at 9763ff8a1 (`m7-quick-encoder`). A line without words there sends its whole function to another
generator, so what counts is functions. 10.5 % have none of the groups that are missing.

| Group | Functions with it | With no other | Free once it is added, in this order |
| --- | --: | --: | --: |
| shifts | 66.9 % | 13.1 % | 23.6 % |
| LEA with an index | 55.8 % | 4.1 % | 44.2 % |
| multiplication | 41.6 % | 8.0 % | 66.1 % |
| atomics | 16.7 % | 2.5 % | 77.9 % |
| 128-bit moves | 19.1 % | 0.6 % | 81.5 % |
| floats, with FMOV | 13.9 % | 0.0 % | 83.7 % |
| vectors | 14.7 % | 0.0 % | 93.5 % |
| bit counts, byte order | 5.0 % | 0.0 % | 98.4 % |
| division | 1.4 % | 0.0 % | 99.7 % |
| 128-bit integers | 0.3 % | 0.0 % | 100 % |

This is an estimate, from the words of today's Quick. Stored constants and an LEA without an index are also missing, and aren't counted.
For each group the way is to give it words with a proof. Until then falling back is right.

## O3

`arm64_performs`, `o3_bytes` and `o3_emission` were accepted by `theorem` at 17e01220a (`m7-o3-memory`). No build uses them. 8.5 % of the
functions have none of the groups:

| Group | Functions with it | With no other | Free once it is added, in this order |
| --- | --: | --: | --: |
| multiplication | 76.5 % | 15.9 % | 24.4 % |
| shifts | 60.5 % | 4.3 % | 44.5 % |
| atomics | 27.7 % | 5.3 % | 58.1 % |
| 128-bit integers | 29.6 % | 1.4 % | 71.4 % |
| division | 27.1 % | 0.1 % | 87.4 % |
| bit counts, byte order | 10.5 % | 0.0 % | 97.3 % |
| floats, with FMOV | 2.7 % | 0.0 % | 97.4 % |
| vectors | 2.6 % | 0.0 % | 100 % |

**This estimate is weak.** O3 selected 58 of 26,923 bodies itself, and the rest is changed baseline code. Shifts by a constant do have
words in `arm64_performs`, but are counted as missing here. Calls to a symbol are refused there too and aren't counted: 94 % of the functions have one.

## The model's new forms

Commit 418aa2005 adds, decoded after all that was there, so that older words keep their meaning:

- `LDP` and `STP` of X and Q, at an offset and with a base that moves before or after,
- `ADD`, `SUB` and `CMP` of a constant with SP, also shifted by 12, and of an extended register,
- `DMB ISH`, `ISB`, `AXFLAG`, `FCMEQ` of one lane and `MOVI` of zero to two lanes.

A later commit adds `MVNI` to four lanes and `TBZ` and `TBNZ` of W and X, and the rule for SP below.

**Against this Mac:** 13,500 of 13,500 random cases agree: 4,500 for the first instructions, 1,500 over all the later ones, and 7,500
aimed at memory, sums, bits, lanes, pairs, copies, SP and what is seldom drawn. SP is an input and is read back. Every form in the tables below is drawn at least once.

**Wrong variants:** this Mac refuses each of these 21: an access through SP needs no
alignment; it needs a multiple of 8; every access needs an aligned SP; TBZ jumps where the bit is set; MVNI doesn't invert; SUB from SP adds; CMP writes SP; a shifted constant isn't shifted; SXTX is SXTW; no
extension spreads the sign; LDP swaps its registers; STP swaps its registers; LDP of vectors has eight bytes each; STP of vectors stores
one; a pair's offset isn't scaled; a pair's base doesn't move; AXFLAG keeps C where V is set; AXFLAG leaves Z; MOVI of 0 sets a bit; DMB
clears the flags; FCMEQ keeps the upper half.

**Proofs:** `quick.py` accepts all theorems of `arm64/prove.py` on this model: 19 steps run and 121 from a store. The full check wasn't run.

**SP:** this Mac faults on an access through SP when SP isn't a multiple of 16, and on no other access that was drawn. The model has no
step there: `IsNext` asks for `runs i registers`, which holds of every other access whatever SP is. A step whose base register is only
known as a number asks for `n < 31`. The proofs of `Mov`, `Load` and `Store`, of an operand in memory and of 32 bytes needed that, and
have it since the encoder's bases are X0 to X16. No theorem got a new premise. The start code never reaches memory through SP.

**No order of memory:** the comparison runs one thread, so for `DMB` and `ISB` it shows only that registers and memory stay.

## Errors in this classification

- By hand, 44 of 44 forms drawn at random were right against the theorems' statements: 22 covered and 22 not.
- Found on the way and corrected: atomics of W and X weren't decoded; a last `UDF` was taken for padding; `ADD X16, X16, X17` and
  `ADD X17, X16, X17` were missing from the list of the proved encoder's words, which made its share 95.9 % at first.
- `encoding.py` works out the proved encoder's words from `Encoding.antt` and compares them with the list in `covers.py`: both are now the same
  5,831,380 words. The list had missed none, but took 1,549 that the encoder never writes, as an offset that a pair of 16-byte loads
  can't have. None
  of them is in any of the objects, so no number here changed. An earlier version of this report said that the shipped baseline's share fell to
  11.25 %. That was wrong: 11.36 % is of all its code, and 11.25 % of its generated code alone, with either list. AnTT works out the same words as `encoding.py` for 13,236 instructions: all that have no
  constant and no offset, and 3,000 others.
- The first report called `BLR X28` a gap in generated code. It never occurs there.
- `llvm-mc` agrees with `a64.py` on every distinct word. AnTT agrees with `covers.py` on 8,000 words, about the kind of instruction only.

## Whole programs, word by word

`program.py` on two programs of c-p3, 42 and "hi", each linked by `rattle link --executable` and by Apple's ld, with the
runtime's C shim (`shim.c`, `threads.c`) given as `--c`. All four run. The counts are the same for both linkers.

| Words | 42 | "hi" | Source |
| --- | --: | --: | --- |
| Compiler's code | 33 | 22,266 | `words_of`, by `arm64_follows` |
| Distances in it | 1 | 1,128 | data; each leads to an instruction of its function or to a symbol |
| Recipes | 4 | 1,948 | data, read to the last unit |
| Padding, and a `sigaction` | 624 | 976 | data |
| C shim | 8,674 | 8,674 | the same words as in the objects, but for the fields that a linker fills in |
| Tables' routines | 19,644 | 19,644 | `words_of`, by `arm64_follows`; that they use it is in the contracts of `abi/tables` |
| Distances in the runtime | 915 | 915 | data; followed by the same rule as the compiler's |
| Stubs | 477 | 477 | with `--words`: a decoding theorem for each word. Without: **none**, as it's linking, M7.5 |
| Runtime's own routines | 10,203 | 10,203 | **none yet**, until the runtime uses `runtime/words` |

- **The tables aren't tables of jumps.** They are recipes: small programs of 16-bit units, by which the runtime makes tables for generic
  code. Their bounds are the symbols'. `recipe.py` follows a recipe's header to every piece, and all 53,445 recipes in the four large
  objects are read to the end with nothing left. A distance in one leads to another symbol, not into the same function.
- **Wrong words in the middle of one:** a system call was put at each of the 1,948 words in turn. 1,692 are refused. The other 256 are numbers
  that may have any value, such as a type's size or a const, and pass. No code jumps to a recipe: every distance in generated code was
  followed (a jump through a register isn't one), and one that leads into a recipe has to lead to its start, which only an address may do.
- `test_program.py` also plants wrong words at the start of recipes and in functions, distances, stubs and C. All 96 of those were found. Without
  `--words` all 477 words of stubs are refused.
- **Stubs:** both linkers write `ADRP`, `LDR` and `BR` for each function of libSystem. Ours are from `macho/src/executable.rt`, which has no
  theorem, so linking with it doesn't close this. Files by the proved `macho_image` have none: the start code there has its own table.

### A file by `macho_image`

The two programs of `arm64/darwin/lemmas/Whole.antt`, as `darwin/tests/programs.py` made them (they end with 42 and 55). They have no C and no
stubs. No compiler writes such files yet.

| Words | 42 | 55 | |
| --- | --: | --: | --- |
| Start code | 68 | 68 | the list in `darwin/lemmas/Words.antt`, word for word; `start_runs`, `begins` and `enters` are about it |
| `link`'s filler, 0xCCCCCCCC | 3,618 | 3,562 | data; it's only where code has ended. `is_filler` says that the model has no step there, and this Mac gives SIGILL |
| Distances | 916 | 920 | data; each leads to an instruction or into a segment of the file |
| The rest | 19,974 | 20,026 | **no writer:** the file has no symbols. Each word is in a form that the proved encoder writes |

So no word is left without a proved decoding. What's missing is whose they are: the file needs symbols, or a list of names from `macho_image`
beside it. A distance to a symbol can only be followed as far as its segment, for the same reason.

## Which encoder wrote it

The words can't show that. The build does, and `program.py --compiler RATTLE` checks it:

- **By hash:** `SHA256SUMS` beside the compiler has the binary's hash and that of `BUILDINFO`. For c-p3 those are `9cc634eb58c0…` and commit
  4fe8a89ca with `proved_generator_and_encoder 1`. The commit fixes the sources, and the script compares the encoder's folder with this tree's.
  `Encoding.antt` is the same. `src/instruction.rt` isn't: c-p3 has 8e01ba6e9, which this branch lacks.
- **By symbols:** c-p3 has 175 of the proved crate `assembler` and none of `arm64_encode`, the unproved crate. A compiler without that crate
  can't have used it. The shipped one has 107, and is refused.
- **What this leaves out:** the runtime has an encoder of its own in both (`macos_arm64/encode.rt`). `BUILDINFO` is a text file that nobody signs.
  And nothing in the program itself names its compiler, so the reader has to know which one built it. The compiler has no `--version` either. If
  it gets one, the script prints it.

## Uncertain, or not checked

- The opt-in corpus is one program. Of the test programs only one was built, and it isn't in the tables.
- What C code does, and what a linker's stubs do. The opt-in compiler refuses a crate that calls C: `callc.rt`, tried on 2026-12-23.
- That a function is C's rests on the objects given as `--c`. Someone has to know that they are the C ones.
- `arm64/performs` and `arm64/quick` haven't been checked with the changed model.

## What could be taken next

1. Decoding theorems and steps for `LDP`, `STP`, sums with SP and `BL`, if a routine of the runtime keeps them.
2. Multiplication, then division, as families of `arm64/performs`. Both Quick and O3 need them. This needs its owner's word first.

## Every form

Shares are of the label's words. "Without theorem" is the part of the form's words that no decoding theorem fits.

### Opt-in baseline, generated

| form | words % | without theorem % | in functions, at least % | meaning | theorem | proved encoder % | example |
|---|--:|--:|--:|---|---|--:|---|
| MOVK X, #imm16 | 33.252 | 0.000 | 100.00 | movk | is_movk | 100 | `f2bffff0` core::any::impl-Any-for-T::type_id+8 |
| ADD X, X, X | 12.808 | 0.000 | 100.00 | sum | is_add | 100 | `8b100085` core::any::impl-Any-for-T::type_id+20 |
| MOVZ X, #imm16 | 11.121 | 0.000 | 100.00 | movz | is_movz | 100 | `d29fff10` core::any::impl-Any-for-T::type_id+4 |
| LDUR X, [X, #simm9] | 10.389 | 0.000 | 100.00 | ldr | is_load, is_load_there | 100 | `f85f80aa` core::any::impl-Any-for-T::type_id+212 |
| STUR X, [X, #simm9] | 7.504 | 0.000 | 100.00 | str | is_store, is_store_there | 100 | `f81f8085` core::any::impl-Any-for-T::type_id+0 |
| BR X | 4.631 | 0.000 | 100.00 | br | is_br | 100 | `d61f0200` core::any::impl-Any-for-T::type_id+68 |
| ADR X, label | 4.397 | 0.000 | 100.00 | adr | is_next_word | 100 | `100000b0` core::any::impl-Any-for-T::type_id+56 |
| LDRSW X, literal | 4.376 | 0.000 | 100.00 | ldrsw_literal | is_call_load, is_distance_load | 100 | `98000071` core::any::impl-Any-for-T::type_id+60 |
| ORR X, XZR, X | 2.131 | 0.000 | 100.00 | logic | is_orr | 100 | `aa0f03f1` core::any::impl-Any-for-T::type_id+44 |
| SUBS X, X, X | 1.707 | 0.000 | 100.00 | sum | is_subs | 100 | `eb11001f` core::any::impl-Any-for-T::type_id+48 |
| STR X, [X, #simm9]! | 1.626 | 0.000 | 84.55 | str | is_push | 100 | `f81f8c90` core::any::impl-Any-for-T::type_id+196 |
| B.cond label | 1.253 | 0.000 | 100.00 | branch_if | is_branch_if, is_division | 100 | `540000ca` core::any::impl-Any-for-T::type_id+52 |
| STURB W, [X, #simm9] | 0.909 | 0.000 | 28.95 | str | is_store, is_store_there | 100 | `380000e0` core::char::impl-char::encode_utf8+1448 |
| UBFM X, X (low bits) | 0.636 | 0.000 | 62.73 | ubfm | is_expected, is_ubfm | 100 | `d3407c00` core::char::impl-char::from_u32+84 |
| LDURB W, [X, #simm9] | 0.516 | 0.000 | 28.39 | ldr | is_load, is_load_there | 100 | `384000c0` core::char::impl-char::encode_utf8+1060 |
| LDR X, [X], #simm9 | 0.511 | 0.000 | 100.00 | ldr | is_pop | 100 | `f8408490` core::any::impl-Any-for-T::type_id+288 |
| B label | 0.313 | 0.000 | 49.72 | branch | is_division, is_skip | 100 | `14000002` core::any::impl-Any-for-T::type_id+176 |
| CFINV | 0.188 | 0.000 | 22.66 | cfinv | is_cfinv | 100 | `d500401f` core::cell::impl-UnsafeCell-T::new+332 |
| ADDS X, X, X | 0.177 | 0.000 | 22.66 | sum | is_adds | 100 | `ab1100e7` core::cell::impl-UnsafeCell-T::new+328 |
| STUR W, [X, #simm9] | 0.170 | 0.000 | 13.91 | str | is_store, is_store_there | 100 | `b81e40a0` core::char::impl-char::from_u32+684 |
| LDUR W, [X, #simm9] | 0.150 | 0.000 | 16.23 | ldr | is_load, is_load_there | 100 | `b85800a0` core::char::impl-char::encode_utf8+344 |
| UDF #imm16 | 0.147 | 0.147 | 25.59 | no step | - | 100 | `00000000` core::char::impl-char::encode_utf8+824 |
| LDAR X, [X] | 0.146 | 0.000 | 45.61 | richer load_acquire | is_load_acquire | 100 | `c8dffe06` core::any::impl-Any-for-T::type_id+112 |
| CSINC X, X, X, cond | 0.132 | 0.000 | 23.04 | csinc | is_csinc | 100 | `9a9f37f1` core::char::impl-char::from_u32+116 |
| BFM X, X (insert at 0) | 0.132 | 0.000 | 23.04 | bfm | is_bfm | 100 | `b3401e20` core::char::impl-char::from_u32+120 |
| CSEL X, X, X, cond | 0.121 | 0.000 | 19.80 | csel | is_csel | 100 | `9a802040` core::cmp::PartialOrd::lt+368 |
| MADD X, X, X, XZR | 0.085 | 0.000 | 13.30 | madd | is_mul | 100 | `9b117c21` core::char::impl-char::encode_utf8+976 |
| ADCS X, X, X | 0.073 | 0.000 | 3.97 | sum | is_adcs | 100 | `ba000000` core::char::encode+444 |
| ANDS X, X, X | 0.073 | 0.000 | 7.85 | logic | is_ands | 100 | `ea110000` core::cell::impl-UnsafeCell-T::new+268 |
| CBNZ X, label | 0.045 | 0.000 | 3.29 | branch_nonzero | is_division | 100 | `b50000a2` core::char::encode+416 |
| EOR X, X, X | 0.039 | 0.000 | 7.42 | logic | is_eor | 100 | `ca110000` core::cmp::are_equal+1348 |
| STURH W, [X, #simm9] | 0.027 | 0.000 | 2.89 | str | is_store, is_store_there | 100 | `781980a0` core::panicking::append_number+368 |
| LDURH W, [X, #simm9] | 0.027 | 0.000 | 3.18 | ldr | is_load, is_load_there | 100 | `785880a0` core::panicking::append_number+364 |
| UDIV X, X, X | 0.022 | 0.000 | 3.29 | udiv | is_udiv | 100 | `9ac10810` core::char::encode+420 |
| MSUB X, X, X, X | 0.022 | 0.000 | 3.29 | msub | is_msub | 100 | `9b018202` core::char::encode+424 |
| CCMP X, X, #nzcv, cond | 0.022 | 0.000 | 3.29 | ccmp | is_division | 100 | `fa513042` core::char::encode+452 |
| SUB X, X, X | 0.022 | 0.000 | 3.29 | sum | is_division | 100 | `cb110042` core::char::encode+460 |
| SUB X, X, #imm12 | 0.022 | 0.000 | 3.29 | sub_immediate | is_division | 100 | `d1000610` core::char::encode+464 |
| LSLV X, X, X | 0.021 | 0.000 | 3.36 | shift_by | is_shift | 100 | `9ac12042` core::cmp::max+352 |
| LSRV X, X, X | 0.017 | 0.000 | 1.26 | shift_by | is_shift | 100 | `9ac12400` core::panicking::impl-Location::text+3080 |
| SBCS X, X, X | 0.013 | 0.000 | 1.04 | sum | is_sbcs | 100 | `fa110021` core::cmp::impl-u128::min+160 |
| ORR X, X, X | 0.008 | 0.000 | 1.47 | logic | is_orr | 100 | `aa110000` core::cmp::blocks::may_have+492 |
| SBFM X, X (low bits) | 0.006 | 0.000 | 1.71 | sbfm | is_sbfm | 100 | `93401c00` core::hash::hasher::Hasher::write_i8+92 |
| UMULH X, X, X | 0.003 | 0.000 | 0.59 | umulh | is_umulh | 100 | `9bc17c11` core::hash::fold::folded_multiply+108 |
| SWPAL X, X, [X] | 0.001 | 0.000 | 0.36 | swpal | is_swap | 100 | `f8e08200` core::sync::atomic::plain::impl-Atomic-u64::store+224 |
| CLZ X, X | 0.001 | 0.000 | 0.25 | clz | is_clz | 100 | `dac01220` core::num::direct::impl-usize::trailing_zeros+120 |
| ASRV X, X, X | 0.001 | 0.000 | 0.16 | shift_by | is_shift | 100 | `9ad12929` core::hash::fold::impl-Hasher-for-FoldHasher::write_u128+144 |
| LDAR W, [X] | 0.001 | 0.000 | 0.18 | richer load_acquire | is_load_acquire | 100 | `88dffe00` core::sync::set_once::impl-SetOnce-T::filled+348 |
| STLR X, [X] | 0.001 | 0.000 | 0.18 | richer store_release | is_store_release | 100 | `c89ffe06` core::sync::atomic::plain::impl-Atomic-u64::store+276 |
| LDADDAL X, X, [X] | 0.001 | 0.000 | 0.16 | ldaddal | is_add_update | 100 | `f8e00200` ore::sync::atomic::plain::impl-Atomic-usize-2::fetch_add+224 |
| CASAL W, W, [X] | 0.001 | 0.000 | 0.11 | casal | is_compare_swap | 100 | `88e0fe02` core::sync::set_once::impl-SetOnce-T::fill+992 |
| SWPAL W, W, [X] | 0.000 | 0.000 | 0.09 | swpal | is_swap | 100 | `b8e08200` core::sync::atomic::plain::impl-Atomic-u32::store+228 |
| CASAL X, X, [X] | 0.000 | 0.000 | 0.11 | casal | is_compare_swap | 100 | `c8e0fe02` core::sync::atomic::plain::impl-Atomic-usize::exchange+240 |
| STLR W, [X] | 0.000 | 0.000 | 0.09 | richer store_release | is_store_release | 100 | `889ffe06` core::sync::set_once::impl-SetOnce-T::fill+2052 |
| FMOV D, X | 0.000 | 0.000 | 0.09 | fmov_to_d | is_to_xmm | 100 | `9e670012` core::str::chars::starts_before+2240 |
| CNT 8B, 8B | 0.000 | 0.000 | 0.09 | cnt_8b | is_count_by_byte | 100 | `0e205a52` core::str::chars::starts_before+2244 |
| ADDV B, 8B | 0.000 | 0.000 | 0.09 | addv_8b | is_count_by_byte | 100 | `0e31ba52` core::str::chars::starts_before+2248 |
| FMOV X, D | 0.000 | 0.000 | 0.09 | fmov_from_d | is_from_double | 100 | `9e660240` core::str::chars::starts_before+2252 |
| LDADDAL W, W, [X] | 0.000 | 0.000 | 0.07 | ldaddal | is_add_update | 100 | `b8e00200` core::sync::atomic::plain::impl-Atomic-u32-2::fetch_add+228 |
| RBIT X, X | 0.000 | 0.000 | 0.07 | rbit | is_rbit | 100 | `dac00011` core::num::direct::impl-usize::trailing_zeros+116 |
| YIELD | 0.000 | 0.000 | 0.02 | hint | is_nop | 100 | `d503203f` os::lock::word::barge+348 |

### Opt-in baseline, runtime

| form | words % | without theorem % | in functions, at least % | meaning | theorem | proved encoder % | example |
|---|--:|--:|--:|---|---|--:|---|
| MOVK X, #imm16 | 18.876 | 0.000 | 29.29 | movk | is_movk | 100 | `f2a01005` _main+52 |
| ORR X, XZR, X | 8.292 | 0.000 | 99.31 | logic | is_orr | 100 | `aa0003e4` _main+124 |
| MOVZ X, #imm16 | 7.518 | 0.000 | 98.40 | movz | is_movz | 100 | `d2800005` _main+48 |
| STP X, X, [SP, #imm7] | 6.205 | 6.205 | 70.48 | richer pair | - | 0 | `a90153f3` _main+8 |
| LDP X, X, [SP, #imm7] | 6.205 | 6.205 | 70.48 | richer pair | - | 0 | `a94153f3` _main+232 |
| LDUR X, [X, #simm9] | 5.870 | 0.000 | 27.23 | ldr | is_load, is_load_there | 100 | `f85f8151` _spawn+300 |
| BR X | 5.073 | 0.000 | 99.54 | br | is_br | 100 | `d61f0220` _main+216 |
| STUR X, [X, #simm9] | 4.660 | 0.000 | 25.86 | str | is_store, is_store_there | 100 | `f81f0087` _table_0+20 |
| STP Q, Q, [SP, #imm7] | 4.114 | 4.114 | 70.25 | richer pair_vector | - | 0 | `ad0307e0` _map_pages+28 |
| LDP Q, Q, [SP, #imm7] | 4.114 | 4.114 | 70.25 | richer pair_vector | - | 0 | `ad4307e0` _map_pages+92 |
| ADD X, X, X | 3.538 | 0.000 | 28.60 | sum | is_add | 100 | `8b110211` _main+208 |
| ADR X, label | 3.072 | 0.003 | 28.15 | adr | is_next_word | 100 | `100000d0` _main+200 |
| LDRSW X, literal | 3.066 | 0.000 | 24.94 | ldrsw_literal | is_call_load, is_distance_load | 100 | `98000071` _table_6+76 |
| SUBS X, X, X | 2.885 | 0.000 | 28.15 | sum | is_subs | 100 | `eb110084` _table_0+16 |
| LDR X, [X], #simm9 | 2.094 | 0.000 | 99.31 | ldr | is_pop | 100 | `f8408490` _map_pages+112 |
| ADDS X, X, X | 2.087 | 0.000 | 26.54 | sum | is_adds | 100 | `ab110084` _table_0+96 |
| CFINV | 2.087 | 0.000 | 26.54 | cfinv | is_cfinv | 100 | `d500401f` _table_0+100 |
| ORR W, WZR, W | 1.893 | 1.893 | 58.35 | richer bitwise | - | 0 | `2a0003e0` read+64 |
| B.cond label | 1.494 | 0.003 | 24.71 | branch_if | is_branch_if, is_division | 100 | `540000c0` _table_6+68 |
| ADD X, X, #imm12 (SP) | 1.052 | 1.052 | 70.48 | add_stack | - | 0 | `910003fd` _main+4 |
| BL label | 1.032 | 1.032 | 70.48 | richer call | - | 0 | `94000000` _main+80 |
| SUB X, X, #imm12 (SP) | 1.029 | 1.029 | 70.25 | richer sum_constant_at | - | 0 | `d10383ff` _map_pages+0 |
| STR X, [X, #simm9]! | 0.945 | 0.000 | 22.88 | str | is_push | 100 | `f81f8c90` _main+212 |
| LDURH W, [X, #simm9] | 0.529 | 0.000 | 10.53 | ldr | is_load | 100 | `78406021` _table_5+4 |
| MADD X, X, X, XZR | 0.519 | 0.000 | 11.44 | madd | is_mul | 99 | `9b117c21` _table_5+24 |
| ANDS X, X, X | 0.278 | 0.000 | 9.61 | logic | is_ands | 100 | `ea110021` _table_6+36 |
| LSRV X, X, X | 0.184 | 0.000 | 6.86 | shift_by | is_shift | 100 | `9ad12421` _table_6+8 |
| CSEL X, X, X, cond | 0.134 | 0.000 | 8.47 | csel | is_csel | 100 | `9a8630e6` _table_11+516 |
| LDUR Q, [X, #simm9] | 0.121 | 0.000 | 0.46 | ldur_q | is_wide_load | 100 | `3cc000d0` rattle_copy+956 |
| B label | 0.107 | 0.007 | 3.66 | branch | is_division, is_skip | 94 | `14000002` _table_6+720 |
| STUR Q, [X, #simm9] | 0.101 | 0.000 | 0.46 | stur_q | is_wide_store | 100 | `3c8000f0` rattle_copy+964 |
| UMOV X, D[i] | 0.054 | 0.000 | 0.23 | umov_d | is_umov | 100 | `4e183e30` rattle_compare+952 |
| EXTR X, X, X, #lsb | 0.054 | 0.000 | 0.23 | extr | is_extr | 100 | `93d0fc00` rattle_compare+956 |
| UBFM X, X (low bits) | 0.050 | 0.000 | 2.29 | ubfm | is_expected, is_ubfm | 100 | `d340fc11` _table_7+464 |
| LDAR X, [X] | 0.047 | 0.000 | 2.52 | richer load_acquire | is_load_acquire | 100 | `c8dffe01` _table_12+24 |
| LDURB W, [X, #simm9] | 0.047 | 0.000 | 0.92 | ldr | is_load | 100 | `385f30e0` _table_read_variant+0 |
| ADD X, X, #imm12 | 0.044 | 0.044 | 0.46 | richer sum_constant | - | 0 | `91000063` _main+32 |
| FMOV D, X | 0.044 | 0.000 | 0.46 | fmov_to_d | is_to_xmm | 100 | `9e670000` rattle_fill+424 |
| CASAL X, X, [X] | 0.040 | 0.000 | 2.29 | casal | is_compare_swap | 100 | `c8e0fe07` _table_7+468 |
| ADRP X, page | 0.037 | 0.037 | 0.46 | richer page_address | - | 0 | `90000003` _main+28 |
| UDF #imm16 | 0.037 | 0.037 | 2.52 | no step | - | 100 | `00000000` _overflow+4 |
| ADCS X, X, X | 0.030 | 0.000 | 0.46 | sum | is_adcs | 100 | `ba000000` _table_30+68 |
| STURB W, [X, #simm9] | 0.030 | 0.000 | 0.69 | str | is_store | 100 | `380000c0` _table_write_tag+628 |
| CMEQ 2D, 2D, 2D | 0.027 | 0.000 | 0.23 | cmeq_2d | is_cmeq | 100 | `6ef28e10` rattle_compare+940 |
| LDUR W, [X, #simm9] | 0.023 | 0.000 | 0.69 | ldr | is_load | 100 | `b84000c6` _table_read_variant+304 |
| CBNZ X, label | 0.023 | 0.003 | 0.46 | branch_nonzero | is_division | 86 | `b50000a2` _table_30+40 |
| SUB X, X, X | 0.023 | 0.013 | 0.46 | sum | is_division | 43 | `cb0a0125` _spawn+100 |
| STUR W, [X, #simm9] | 0.020 | 0.000 | 0.69 | str | is_store | 100 | `b80000c0` _table_write_tag+684 |
| NOP | 0.013 | 0.000 | 0.69 | hint | is_nop | 100 | `d503201f` rattle_copy+1240 |
| UDIV X, X, X | 0.013 | 0.003 | 0.46 | udiv | is_udiv | 75 | `9ac80810` _table_30+44 |
| SUB X, X, #imm12 | 0.013 | 0.003 | 0.46 | sub_immediate | is_division | 75 | `d1000610` _table_30+88 |
| STR X, [X, #uimm12] | 0.010 | 0.010 | 0.23 | richer moves | - | 0 | `f90002e9` _main+96 |
| LDR X, [X, #uimm12] | 0.010 | 0.010 | 0.46 | richer moves | - | 0 | `f940014c` _main+172 |
| MSUB X, X, X, X | 0.010 | 0.000 | 0.46 | msub | is_msub | 100 | `9b088202` _table_30+48 |
| CCMP X, X, #nzcv, cond | 0.010 | 0.000 | 0.46 | ccmp | is_division | 100 | `fa513042` _table_30+76 |
| STURH W, [X, #simm9] | 0.010 | 0.000 | 0.46 | str | is_store | 100 | `780000c0` _table_write_tag+740 |
| FMOV X, D | 0.010 | 0.000 | 0.23 | fmov_from_d | is_from_double | 100 | `9e660000` rattle_remainder+276 |
| FMOV W, S | 0.010 | 0.000 | 0.23 | fmov_from_s | is_from_single | 100 | `1e260000` rattle_remainder+712 |
| STP X, X, [SP, #imm7]! | 0.007 | 0.007 | 0.46 | richer pair | - | 0 | `a9ba7bfd` _main+0 |
| LDP X, X, [SP], #imm7 | 0.007 | 0.007 | 0.46 | richer pair | - | 0 | `a8c67bfd` _main+252 |
| RET X | 0.007 | 0.007 | 0.46 | richer return | - | 0 | `d65f03c0` _main+256 |
| AND X, X, #mask | 0.007 | 0.007 | 0.23 | richer bitwise_constant | - | 0 | `927ced29` _spawn+284 |
| DUP 2D, D[i] | 0.007 | 0.000 | 0.23 | dup_2d | is_dup | 100 | `4e080410` rattle_fill+428 |
| ORR X, X, X | 0.007 | 0.000 | 0.23 | logic | is_orr | 100 | `aa110000` rattle_remainder+472 |
| AND W, W, #mask | 0.003 | 0.003 | 0.23 | richer bitwise_constant | - | 0 | `12001c00` _main+224 |
| BRK #imm16 | 0.003 | 0.003 | 0.23 | no step | - | 0 | `d4200000` _overflow+0 |
| RBIT X, X | 0.003 | 0.000 | 0.23 | rbit | is_rbit | 100 | `dac00031` rattle_compare+788 |
| CLZ X, X | 0.003 | 0.000 | 0.23 | clz | is_clz | 100 | `dac01221` rattle_compare+792 |
| LSLV X, X, X | 0.003 | 0.000 | 0.23 | shift_by | is_shift | 100 | `9ad12021` rattle_compare+808 |
| CSINC X, X, X, cond | 0.003 | 0.000 | 0.23 | csinc | is_csinc | 100 | `9a9f07f1` rattle_compare+840 |
| BFM X, X (insert at 0) | 0.003 | 0.000 | 0.23 | bfm | is_bfm | 100 | `b3401e20` rattle_compare+844 |
| FADD D, D, D | 0.003 | 0.000 | 0.23 | arithmetic | is_float | 100 | `1e612800` rattle_remainder+272 |
| FMUL D, D, D | 0.003 | 0.000 | 0.23 | arithmetic | is_float | 100 | `1e610800` rattle_remainder+388 |
| FSUB D, D, D | 0.003 | 0.000 | 0.23 | arithmetic | is_float | 100 | `1e613800` rattle_remainder+436 |
| FADD S, S, S | 0.003 | 0.000 | 0.23 | arithmetic | is_float | 100 | `1e212800` rattle_remainder+708 |
| FMUL S, S, S | 0.003 | 0.000 | 0.23 | arithmetic | is_float | 100 | `1e210800` rattle_remainder+824 |
| FSUB S, S, S | 0.003 | 0.000 | 0.23 | arithmetic | is_float | 100 | `1e213800` rattle_remainder+872 |

### Shipped baseline

| form | words % | without theorem % | in functions, at least % | meaning | theorem | proved encoder % | example |
|---|--:|--:|--:|---|---|--:|---|
| MOVN X, #imm16 | 17.581 | 17.581 | 31.12 | richer move_wide | - | 0 | `92800002` core::array::from_fn+196 |
| LDUR X, [X, #simm9] | 13.303 | 12.996 | 78.64 | ldr | is_load | 2 | `f85e83a8` core::array::from_fn.thunk+80 |
| STUR X, [X, #simm9] | 8.768 | 8.767 | 78.45 | str | is_store | 0 | `f81f83a7` core::array::from_fn.thunk+24 |
| LDR X, [X, X] | 8.554 | 8.554 | 30.66 | richer moves | - | 0 | `f8716ba6` core::char::impl-char::encode_utf8+228 |
| STR X, [X, X] | 8.205 | 8.205 | 30.25 | richer moves | - | 0 | `f8316ba6` core::char::impl-char::encode_utf8+208 |
| B label | 4.472 | 3.181 | 93.00 | branch | is_division, is_skip | 29 | `14c52e87` core::array::from_fn.thunk+20 |
| BL label | 3.961 | 3.961 | 71.15 | richer call | - | 0 | `94c54b8e` core::array::from_fn.thunk+72 |
| ADD X, X, #imm12 | 3.250 | 3.250 | 60.99 | richer sum_constant | - | 0 | `91000000` core::array::from_fn.thunk+68 |
| LDR X, [X, #uimm12] | 3.107 | 3.107 | 75.76 | richer moves | - | 0 | `f94014c6` core::array::from_fn.thunk+88 |
| SUB X, X, #imm12 | 2.637 | 2.637 | 77.79 | sub_immediate | - | 0 | `d10040d1` core::array::from_fn.thunk+40 |
| B.cond label | 2.538 | 1.980 | 79.06 | branch_if | is_branch_if | 22 | `5400004a` core::array::from_fn.thunk+16 |
| SUBS X, X, #imm12 | 2.333 | 2.333 | 62.59 | richer sum_constant | - | 0 | `f100003f` core::array::from_fn.thunk+48 |
| MOVZ X, #imm16 | 2.324 | 0.040 | 56.89 | movz | is_movz | 98 | `d2800006` core::array::from_fn+300 |
| ORR X, XZR, X | 2.243 | 0.000 | 81.46 | logic | is_orr | 99 | `aa0703e6` core::array::from_fn.thunk+36 |
| ADD X, X, #imm12 (SP) | 2.179 | 2.179 | 79.33 | add_stack | - | 0 | `910003fd` core::array::from_fn.thunk+4 |
| NOP | 1.781 | 0.000 | 62.20 | hint | is_nop | 100 | `d503201f` core::array::from_fn.thunk+56 |
| STR X, [X, #uimm12] | 1.755 | 1.755 | 31.32 | richer moves | - | 0 | `f9000106` core::array::impl-Step-T-for-Counting-a-F-N::step+284 |
| UBFM X, X (low bits) | 1.470 | 0.000 | 56.44 | ubfm | is_ubfm | 100 | `d3407cc6` core::char::impl-char::from_u32+32 |
| RET X | 0.881 | 0.881 | 79.34 | richer return | - | 0 | `d65f03c0` core::array::from_fn.thunk+224 |
| LDP X, X, [SP], #imm7 | 0.881 | 0.881 | 79.33 | richer pair | - | 0 | `a8c17bfd` core::array::from_fn.thunk+220 |
| SUBS X, X, X | 0.777 | 0.000 | 76.57 | sum | is_subs | 23 | `eb1b00df` core::array::from_fn+12 |
| ADRP X, page | 0.733 | 0.733 | 44.04 | richer page_address | - | 0 | `90000000` core::array::from_fn.thunk+64 |
| STP X, X, [SP, #imm7]! | 0.526 | 0.526 | 79.33 | richer pair | - | 0 | `a9bf7bfd` core::array::from_fn.thunk+0 |
| LDUR W, [X, #simm9] | 0.352 | 0.352 | 18.79 | ldr | is_load | 0 | `b85803a6` core::char::impl-char::encode_utf8+140 |
| CSEL X, X, X, cond | 0.323 | 0.000 | 25.26 | csel | is_csel | 100 | `9a823062` core::array::from_fn+356 |
| STUR W, [X, #simm9] | 0.314 | 0.314 | 18.40 | str | is_store | 0 | `b81e43a6` core::char::impl-char::from_u32+272 |
| STURB W, [X, #simm9] | 0.282 | 0.282 | 13.77 | str | is_store | 0 | `381d03a6` core::char::encode+92 |
| UDF #imm16 | 0.267 | 0.267 | 21.97 | no step | - | 100 | `00000000` core::array::from_fn+528 |
| LDAR X, [X] | 0.265 | 0.265 | 40.04 | richer load_acquire | - | 0 | `c8dffe21` core::array::from_fn.thunk+44 |
| STR W, [X, X] | 0.259 | 0.259 | 9.92 | richer moves | - | 0 | `b8316ba6` core::time::impl-Duration::checked_sub+612 |
| SUB X, X, #imm12 (SP) | 0.245 | 0.245 | 19.61 | richer sum_constant_at | - | 0 | `d101c3bf` core::array::from_fn.thunk+8 |
| LDR W, [X, #uimm12] | 0.245 | 0.245 | 15.05 | richer moves | - | 0 | `b9400026` core::char::impl-char::to_digit+356 |
| SUBS X, X, X, UXTX (SP) | 0.225 | 0.225 | 18.27 | richer sum_extended | - | 0 | `eb3b63ff` core::array::from_fn.thunk+12 |
| STRB W, [X, X] | 0.222 | 0.222 | 8.57 | richer moves | - | 0 | `38316ba6` core::cmp::partial_order+968 |
| SUB X, X, #imm12, LSL #12 | 0.202 | 0.202 | 1.19 | richer sum_constant | - | 0 | `d14007a6` std::third_party::llvm_libc::error_texts::error_text+8 |
| BFM X, X (insert at 0) | 0.200 | 0.000 | 17.30 | bfm | is_bfm | 100 | `b3401e26` core::char::impl-char::from_u32+52 |
| CSINC W, W, W, cond | 0.200 | 0.200 | 17.30 | richer select | - | 0 | `1a9f37f1` core::char::impl-char::from_u32+48 |
| ADDS X, X, X | 0.197 | 0.000 | 9.09 | sum | is_adds | 29 | `ab030000` core::array::from_fn+316 |
| LDURB W, [X, #simm9] | 0.193 | 0.193 | 13.23 | ldr | is_load | 0 | `385e83a6` core::cmp::impl-Ordering::is_eq+36 |
| LDRB W, [X, #uimm12] | 0.169 | 0.169 | 10.67 | richer moves | - | 0 | `39400026` core::char::impl-char::encode_utf8+508 |
| ANDS X, X, X | 0.152 | 0.000 | 13.01 | logic | is_ands | 96 | `ea0600df` core::cmp::impl-Ordering::is_ne+60 |
| LDR W, [X, X] | 0.143 | 0.143 | 7.37 | richer moves | - | 0 | `b8716ba6` core::char::unicode::impl-char::to_lowercase+796 |
| MADD X, X, X, XZR | 0.129 | 0.000 | 9.38 | madd | is_mul | 97 | `9b117c63` core::char::impl-char::encode_utf8+480 |
| EOR X, X, #mask | 0.111 | 0.111 | 11.52 | richer bitwise_constant | - | 0 | `d24000c6` core::cmp::impl-Ordering::is_ne+56 |
| LDRB W, [X, X] | 0.106 | 0.106 | 5.76 | richer moves | - | 0 | `38716ba6` core::cmp::partial_order+976 |
| STR X, [SP, #uimm12] | 0.104 | 0.104 | 5.25 | richer moves | - | 0 | `f90003e6` core::num::long::product_overflows_i128+788 |
| MOVK X, #imm16 | 0.091 | 0.000 | 2.69 | movk | is_movk | 100 | `f2a00211` core::char::impl-char::from_u32+200 |
| ADDS X, X, #imm12 | 0.082 | 0.082 | 8.50 | richer sum_constant | - | 0 | `b10004c6` core::array::following+48 |
| ORR X, X, #mask | 0.060 | 0.060 | 4.64 | richer bitwise_constant | - | 0 | `b2407fe3` core::panicking::impl-Location::text+1184 |
| STRB W, [X, #uimm12] | 0.059 | 0.059 | 4.81 | richer moves | - | 0 | `39000006` core::char::impl-char::encode_utf8+652 |
| STR W, [X, #uimm12] | 0.053 | 0.053 | 5.34 | richer moves | - | 0 | `b9000006` core::char::impl-char::to_digit+68 |
| STRH W, [X, X] | 0.052 | 0.052 | 1.86 | richer moves | - | 0 | `78316ba6` std::fs::extended::status+840 |
| LDRH W, [X, X] | 0.044 | 0.044 | 1.61 | richer moves | - | 0 | `78716ba6` std::fs::extended::status+848 |
| ADD X, X, X, SXTX | 0.035 | 0.035 | 2.55 | richer sum_extended | - | 0 | `8b30e026` _low_func::regs::words+208 |
| ANDS X, X, #mask | 0.034 | 0.034 | 2.50 | richer bitwise_constant | - | 0 | `f26700e7` core::array::from_fn.thunk+112 |
| ADD X, X, #imm12, LSL #12 | 0.032 | 0.032 | 2.57 | richer sum_constant | - | 0 | `91400426` types::items::Items::impl-Drop::drop+200 |
| LDURH W, [X, #simm9] | 0.024 | 0.019 | 1.81 | ldr | is_load | 19 | `785883a6` core::panicking::append_number+140 |
| MSUB X, X, X, X | 0.023 | 0.023 | 2.16 | msub | - | 0 | `9b039a02` core::char::encode+192 |
| UDIV X, X, X | 0.022 | 0.022 | 2.13 | udiv | - | 0 | `9ac308d0` core::char::encode+188 |
| STURH W, [X, #simm9] | 0.019 | 0.018 | 1.56 | str | is_store | 1 | `781983a6` core::panicking::append_number+144 |
| BR X | 0.018 | 0.000 | 2.30 | br | is_br | 100 | `d61f00c0` core::panicking::failure+88 |
| ADR X, label | 0.017 | 0.017 | 2.28 | adr | - | 0 | `100000c3` core::panicking::failure+68 |
| ORR X, X, X | 0.015 | 0.000 | 1.09 | logic | is_orr | 80 | `aa1100c6` core::char::ascii::impl-u8::is_ascii_alphanumeric+76 |
| FMOV X, D | 0.013 | 0.000 | 0.30 | fmov_from_d | is_from_double | 99 | `9e660006` core::num::impl-f64::abs+28 |
| LSLV X, X, X | 0.012 | 0.000 | 1.08 | shift_by | is_shift | 0 | `9ac32042` core::array::from_fn+204 |
| BLR X | 0.012 | 0.012 | 0.97 | richer call_register | - | 0 | `d63f00c0` core::array::from_fn+480 |
| STP Q, Q, [SP, #imm7] | 0.011 | 0.011 | 0.41 | richer pair_vector | - | 0 | `ad0207e0` _map_pages+20 |
| LDP Q, Q, [SP, #imm7] | 0.011 | 0.011 | 0.41 | richer pair_vector | - | 0 | `ad4207e0` _map_pages+56 |
| LDRH W, [X, #uimm12] | 0.010 | 0.010 | 0.89 | richer moves | - | 0 | `79400026` core::hash::impl-Hash-for-u16::hash+92 |
| EOR X, X, X | 0.010 | 0.000 | 0.36 | logic | is_eor | 36 | `ca0300c6` core::hash::fold::impl-FoldHasher::mix_two+116 |
| SBCS X, X, X | 0.009 | 0.000 | 0.29 | sum | is_sbcs | 0 | `fa020063` core::num::long::product_overflows_i128+156 |
| LSRV X, X, X | 0.007 | 0.000 | 0.42 | shift_by | is_shift | 0 | `9ac324c6` core::panicking::impl-Location::text+996 |
| SBFM X, X (low bits) | 0.006 | 0.000 | 0.62 | sbfm | is_sbfm | 100 | `93401cc6` core::hash::hasher::Hasher::write_i8+40 |
| STRH W, [X, #uimm12] | 0.006 | 0.006 | 0.69 | richer moves | - | 0 | `79001006` core::panicking::append_number+204 |
| UBFM X, X (LSR) | 0.006 | 0.006 | 0.19 | richer field | - | 0 | `d346fc21` core::hash::fold::impl-Hasher-for-FoldHasher::write_u128+112 |
| STP X, X, [SP, #imm7] | 0.005 | 0.005 | 0.41 | richer pair | - | 0 | `a90153f3` _main+8 |
| LDP X, X, [SP, #imm7] | 0.005 | 0.005 | 0.41 | richer pair | - | 0 | `a94153f3` _main+212 |
| ORR W, WZR, W | 0.005 | 0.005 | 0.36 | richer bitwise | - | 0 | `2a1003e6` core::sync::atomic::plain::impl-Atomic-u32::store+112 |
| ADCS X, X, X | 0.004 | 0.000 | 0.16 | sum | is_adcs | 37 | `ba050042` core::time::impl-Duration::as_millis+168 |
| LDR X, [SP, #uimm12] | 0.004 | 0.004 | 0.50 | richer moves | - | 0 | `f94003e6` std::sys::darwin::read::adapter+176 |
| SUBS X, X, #imm12, LSL #12 | 0.003 | 0.003 | 0.41 | richer sum_constant | - | 0 | `f14038df` core::char::impl-char::from_u32+148 |
| UBFM X, X (LSL) | 0.003 | 0.003 | 0.15 | richer field | - | 0 | `d37df021` core::hash::fold::impl-Hasher-for-FoldHasher::write_u128+124 |
| FMOV D, X | 0.003 | 0.000 | 0.09 | fmov_to_d | is_to_xmm | 96 | `9e6700c0` core::num::impl-f64::abs+56 |
| DMB ISH | 0.002 | 0.002 | 0.08 | richer barrier | - | 0 | `d5033bbf` _table_6+76 |
| STUR X, [SP, #simm9] | 0.001 | 0.001 | 0.07 | str | - | 0 | `f81f83e3` core::num::remainder::product_mod+272 |
| LDUR X, [SP, #simm9] | 0.001 | 0.001 | 0.07 | ldr | - | 0 | `f85f83e3` core::num::remainder::product_mod+328 |
| SBFM X, X (ASR) | 0.001 | 0.001 | 0.10 | richer field | - | 0 | `937ffca5` core::hash::fold::impl-Hasher-for-FoldHasher::write_u128+76 |
| UMULH X, X, X | 0.001 | 0.000 | 0.12 | umulh | is_umulh | 0 | `9bc47cd0` core::time::impl-Duration::as_millis+92 |
| CLZ X, X | 0.001 | 0.000 | 0.09 | clz | is_clz | 98 | `dac01226` core::num::direct::impl-usize::trailing_zeros+52 |
| CFINV | 0.001 | 0.000 | 0.07 | cfinv | is_cfinv | 100 | `d500401f` core::num::remainder::product_mod+496 |
| CSINV X, X, X, cond | 0.000 | 0.000 | 0.02 | richer select | - | 0 | `da9f73f0` core::num::impl-f64::is_nan+56 |
| AXFLAG | 0.000 | 0.000 | 0.02 | richer flags_of_floats | - | 0 | `d500405f` core::num::impl-f64::is_nan+60 |
| RMIF X, #shift, #mask | 0.000 | 0.000 | 0.02 | richer set_flags | - | 0 | `ba000609` core::num::impl-f64::is_nan+64 |
| FCMP D, D | 0.000 | 0.000 | 0.02 | fcmp | is_compare | 100 | `1e612000` core::num::impl-f64::is_nan+52 |
| STR W, [SP, #uimm12] | 0.000 | 0.000 | 0.03 | richer moves | - | 0 | `b90003e0` std::sys::darwin::close::adapter+164 |
| LDR W, [SP, #uimm12] | 0.000 | 0.000 | 0.03 | richer moves | - | 0 | `b94003e6` std::sys::darwin::close::adapter+168 |
| CASAL X, X, [X] | 0.000 | 0.000 | 0.02 | casal | - | 0 | `c8f0fc02` core::sync::atomic::plain::impl-Atomic-u64::exchange+120 |
| ADDS X, X, #imm12, LSL #12 | 0.000 | 0.000 | 0.03 | richer sum_constant | - | 0 | `b14200c6` heap::alloc::padding+248 |
| SDIV X, X, X | 0.000 | 0.000 | 0.03 | sdiv | is_sdiv | 0 | `9ac30cd0` arm64_encode::imm::words+148 |
| SWPAL X, X, [X] | 0.000 | 0.000 | 0.02 | swpal | - | 0 | `f8e68010` core::sync::atomic::plain::impl-Atomic-u64::store+104 |
| STP Q, Q, [X, #imm7] | 0.000 | 0.000 | 0.00 | richer pair_vector | - | 0 | `ad007c1e` rattle_copy+224 |
| RBIT X, X | 0.000 | 0.000 | 0.01 | rbit | is_rbit | 100 | `dac000d1` core::num::direct::impl-usize::trailing_zeros+48 |
| LDAR W, [X] | 0.000 | 0.000 | 0.01 | richer load_acquire | - | 0 | `88dffc06` core::sync::keyed_once::impl-EntryOnce-Entry-K-T::filled+144 |
| FMOV W, S | 0.000 | 0.000 | 0.01 | fmov_from_s | is_from_single | 100 | `1e260006` core::num::impl-MaybeNan-f32::mul_add+92 |
| FCMP S, S | 0.000 | 0.000 | 0.01 | fcmp | is_compare | 100 | `1e212000` core::num::floats::impl-f32-2::is_finite+80 |
| STLR X, [X] | 0.000 | 0.000 | 0.01 | richer store_release | - | 0 | `c89ffc01` core::sync::atomic::plain::impl-Atomic-u64::store+124 |
| LDP Q, Q, [X, #imm7] | 0.000 | 0.000 | 0.00 | richer pair_vector | - | 0 | `ad407c3e` rattle_copy+220 |
| CNT 8B, 8B | 0.000 | 0.000 | 0.01 | cnt_8b | - | 0 | `0e205a10` core::num::wide::impl-u128::count_ones+56 |
| ADDV B, 8B | 0.000 | 0.000 | 0.01 | addv_8b | - | 0 | `0e31ba10` core::num::wide::impl-u128::count_ones+60 |
| CASAL W, W, [X] | 0.000 | 0.000 | 0.01 | casal | - | 0 | `88f0fc02` core::sync::keyed_once::impl-EntryOnce-Entry-K-T::fill+376 |
| SUBS W, W, W | 0.000 | 0.000 | 0.01 | richer sum | - | 0 | `6b1000df` core::sync::keyed_once::impl-EntryOnce-Entry-K-T::fill+380 |
| STLR W, [X] | 0.000 | 0.000 | 0.01 | richer store_release | - | 0 | `889ffc01` core::sync::keyed_once::impl-EntryOnce-Entry-K-T::fill+616 |
| LDADDAL X, X, [X] | 0.000 | 0.000 | 0.01 | ldaddal | - | 0 | `f8e60010` ore::sync::atomic::plain::impl-Atomic-usize-2::fetch_add+104 |
| ASRV X, X, X | 0.000 | 0.000 | 0.01 | shift_by | is_shift | 0 | `9ac328c6` runtime::macos_arm64::encode::adr+116 |
| STRB W, [SP, #uimm12] | 0.000 | 0.000 | 0.01 | richer moves | - | 0 | `390023e6` antt::facade::add_stored_interface::adapter+164 |
| SWPAL W, W, [X] | 0.000 | 0.000 | 0.01 | swpal | - | 0 | `b8e68010` core::sync::atomic::plain::impl-Atomic-u32::store+108 |
| LDADDAL W, W, [X] | 0.000 | 0.000 | 0.01 | ldaddal | - | 0 | `b8e60010` core::sync::atomic::plain::impl-Atomic-u32-2::fetch_add+108 |
| FSUB D, D, D | 0.000 | 0.000 | 0.01 | arithmetic | is_float | 100 | `1e613800` core::num::casts::to_u128+336 |
| FADD D, D, D | 0.000 | 0.000 | 0.01 | arithmetic | is_float | 100 | `1e612800` core::num::floats::impl-f64::round+92 |
| LDRB W, [SP, #uimm12] | 0.000 | 0.000 | 0.01 | richer moves | - | 0 | `394003e6` antt::facade::binds_elsewhere::adapter+180 |
| SUB X, X, #imm12 (SP), LSL #12 | 0.000 | 0.000 | 0.01 | richer sum_constant_at | - | 0 | `d14007ff` _table_0+12 |
| ADD X, X, X | 0.000 | 0.000 | 0.00 | sum | is_add | 0 | `8b1100c6` core::num::casts::to_u128+280 |
| FMUL D, D, D | 0.000 | 0.000 | 0.01 | arithmetic | is_float | 100 | `1e610800` core::num::remainder::remainder_f64+736 |
| SCVTF D, X | 0.000 | 0.000 | 0.00 | scvtf | is_of_int | 100 | `9e6200c0` core::num::remainder::remainder_f64+652 |
| SWPALB W, W, [X] | 0.000 | 0.000 | 0.00 | swpal | - | 0 | `38e68010` core::sync::atomic::plain::impl-Atomic-bool::store+108 |
| FCVTZS X, D | 0.000 | 0.000 | 0.00 | fcvtzs | is_to_int | 100 | `9e780006` core::num::casts::to_u128+264 |
| FCMEQ D, D, D | 0.000 | 0.000 | 0.00 | richer equal_floats | - | 0 | `5e60e419` core::num::casts::to_u128+284 |
| AND X, X, X | 0.000 | 0.000 | 0.00 | logic | - | 0 | `8a1000c6` core::num::casts::to_u128+292 |
| BIC X, X, X | 0.000 | 0.000 | 0.00 | richer bitwise | - | 0 | `8a300231` core::num::casts::to_u128+300 |
| FRINTZ D, D | 0.000 | 0.000 | 0.00 | single | is_float | 100 | `1e65c020` core::num::floats::impl-f64::round+108 |
| LDARB W, [X] | 0.000 | 0.000 | 0.00 | richer load_acquire | - | 0 | `08dffc06` core::sync::atomic::plain::impl-Atomic-bool::load+88 |
| FADD S, S, S | 0.000 | 0.000 | 0.00 | arithmetic | is_float | 100 | `1e212800` simplify::values::floats::singles+388 |
| FSUB S, S, S | 0.000 | 0.000 | 0.00 | arithmetic | is_float | 100 | `1e213800` simplify::values::floats::singles+460 |
| FMUL S, S, S | 0.000 | 0.000 | 0.00 | arithmetic | is_float | 100 | `1e210800` simplify::values::floats::singles+532 |
| FDIV D, D, D | 0.000 | 0.000 | 0.00 | arithmetic | is_float | 100 | `1e611800` simplify::values::floats::doubles+680 |
| DUP 2D, D[i] | 0.000 | 0.000 | 0.00 | dup_2d | is_dup | 0 | `4e08041e` rattle_fill+24 |
| FMADD S, S, S, S | 0.000 | 0.000 | 0.00 | fmadd | is_fused | 100 | `1f020020` core::num::impl-MaybeNan-f32::mul_add+88 |
| FMADD D, D, D, D | 0.000 | 0.000 | 0.00 | fmadd | is_fused | 100 | `1f420020` core::num::impl-MaybeNan-f64::mul_add+76 |
| FSQRT D, D | 0.000 | 0.000 | 0.00 | single | is_float | 100 | `1e61c020` core::num::impl-MaybeNan-f64::sqrt+48 |
| FCVT D, S | 0.000 | 0.000 | 0.00 | fcvt | is_convert | 100 | `1e22c000` core::num::casts::impl-FloatCast-f64-for-f32::cast+48 |
| FCVT S, D | 0.000 | 0.000 | 0.00 | fcvt | is_convert | 100 | `1e624000` core::num::casts::impl-FloatCast-f32-for-f64::cast+44 |
| FRINTM D, D | 0.000 | 0.000 | 0.00 | single | is_float | 100 | `1e654020` core::num::floats::impl-f64::floor+68 |
| FRINTP D, D | 0.000 | 0.000 | 0.00 | single | is_float | 100 | `1e64c020` core::num::floats::impl-f64::ceil+68 |
| FRINTN D, D | 0.000 | 0.000 | 0.00 | single | is_float | 100 | `1e644020` core::num::floats::impl-f64::round_ties_even+68 |
| STLRB W, [X] | 0.000 | 0.000 | 0.00 | richer store_release | - | 0 | `089ffc01` core::sync::atomic::plain::impl-Atomic-bool::store+128 |
| ISB SY | 0.000 | 0.000 | 0.00 | richer barrier | - | 0 | `d5033fdf` os::lock::word::barge+156 |
| FDIV S, S, S | 0.000 | 0.000 | 0.00 | arithmetic | is_float | 100 | `1e211800` simplify::values::floats::singles+692 |
| SCVTF S, X | 0.000 | 0.000 | 0.00 | scvtf | is_of_int | 100 | `9e2200c0` interpreter::language::floats::nearest+480 |
| CBNZ X, label | 0.000 | 0.000 | 0.00 | branch_nonzero | - | 0 | `b5000040` _main+84 |
| AND W, W, #mask | 0.000 | 0.000 | 0.00 | richer bitwise_constant | - | 0 | `12001cc0` _main+204 |
| BRK #imm16 | 0.000 | 0.000 | 0.00 | no step | - | 0 | `d4200000` _overflow+0 |
| ADD X, X, #imm12 (SP), LSL #12 | 0.000 | 0.000 | 0.00 | richer sum_constant_at | - | 0 | `914067e6` _enter+124 |

### Shipped Quick, generated

| form | words % | without theorem % | in functions, at least % | meaning | theorem | proved encoder % | example |
|---|--:|--:|--:|---|---|--:|---|
| LDR X, [SP, #uimm12] | 9.643 | 9.643 | 82.33 | richer moves | - | 0 | `f94007f3` os::thread_local::destroy_all+64 |
| ORR X, XZR, X | 8.822 | 0.000 | 95.15 | logic | is_orr | 58 | `aa0003e4` bootstrap::main+32 |
| STR X, [SP, #uimm12] | 7.352 | 7.352 | 82.79 | richer moves | - | 0 | `f90007f3` os::thread_local::destroy_all+28 |
| MOVZ X, #imm16 | 6.312 | 0.052 | 95.21 | movz | is_movz | 97 | `d2800050` bootstrap::main+40 |
| B.cond label | 5.626 | 5.356 | 99.37 | branch_if | is_branch_if | 5 | `5400004a` os::thread_local::destroy_all+8 |
| ADD X, X, #imm12 (SP) | 4.554 | 4.554 | 95.15 | add_stack | - | 0 | `910003fd` os::thread_local::destroy_all+20 |
| NOP | 4.460 | 0.000 | 95.72 | hint | is_nop | 100 | `d503201f` os::thread_local::destroy_all+60 |
| ADD X, X, #imm12 | 3.838 | 3.838 | 76.77 | richer sum_constant | - | 0 | `91000063` os::thread_local::destroy_all+40 |
| ANDS X, X, X | 3.564 | 0.000 | 87.03 | logic | is_ands | 85 | `ea02005f` os::thread_local::destroy_all+52 |
| B label | 3.442 | 3.235 | 98.43 | branch | is_division, is_skip | 6 | `143c3711` os::thread_local::destroy_all+12 |
| LDR X, [X, #uimm12] | 3.392 | 3.392 | 79.92 | richer moves | - | 0 | `f9400062` os::thread_local::destroy_all+48 |
| BL label | 3.045 | 3.045 | 91.20 | richer call | - | 0 | `943a70d9` bootstrap::main+28 |
| SUBS X, X, X | 2.932 | 0.000 | 98.60 | sum | is_subs | 1 | `eb1b00df` os::thread_local::destroy_all+4 |
| UBFM X, X (low bits) | 2.727 | 0.000 | 75.06 | ubfm | is_ubfm | 91 | `d3401ce7` bootstrap::main+384 |
| EOR X, X, X | 1.730 | 0.000 | 69.58 | logic | is_eor | 4 | `ca010021` alloc::vec::impl-Drop-for-Vec-T-A::drop+40 |
| SUBS W, W, W | 1.393 | 1.393 | 49.40 | richer sum | - | 0 | `6b10007f` heap::abandoned::visits::look+356 |
| STR Q, [X, #uimm12] | 1.386 | 1.386 | 14.90 | richer moves_vector | - | 0 | `3d800220` core::panicking::impl-Location::text+132 |
| UBFM X, X (LSL) | 1.333 | 1.333 | 58.60 | richer field | - | 0 | `d37ff842` heap::alloc::kept::keep+332 |
| LDR X, [X, X, LSL #log] | 1.146 | 1.146 | 40.80 | richer moves | - | 0 | `f8677a22` heap::local::deallocate+128 |
| RET X | 1.129 | 1.129 | 99.99 | richer return | - | 0 | `d65f03c0` os::thread_local::destroy_all+76 |
| LDR Q, [X, #uimm12] | 1.126 | 1.126 | 15.48 | richer moves_vector | - | 0 | `3dc00220` core::panicking::impl-Location::text+124 |
| FMOV D, X | 1.063 | 0.000 | 11.98 | fmov_to_d | is_to_xmm | 46 | `9e670077` heap::alloc::kept::keep+92 |
| LDP X, X, [SP], #imm7 | 1.052 | 1.052 | 95.14 | richer pair | - | 0 | `a8c17bfd` os::thread_local::destroy_all+72 |
| STR X, [X, #uimm12] | 1.048 | 1.048 | 40.73 | richer moves | - | 0 | `f9000061` os::thread_local::destroy_all+96 |
| SUB X, X, #imm12 (SP) | 0.960 | 0.960 | 94.10 | richer sum_constant_at | - | 0 | `d10083e6` os::thread_local::destroy_all+0 |
| ADD X, X, X, UXTX #n | 0.960 | 0.960 | 42.41 | richer sum_extended | - | 0 | `8b276c63` heap::alloc::kept::keep+428 |
| ORR X, X, X, LSL #n | 0.935 | 0.935 | 4.75 | richer bitwise | - | 0 | `aa110484` core::cmp::blocks::has_in_lanes+128 |
| UBFM X, X (LSR) | 0.873 | 0.873 | 34.61 | richer field | - | 0 | `d341fc63` heap::alloc::kept::keep+284 |
| UBFM X, X (field) | 0.873 | 0.873 | 4.75 | richer field | - | 0 | `d3471e04` core::cmp::blocks::has_in_lanes+120 |
| ANDS W, W, W | 0.855 | 0.855 | 55.09 | richer bitwise | - | 0 | `6a02005f` heap::local::deallocate+248 |
| INS S[i], S[j] | 0.569 | 0.569 | 4.23 | richer put_lane | - | 0 | `6e044418` pool::task::collect_outputs+164 |
| STR X, [X, X, LSL #log] | 0.537 | 0.537 | 24.48 | richer moves | - | 0 | `f8277a33` heap::local::deallocate+276 |
| ZIP1 2D, 2D, 2D | 0.518 | 0.518 | 9.97 | richer shuffle | - | 0 | `4ed63800` pool::task::make_slots+296 |
| UBFM W, W (LSL) | 0.517 | 0.517 | 20.53 | richer field | - | 0 | `53081c11` cli::finish+244 |
| STP X, X, [SP, #imm7]! | 0.498 | 0.498 | 95.15 | richer pair | - | 0 | `a9bf7bfd` os::thread_local::destroy_all+16 |
| MADD X, X, X, XZR | 0.497 | 0.000 | 30.11 | madd | is_mul | 56 | `9b117c21` alloc::vec::impl-Drop-for-Vec-T-A::drop+84 |
| CSEL X, X, X, cond | 0.486 | 0.000 | 27.25 | csel | is_csel | 69 | `9a822102` heap::alloc::kept::slots_below+204 |
| SUBS W, W, W, LSL #n | 0.481 | 0.481 | 18.14 | richer sum | - | 0 | `6b10623f` cli::finish+248 |
| MOVK X, #imm16 | 0.460 | 0.000 | 13.30 | movk | is_movk | 98 | `f2ffe008` cli::finish+164 |
| MOVN X, #imm16 | 0.440 | 0.440 | 27.67 | richer move_wide | - | 0 | `92800013` os::thread_local::destroy_all+32 |
| SUB X, X, #imm12 | 0.438 | 0.438 | 32.99 | sub_immediate | - | 0 | `d1000442` heap::local::deallocate+288 |
| LDR W, [SP, #uimm12] | 0.433 | 0.433 | 17.54 | richer moves | - | 0 | `b94013f0` heap::local::finding::lend_in_either+280 |
| ADRP X, page | 0.413 | 0.413 | 32.80 | richer page_address | - | 0 | `90000003` os::thread_local::destroy_all+36 |
| ORR X, X, X | 0.386 | 0.000 | 18.86 | logic | is_orr | 10 | `aa010042` heap::local::free_slowly+628 |
| ADDS X, X, X | 0.360 | 0.000 | 24.85 | sum | is_adds | 7 | `ab1c0063` os::thread_local::destroy_all+44 |
| ORR X, X, #mask | 0.356 | 0.356 | 26.22 | richer bitwise_constant | - | 0 | `b27417f0` alloc::alloc::give_back+52 |
| FMOV X, D | 0.314 | 0.000 | 6.59 | fmov_from_d | is_from_double | 42 | `9e6602e3` heap::alloc::kept::keep+124 |
| ORR 16B, 16B, 16B | 0.271 | 0.271 | 9.07 | richer whole | - | 0 | `4ea01c03` core::str::chars::impl-Chars::count+112 |
| BFM X, X (insert at 0) | 0.262 | 0.000 | 19.33 | bfm | is_bfm | 88 | `b3401e24` heap::local::deallocate+60 |
| CSINC W, W, W, cond | 0.262 | 0.262 | 21.19 | richer select | - | 0 | `1a9f87f1` heap::local::deallocate+56 |
| ADD W, W, W, LSL #n | 0.253 | 0.253 | 24.77 | richer sum | - | 0 | `0b0463f0` heap::local::free_slowly+56 |
| ADD X, X, X, LSL #n | 0.244 | 0.244 | 10.42 | richer sum | - | 0 | `8b000e31` heap::local::free_slowly+356 |
| LDUR X, [X, #simm9] | 0.241 | 0.167 | 2.21 | ldr | is_load | 30 | `f85c03a0` core::panicking::abort_at+80 |
| LDR W, [X, X] | 0.218 | 0.218 | 14.60 | richer moves | - | 0 | `b8706a21` pool::chunk::map_in_order+168 |
| LDR W, [X, #uimm12] | 0.214 | 0.214 | 15.25 | richer moves | - | 0 | `b9400280` std::io::shared_stream::impl-Stream-2::write_all+616 |
| LDRB W, [X, X] | 0.213 | 0.213 | 18.15 | richer moves | - | 0 | `38706a22` heap::local::deallocate+244 |
| LDRB W, [X, #uimm12] | 0.192 | 0.192 | 14.15 | richer moves | - | 0 | `3941ce81` heap::local::free_slowly+608 |
| ANDS X, X, #mask | 0.160 | 0.160 | 14.46 | richer bitwise_constant | - | 0 | `f2400c63` heap::alloc::kept::keep+248 |
| UMOV X, D[i] | 0.125 | 0.000 | 4.75 | umov_d | is_umov | 0 | `4e083c10` core::cmp::blocks::has_in_lanes+116 |
| ADD X, X, X, UXTX | 0.124 | 0.124 | 12.49 | richer sum_extended | - | 0 | `8b256080` heap::local::free_slowly+256 |
| LDRB W, [SP, #uimm12] | 0.112 | 0.112 | 8.09 | richer moves | - | 0 | `3944d7e4` core::panicking::impl-Location::text+376 |
| ADD X, X, X | 0.106 | 0.000 | 5.84 | sum | is_add | 10 | `8b010231` heap::local::new+388 |
| STR X, [X, X] | 0.105 | 0.105 | 6.14 | richer moves | - | 0 | `f83f6a30` heap::local::free_slowly+364 |
| STR W, [SP, #uimm12] | 0.095 | 0.095 | 9.48 | richer moves | - | 0 | `b90023f0` std::fmt::formatter::impl-Formatter-W::repeat+224 |
| STUR X, [X, #simm9] | 0.094 | 0.094 | 1.57 | str | is_store | 0 | `f81e03a6` core::panicking::abort_at+32 |
| LDAR X, [X] | 0.090 | 0.090 | 10.65 | richer load_acquire | - | 0 | `c8dffc46` heap::alloc::kept::keep+64 |
| LDR W, [X, X, LSL #log] | 0.087 | 0.087 | 9.19 | richer moves | - | 0 | `b86278c2` _link::elf::format::put_u32s+92 |
| LDR X, [X, X] | 0.079 | 0.079 | 4.77 | richer moves | - | 0 | `f8716ba6` core::panicking::abort_at+768 |
| LSRV X, X, X | 0.079 | 0.000 | 7.54 | shift_by | is_shift | 7 | `9ad324e7` heap::local::deallocate+84 |
| CMEQ 16B, 16B, 16B | 0.071 | 0.071 | 4.86 | richer lanewise | - | 0 | `6e228c00` core::cmp::blocks::has_in_lanes+108 |
| UMULH X, X, X | 0.064 | 0.000 | 5.28 | umulh | is_umulh | 0 | `9bc47cd0` core::panicking::append_number+92 |
| CFINV | 0.064 | 0.000 | 8.00 | cfinv | is_cfinv | 100 | `d500401f` heap::vacant::shrink+48 |
| SUBS X, X, #imm12 | 0.060 | 0.060 | 5.88 | richer sum_constant | - | 0 | `f10000df` core::panicking::abort_at+180 |
| STRB W, [X, X] | 0.054 | 0.054 | 4.37 | richer moves | - | 0 | `38316810` heap::segment::unmap+40 |
| STRB W, [X, #uimm12] | 0.047 | 0.047 | 4.70 | richer moves | - | 0 | `3901c830` heap::local::retire+232 |
| ADDS X, X, #imm12 | 0.045 | 0.045 | 5.42 | richer sum_constant | - | 0 | `b100c042` core::panicking::append_number+132 |
| STRB W, [SP, #uimm12] | 0.037 | 0.037 | 3.58 | richer moves | - | 0 | `390223f0` cli::finish+192 |
| STR W, [X, #uimm12] | 0.034 | 0.034 | 3.73 | richer moves | - | 0 | `b9002050` std::io::shared_stream::impl-Stream::enter+332 |
| STR W, [X, X, LSL #log] | 0.033 | 0.033 | 4.75 | richer moves | - | 0 | `b8257aa2` arm64_encode::imm::materialize+316 |
| CLZ X, X | 0.033 | 0.000 | 3.53 | clz | is_clz | 71 | `dac01042` heap::hints::mark_all+108 |
| ADD X, X, #imm12 (SP), LSL #12 | 0.032 | 0.032 | 0.34 | richer sum_constant_at | - | 0 | `914007ff` runtime::macos_arm64::object+6256 |
| RBIT X, X | 0.032 | 0.000 | 4.80 | rbit | is_rbit | 0 | `dac00262` heap::hints::mark_all+104 |
| LDADDAL X, X, [X] | 0.031 | 0.031 | 3.71 | ldaddal | - | 0 | `f8e60070` heap::abandoned::visits::look+208 |
| EOR 16B, 16B, 16B | 0.030 | 0.030 | 2.91 | richer whole | - | 0 | `6e201c00` std::collections::hash_map::impl-RawMap-K-V-3::insert+320 |
| ADD X, X, #imm12, LSL #12 | 0.027 | 0.027 | 2.11 | richer sum_constant | - | 0 | `91400c42` heap::abandoned::visits::look+284 |
| UDF #imm16 | 0.021 | 0.021 | 3.90 | no step | - | 100 | `00000000` core::panicking::abort_at+888 |
| ADR X, label | 0.019 | 0.019 | 2.77 | adr | - | 0 | `10000068` cli::disk::remove_old+932 |
| BR X | 0.019 | 0.000 | 2.77 | br | is_br | 100 | `d61f0100` cli::disk::remove_old+940 |
| ADD X, X, X, UXTX (SP) | 0.018 | 0.018 | 0.13 | richer sum_extended | - | 0 | `8b2563e2` core::panicking::append_number+1292 |
| LDRH W, [X, #uimm12] | 0.018 | 0.018 | 0.91 | richer moves | - | 0 | `79404854` std::io::shared_stream::impl-Stream::enter+304 |
| FMOV S, W | 0.018 | 0.018 | 1.72 | richer float_of_word | - | 0 | `1e270082` core::cmp::blocks::has_in_lanes+100 |
| LDAR W, [X] | 0.017 | 0.017 | 2.85 | richer load_acquire | - | 0 | `88dffc66` heap::abandoned::visits::look+308 |
| DUP 16B, B[i] | 0.017 | 0.017 | 1.65 | richer repeat | - | 0 | `4e010442` core::cmp::blocks::has_in_lanes+104 |
| EXTR X, X, X, #lsb (ROR) | 0.015 | 0.015 | 0.95 | extr | - | 0 | `93c8c108` base::name::impl-Clone-for-Name::clone+96 |
| CASAL W, W, [X] | 0.014 | 0.014 | 1.26 | casal | - | 0 | `88f0fc83` heap::hints::mark+248 |
| UDIV X, X, X | 0.013 | 0.013 | 1.36 | udiv | - | 0 | `9ac808d0` heap::local::deallocate+172 |
| MSUB X, X, X, X | 0.013 | 0.013 | 1.36 | msub | - | 0 | `9b089a02` heap::local::deallocate+176 |
| CSINC X, X, X, cond | 0.013 | 0.000 | 0.31 | csinc | is_csinc | 0 | `9a9f27f0` _link::layout::impl-Layout-a::address+1772 |
| LSRV W, W, W | 0.012 | 0.012 | 2.08 | richer shift_by | - | 0 | `1ac22463` heap::abandoned::visits::look+340 |
| STR W, [X, X] | 0.012 | 0.012 | 0.84 | richer moves | - | 0 | `b8216883` std::fmt::formatter::impl-Formatter-W::put_each+444 |
| LDR X, [SP, X] | 0.012 | 0.012 | 0.15 | richer moves | - | 0 | `f8716bf3` cli::steps::object+160 |
| LSLV X, X, X | 0.012 | 0.000 | 1.06 | shift_by | is_shift | 3 | `9ac220c4` heap::local::free_slowly+144 |
| SBFM X, X (low bits) | 0.009 | 0.000 | 0.81 | sbfm | is_sbfm | 95 | `93407ce7` std::sys::macos::failed+36 |
| ORR W, WZR, W | 0.009 | 0.009 | 1.68 | richer bitwise | - | 0 | `2a1003e6` std::io::shared_stream::impl-Stream-2::write_all+344 |
| AND 16B, 16B, 16B | 0.008 | 0.008 | 1.59 | richer whole | - | 0 | `4e201ef7` std::collections::hash_map::impl-RawMap-K-V-3::insert+684 |
| BIC 16B, 16B, 16B | 0.008 | 0.008 | 1.58 | richer whole | - | 0 | `4e781f3a` std::collections::hash_map::impl-RawMap-K-V-3::insert+700 |
| EOR X, X, #mask | 0.007 | 0.007 | 0.81 | richer bitwise_constant | - | 0 | `d2400084` pool::queue::impl-State::lend_place+24 |
| UBFM W, W (LSR) | 0.007 | 0.007 | 0.57 | richer field | - | 0 | `53067c42` core::char::encode+152 |
| BLR X | 0.007 | 0.007 | 1.00 | richer call_register | - | 0 | `d63f00c0` os::thread_local::destroy_all+116 |
| STR X, [SP, X] | 0.006 | 0.006 | 0.20 | richer moves | - | 0 | `f8316bf3` cli::steps::object+40 |
| LDADDAL W, W, [X] | 0.005 | 0.005 | 1.01 | ldaddal | - | 0 | `b8e60050` pool::queue::impl-Queue::shut_down+264 |
| STRH W, [X, #uimm12] | 0.005 | 0.005 | 0.37 | richer moves | - | 0 | `79004848` std::io::shared_stream::impl-Stream::enter+312 |
| STRH W, [X, X] | 0.004 | 0.004 | 0.20 | richer moves | - | 0 | `782468a3` std::fmt::derived::end_field+156 |
| LDRH W, [SP, #uimm12] | 0.004 | 0.004 | 0.56 | richer moves | - | 0 | `79403be4` base::name::impl-Name::new+140 |
| SWPAL W, W, [X] | 0.004 | 0.004 | 0.67 | swpal | - | 0 | `b8e68270` std::io::shared_stream::impl-Stream-2::write_all+340 |
| ADCS X, X, X | 0.004 | 0.000 | 0.29 | sum | is_adcs | 100 | `ba020042` mir::pack::impl-Pack-a-for-u128::write+948 |
| CCMP X, X, #nzcv, cond | 0.004 | 0.004 | 0.29 | ccmp | - | 0 | `fa483042` mir::pack::impl-Pack-a-for-u128::write+952 |
| SUB X, X, X | 0.004 | 0.004 | 0.29 | sum | - | 0 | `cb080051` mir::pack::impl-Pack-a-for-u128::write+956 |
| ADC X, X, X | 0.004 | 0.004 | 0.29 | richer sum_carry | - | 0 | `9a1f00c6` mir::pack::impl-Pack-a-for-u128::write+964 |
| SUB X, X, #imm12 (SP), LSL #12 | 0.004 | 0.004 | 0.35 | richer sum_constant_at | - | 0 | `d14007e6` runtime::macos_arm64::object+0 |
| LDRH W, [X, X] | 0.003 | 0.003 | 0.34 | richer moves | - | 0 | `78706a20` runtime::macos_arm64::object+5412 |
| STRH W, [SP, #uimm12] | 0.003 | 0.003 | 0.33 | richer moves | - | 0 | `790013e8` core::panicking::append_number+60 |
| LDADDAL X, X, [SP] | 0.003 | 0.003 | 0.49 | ldaddal | - | 0 | `f8e603f0` pool::task::run_slots+160 |
| STUR X, [SP, #simm9] | 0.002 | 0.002 | 0.25 | str | - | 0 | `f80543f0` cli::disk::begin_executable+756 |
| LDUR X, [SP, #simm9] | 0.002 | 0.002 | 0.12 | ldr | - | 0 | `f84bc3e2` borrowck::witnesses::evidence::read_header+588 |
| ADD X, X, X, UXTX #n (SP) | 0.002 | 0.002 | 0.22 | richer sum_extended | - | 0 | `8b226bf1` arm64_encode::imm::materialize+384 |
| SBFM X, X (ASR) | 0.002 | 0.002 | 0.13 | richer field | - | 0 | `937ffc21` pool::queue::impl-Queue::take_place_back+140 |
| EXTR W, W, W, #lsb (ROR) | 0.001 | 0.001 | 0.03 | richer extract | - | 0 | `138540a5` borrowck::facts::places::impl-Facts::add_child+372 |
| SWPAL X, X, [X] | 0.001 | 0.001 | 0.14 | swpal | - | 0 | `f8e68070` heap::alloc::kept::keep+436 |
| CSINV X, X, X, cond | 0.001 | 0.001 | 0.05 | richer select | - | 0 | `da9f73f0` interpreter::language::value::impl-Value::bits+1096 |
| AXFLAG | 0.001 | 0.001 | 0.05 | richer flags_of_floats | - | 0 | `d500405f` interpreter::language::value::impl-Value::bits+1100 |
| RMIF X, #shift, #mask | 0.001 | 0.001 | 0.05 | richer set_flags | - | 0 | `ba000609` interpreter::language::value::impl-Value::bits+1104 |
| FCMP D, D | 0.001 | 0.000 | 0.05 | fcmp | is_compare | 79 | `1e602000` interpreter::language::value::impl-Value::bits+1092 |
| ADD W, W, W | 0.001 | 0.001 | 0.12 | richer sum | - | 0 | `0b100063` _lower::erasure::adding::impl-Erasure::intern+2600 |
| STLR X, [X] | 0.001 | 0.001 | 0.11 | richer store_release | - | 0 | `c89ffc46` heap::local::free_lent+324 |
| STR Q, [SP, #uimm12] | 0.001 | 0.001 | 0.17 | richer moves_vector | - | 0 | `3d8003e0` mir::pending::impl-Pending-a::are_sound+36 |
| SUB W, W, W | 0.001 | 0.001 | 0.14 | richer sum | - | 0 | `4b100063` borrowck::families::projections::promise_of+476 |
| STURB W, [X, #simm9] | 0.001 | 0.001 | 0.08 | str | - | 0 | `381603a6` core::slice::sort::unstable::quicksort+236 |
| LDR Q, [SP, #uimm12] | 0.001 | 0.001 | 0.11 | richer moves_vector | - | 0 | `3dc003f7` std::collections::btree_map::shifting::raise_chunks+396 |
| STLR W, [X] | 0.001 | 0.001 | 0.12 | richer store_release | - | 0 | `889ffc86` heap::hints::mark+204 |
| ADDS X, X, #imm12, LSL #12 | 0.001 | 0.001 | 0.07 | richer sum_constant | - | 0 | `b1400463` heap::alloc::impl-Heaps::allocate_zeroed+124 |
| FCVT D, S | 0.001 | 0.000 | 0.06 | fcvt | is_convert | 93 | `1e22c000` interpreter::language::value::impl-Value::bits+1080 |
| SUBS X, X, X, UXTX (SP) | 0.001 | 0.001 | 0.09 | richer sum_extended | - | 0 | `eb3b63ff` alloc::vec::buffer::deallocate_in+280 |
| STRB W, [SP, X] | 0.001 | 0.001 | 0.04 | richer moves | - | 0 | `38226be4` encoding::checksum::padded+96 |
| AND W, W, W | 0.001 | 0.001 | 0.04 | richer bitwise | - | 0 | `0a1000e7` object::group::measure_first+468 |
| LDRH W, [X, X, LSL #log] | 0.000 | 0.000 | 0.05 | richer moves | - | 0 | `786278c2` _link::elf::format::put_u16s+92 |
| LDURB W, [X, #simm9] | 0.000 | 0.000 | 0.06 | ldr | - | 0 | `385603a6` core::slice::sort::unstable::quicksort+248 |
| UMAX 16B, 16B, 16B | 0.000 | 0.000 | 0.02 | richer lanewise | - | 0 | `6e226463` core::str::chars::impl-Chars::count+116 |
| LDURH W, [X, #simm9] | 0.000 | 0.000 | 0.03 | ldr | is_load | 35 | `78401282` types::head::impl-Encode-for-Head::encode+1348 |
| CASAL X, X, [X] | 0.000 | 0.000 | 0.05 | casal | - | 0 | `c8f0fc43` heap::alloc::kept::keep+112 |
| LDARB W, [X] | 0.000 | 0.000 | 0.06 | richer load_acquire | - | 0 | `08dffc26` cli::steps::link_inputs+1516 |
| STUR W, [X, #simm9] | 0.000 | 0.000 | 0.02 | str | - | 0 | `b8002263` driver::error::Error::impl-Clone::clone+260 |
| STUR W, [SP, #simm9] | 0.000 | 0.000 | 0.06 | str | - | 0 | `b80a23f0` driver::passes::made_up::claim+664 |
| FCVT S, D | 0.000 | 0.000 | 0.03 | fcvt | is_convert | 100 | `1e624000` interpreter::language::floats::impl-Float::choose_bits+308 |
| LDUR W, [X, #simm9] | 0.000 | 0.000 | 0.03 | ldr | is_load | 17 | `b8402260` cli::messages::compile::compile_error+240 |
| CNT 8B, 8B | 0.000 | 0.000 | 0.03 | cnt_8b | - | 0 | `0e205b18` core::str::chars::impl-Chars::count+416 |
| ADDV B, 8B | 0.000 | 0.000 | 0.03 | addv_8b | - | 0 | `0e31bb18` core::str::chars::impl-Chars::count+420 |
| FMOV W, S | 0.000 | 0.000 | 0.04 | fmov_from_s | is_from_single | 100 | `1e260003` interpreter::language::floats::impl-Float::choose_bits+312 |
| SUB 16B, 16B, 16B | 0.000 | 0.000 | 0.01 | richer lanewise | - | 0 | `6e228400` core::str::chars::impl-Chars::count+92 |
| STLRB W, [X] | 0.000 | 0.000 | 0.05 | richer store_release | - | 0 | `089ffce6` driver::imports::impl-Imported::header+188 |
| LDRB W, [SP, X] | 0.000 | 0.000 | 0.03 | richer moves | - | 0 | `38716be3` driver::constants::resolve_and_compute+10968 |
| ORR W, W, W | 0.000 | 0.000 | 0.03 | richer bitwise | - | 0 | `2a100063` heap::local::finding::lend_in_either+284 |
| STR W, [SP, X] | 0.000 | 0.000 | 0.03 | richer moves | - | 0 | `b8316bf0` driver::passes::bodies::impl-Solved-a::elaborate+576 |
| DUP 2D, D[i] | 0.000 | 0.000 | 0.01 | dup_2d | is_dup | 0 | `4e080463` syntax::view::blocks::may_start_item+272 |
| ADD X, X, X, SXTX | 0.000 | 0.000 | 0.02 | richer sum_extended | - | 0 | `8b30e042` object::relocation::fill+848 |
| LSLV W, W, W | 0.000 | 0.000 | 0.02 | richer shift_by | - | 0 | `1ac120c1` heap::hints::mark+88 |
| MOVI 2D, #mask | 0.000 | 0.000 | 0.01 | richer fill | - | 0 | `6f00e402` core::num::remainder::remainder_f64+2096 |
| UQSUB 16B, 16B, 16B | 0.000 | 0.000 | 0.00 | richer lanewise | - | 0 | `6e222c21` core::slice::ascii::runs::change_case+100 |
| ADD 16B, 16B, 16B | 0.000 | 0.000 | 0.00 | richer lanewise | - | 0 | `4e228421` core::slice::ascii::runs::change_case+116 |
| CLZ W, W | 0.000 | 0.000 | 0.02 | richer turn | - | 0 | `5ac01000` heap::hints::scan+164 |
| REV X, X | 0.000 | 0.000 | 0.01 | richer turn | - | 0 | `dac00c42` macho::sign::put_u64s+96 |
| UDIV W, W, W | 0.000 | 0.000 | 0.01 | richer quotient | - | 0 | `1ac808d0` borrowck::facts::places::impl-Facts::add_child+484 |
| MSUB W, W, W, W | 0.000 | 0.000 | 0.01 | richer product | - | 0 | `1b089a02` borrowck::facts::places::impl-Facts::add_child+488 |
| STURH W, [X, #simm9] | 0.000 | 0.000 | 0.01 | str | - | 0 | `78001268` ir::rvalue::impl-crate-pack-Pack-a-for-VectorOp-a::read+2072 |
| STRH W, [X, X, LSL #log] | 0.000 | 0.000 | 0.01 | richer moves | - | 0 | `78347a63` borrowck::loans::wide::impl-Wide::add_local+236 |
| SCVTF D, X | 0.000 | 0.000 | 0.01 | scvtf | is_of_int | 100 | `9e620042` core::num::remainder::remainder_f64+2100 |
| RBIT W, W | 0.000 | 0.000 | 0.01 | richer turn | - | 0 | `5ac00000` heap::hints::scan+160 |
| FRINTZ D, D | 0.000 | 0.000 | 0.01 | single | is_float | 100 | `1e65c000` interpreter::language::casts::whole+244 |
| FMUL D, D, D | 0.000 | 0.000 | 0.00 | arithmetic | is_float | 67 | `1e630842` core::num::remainder::remainder_f64+2112 |
| FSUB D, D, D | 0.000 | 0.000 | 0.00 | arithmetic | is_float | 33 | `1e783800` interpreter::language::operators::float_binary+812 |
| SWPALB W, W, [X] | 0.000 | 0.000 | 0.01 | swpal | - | 0 | `38e68070` _link_prune::index::impl-Index-a::search_from+428 |
| FCVTZS X, D | 0.000 | 0.000 | 0.00 | fcvtzs | is_to_int | 100 | `9e780002` interpreter::language::floats::truncate+180 |
| FCMEQ D, D, D | 0.000 | 0.000 | 0.00 | richer equal_floats | - | 0 | `5e60e419` interpreter::language::floats::truncate+200 |
| AND X, X, X | 0.000 | 0.000 | 0.00 | logic | - | 0 | `8a100042` interpreter::language::floats::truncate+208 |
| BIC X, X, X | 0.000 | 0.000 | 0.00 | richer bitwise | - | 0 | `8a300231` interpreter::language::floats::truncate+216 |
| STURH W, [SP, #simm9] | 0.000 | 0.000 | 0.01 | str | - | 0 | `780093e3` sses::typing::check_number::closure-1::FnOnce::call_once+104 |
| SUBS X, X, #imm12, LSL #12 | 0.000 | 0.000 | 0.00 | richer sum_constant | - | 0 | `f14020df` alloc::vec::buffer::resize+124 |
| FADD D, D, D | 0.000 | 0.000 | 0.00 | arithmetic | is_float | 0 | `1e782800` interpreter::language::operators::float_binary+676 |
| SCVTF S, X | 0.000 | 0.000 | 0.00 | scvtf | is_of_int | 50 | `9e220000` interpreter::language::casts::rounded_value+788 |
| ISB SY | 0.000 | 0.000 | 0.00 | richer barrier | - | 0 | `d5033fdf` os::lock::word::barge+36 |
| REV W, W | 0.000 | 0.000 | 0.00 | richer turn | - | 0 | `5ac00842` macho::sign::put_u32s+96 |
| MADD W, W, W, WZR | 0.000 | 0.000 | 0.00 | richer product | - | 0 | `1b107c63` x64_backend::memory::repeat::write_each+372 |
| FDIV D, D, D | 0.000 | 0.000 | 0.00 | arithmetic | is_float | 0 | `1e781800` interpreter::language::operators::float_binary+1084 |
| FMADD S, S, S, S | 0.000 | 0.000 | 0.00 | fmadd | is_fused | 100 | `1f041465` interpreter::language::operators::mul_add_value+480 |
| FMADD D, D, D, D | 0.000 | 0.000 | 0.00 | fmadd | is_fused | 100 | `1f410c03` interpreter::language::operators::mul_add_value+500 |
| FSQRT D, D | 0.000 | 0.000 | 0.00 | single | is_float | 100 | `1e61c021` interpreter::language::operators::float_unary+1164 |
| FRINTM D, D | 0.000 | 0.000 | 0.00 | single | is_float | 100 | `1e654021` interpreter::language::operators::float_unary+1388 |
| FRINTP D, D | 0.000 | 0.000 | 0.00 | single | is_float | 100 | `1e64c021` interpreter::language::operators::float_unary+1420 |
| FRINTN D, D | 0.000 | 0.000 | 0.00 | single | is_float | 100 | `1e644021` interpreter::language::operators::float_unary+1496 |
| SUB X, X, #imm12, LSL #12 | 0.000 | 0.000 | 0.00 | richer sum_constant | - | 0 | `d1400694` e::copies::impl-ToAsciiCase-for-a-u8::to_ascii_lowercase+108 |
| LDR W, [SP, X, LSL #log] | 0.000 | 0.000 | 0.00 | richer moves | - | 0 | `b8637be5` olve::scope::witness::impl-Scope-a::is_from_other_header+624 |
| LDUR W, [SP, #simm9] | 0.000 | 0.000 | 0.00 | ldr | - | 0 | `b84123e2` resolve::scope::witness::impl-Scope-a::assume_needed+500 |

### Experimental O3, generated

| form | words % | without theorem % | in functions, at least % | meaning | theorem | proved encoder % | example |
|---|--:|--:|--:|---|---|--:|---|
| MOVN X, #imm16 | 29.388 | 29.388 | 84.94 | richer move_wide | - | 0 | `928020f1` core::cmp::scalars::impl-Runs-for-u64::partial_order+624 |
| LDR X, [X, X] | 14.148 | 14.148 | 79.98 | richer moves | - | 0 | `f8716ba1` core::cmp::scalars::impl-Runs-for-u64::partial_order+720 |
| STR X, [X, X] | 13.230 | 13.230 | 80.61 | richer moves | - | 0 | `f8316ba6` core::cmp::scalars::impl-Runs-for-u64::partial_order+628 |
| B label | 4.943 | 3.922 | 100.00 | branch | is_division, is_skip | 21 | `14e3950b` mp::scalars::impl-PartialOrd-for-u64::partial_cmp_in_bulk+20 |
| MOVZ X, #imm16 | 4.005 | 0.022 | 96.23 | movz | is_movz | 99 | `d2800006` p::scalars::impl-PartialOrd-for-u64::partial_cmp_in_bulk+228 |
| NOP | 3.425 | 0.000 | 98.92 | hint | is_nop | 100 | `d503201f` p::scalars::impl-PartialOrd-for-u64::partial_cmp_in_bulk+108 |
| LDUR X, [X, #simm9] | 3.327 | 3.296 | 99.37 | ldr | is_load | 1 | `f85e83a6` mp::scalars::impl-PartialOrd-for-u64::partial_cmp_in_bulk+60 |
| SUBS X, X, #imm12 | 3.284 | 3.284 | 97.06 | richer sum_constant | - | 0 | `f10040df` mp::scalars::impl-PartialOrd-for-u64::partial_cmp_in_bulk+96 |
| B.cond label | 2.531 | 2.133 | 100.00 | branch_if | is_branch_if | 16 | `5400004a` mp::scalars::impl-PartialOrd-for-u64::partial_cmp_in_bulk+16 |
| LDR X, [X, #uimm12] | 2.268 | 2.268 | 90.05 | richer moves | - | 0 | `f9400026` core::cmp::scalars::impl-Runs-for-u64::partial_order+124 |
| STUR X, [X, #simm9] | 1.531 | 1.530 | 99.83 | str | is_store | 0 | `f81e03a6` mp::scalars::impl-PartialOrd-for-u64::partial_cmp_in_bulk+32 |
| SUB X, X, #imm12 | 1.255 | 1.255 | 100.00 | sub_immediate | - | 0 | `d10243a6` cmp::scalars::impl-PartialOrd-for-u64::partial_cmp_in_bulk+8 |
| ADDS X, X, X | 1.224 | 0.000 | 79.98 | sum | is_adds | 9 | `ab030021` core::cmp::scalars::impl-Runs-for-u64::partial_order+120 |
| CSINC W, W, W, cond | 1.128 | 1.128 | 90.77 | richer select | - | 0 | `1a9f27e6` p::scalars::impl-PartialOrd-for-u64::partial_cmp_in_bulk+100 |
| BL label | 0.948 | 0.948 | 94.08 | richer call | - | 0 | `9400001f` p::scalars::impl-PartialOrd-for-u64::partial_cmp_in_bulk+212 |
| STR X, [X, #uimm12] | 0.903 | 0.903 | 72.18 | richer moves | - | 0 | `f9001406` alloc::alloc::take_zeroed+2424 |
| SUBS X, X, X | 0.860 | 0.000 | 100.00 | sum | is_subs | 69 | `eb1100df` core::cmp::scalars::impl-Runs-for-u64::partial_order+164 |
| ORR X, XZR, X | 0.840 | 0.000 | 99.79 | logic | is_orr | 88 | `aa0003e6` mp::scalars::impl-PartialOrd-for-u64::partial_cmp_in_bulk+28 |
| UBFM X, X (low bits) | 0.767 | 0.000 | 83.19 | ubfm | is_ubfm | 100 | `d3407cc6` core::cmp::scalars::impl-Runs-for-u64::partial_order+1000 |
| ANDS X, X, X | 0.730 | 0.000 | 56.55 | logic | is_ands | 78 | `ea0600df` core::cmp::blocks::pass_equal#507f92685ba13145+524 |
| SUB X, X, #imm12, LSL #12 | 0.712 | 0.712 | 16.51 | richer sum_constant | - | 0 | `d1400ba6` mir::pending::is_accepted#8861810715095576+8 |
| ADD X, X, #imm12 | 0.647 | 0.647 | 84.05 | richer sum_constant | - | 0 | `91000026` core::cmp::scalars::impl-Runs-for-u64::partial_order+676 |
| MADD X, X, X, XZR | 0.560 | 0.000 | 74.98 | madd | is_mul | 79 | `9b117cc6` alloc::alloc::take_zeroed+1256 |
| STRB W, [X, X] | 0.541 | 0.541 | 41.81 | richer moves | - | 0 | `38316ba6` core::cmp::scalars::impl-Runs-for-u64::partial_order+956 |
| UBFM X, X (LSL) | 0.521 | 0.521 | 58.50 | richer field | - | 0 | `d37df063` core::cmp::scalars::impl-Runs-for-u64::partial_order+116 |
| STR W, [X, X] | 0.484 | 0.484 | 42.80 | richer moves | - | 0 | `b8316ba6` std::sys::macos::status+2680 |
| LDR W, [X, X] | 0.446 | 0.446 | 37.09 | richer moves | - | 0 | `b8716ba6` std::sys::macos::status+2536 |
| UDF #imm16 | 0.411 | 0.411 | 72.60 | no step | - | 100 | `00000000` core::cmp::scalars::impl-Runs-for-u64::partial_order+1092 |
| ADD X, X, #imm12 (SP) | 0.370 | 0.370 | 100.00 | add_stack | - | 0 | `910003fd` cmp::scalars::impl-PartialOrd-for-u64::partial_cmp_in_bulk+4 |
| CSEL X, X, X, cond | 0.352 | 0.000 | 66.97 | csel | is_csel | 99 | `9a863066` core::cmp::blocks::pass_equal#507f92685ba13145+100 |
| MOVK X, #imm16 | 0.350 | 0.000 | 19.17 | movk | is_movk | 100 | `f2bffbf1` heap::alloc::impl-Heaps::map+548 |
| ADDS X, X, #imm12 | 0.339 | 0.339 | 67.85 | richer sum_constant | - | 0 | `b10004c6` core::cmp::scalars::impl-Runs-for-u64::partial_order+980 |
| LDR W, [X, #uimm12] | 0.312 | 0.312 | 41.72 | richer moves | - | 0 | `b9402026` heap::allocate_first+900 |
| LDRB W, [X, X] | 0.303 | 0.303 | 39.62 | richer moves | - | 0 | `38716ba6` core::cmp::scalars::impl-Runs-for-u64::partial_order+1100 |
| EOR X, X, X | 0.271 | 0.000 | 30.97 | logic | is_eor | 42 | `ca060000` heap::lent::hand_back+652 |
| ORR X, X, #mask | 0.232 | 0.232 | 34.56 | richer bitwise_constant | - | 0 | `b2407fe1` heap::run::free_left+2692 |
| LDRB W, [X, #uimm12] | 0.214 | 0.214 | 44.92 | richer moves | - | 0 | `3941c826` alloc::alloc::take_zeroed+1568 |
| UBFM X, X (LSR) | 0.163 | 0.163 | 11.31 | richer field | - | 0 | `d341fcc6` core::str::impl-RefStr-a::is_ascii+452 |
| SUB X, X, #imm12 (SP) | 0.145 | 0.145 | 52.44 | richer sum_constant_at | - | 0 | `d10043ff` alloc::alloc::take_zeroed+364 |
| SUBS X, X, X, UXTX (SP) | 0.144 | 0.144 | 51.56 | richer sum_extended | - | 0 | `eb3b63ff` alloc::alloc::take_zeroed+368 |
| ORR X, X, X | 0.134 | 0.000 | 31.69 | logic | is_orr | 10 | `aa1f00c6` heap::abandoned::visits::put+2864 |
| ADRP X, page | 0.116 | 0.116 | 45.26 | richer page_address | - | 0 | `90000006` alloc::alloc::take_zeroed+128 |
| LDP X, X, [SP], #imm7 | 0.111 | 0.111 | 99.98 | richer pair | - | 0 | `a8c17bfd` p::scalars::impl-PartialOrd-for-u64::partial_cmp_in_bulk+264 |
| RET X | 0.111 | 0.111 | 99.98 | richer return | - | 0 | `d65f03c0` p::scalars::impl-PartialOrd-for-u64::partial_cmp_in_bulk+268 |
| EOR X, X, #mask | 0.100 | 0.100 | 39.75 | richer bitwise_constant | - | 0 | `d24000c6` core::cmp::blocks::pass_equal#507f92685ba13145+520 |
| LDRH W, [X, X] | 0.087 | 0.087 | 14.82 | richer moves | - | 0 | `78716ba6` heap::allocate_first+1072 |
| LDUR W, [X, #simm9] | 0.086 | 0.085 | 27.97 | ldr | is_load | 2 | `b85903a6` std::io::shared_stream::impl-Stream-2::keep+340 |
| STR W, [X, #uimm12] | 0.069 | 0.069 | 24.87 | richer moves | - | 0 | `b9002006` heap::allocate_first+1136 |
| ADCS X, X, X | 0.066 | 0.000 | 25.36 | sum | is_adcs | 4 | `ba010042` std::string::impl-From-str-for-String::from+404 |
| STRH W, [X, X] | 0.065 | 0.065 | 15.09 | richer moves | - | 0 | `78316ba6` heap::allocate_first+1028 |
| MSUB X, X, X, X | 0.064 | 0.064 | 27.08 | msub | - | 0 | `9b039a02` alloc::alloc::take_zeroed+1108 |
| UDIV X, X, X | 0.064 | 0.064 | 26.89 | udiv | - | 0 | `9ac308d0` alloc::alloc::take_zeroed+1104 |
| STRB W, [X, #uimm12] | 0.063 | 0.063 | 21.14 | richer moves | - | 0 | `3901d006` heap::abandoned::visits::tidy+344 |
| LSRV X, X, X | 0.061 | 0.000 | 17.46 | shift_by | is_shift | 0 | `9ac324c6` heap::run::free_left+2076 |
| STP X, X, [SP, #imm7]! | 0.056 | 0.056 | 100.00 | richer pair | - | 0 | `a9bf7bfd` cmp::scalars::impl-PartialOrd-for-u64::partial_cmp_in_bulk+0 |
| LDURB W, [X, #simm9] | 0.047 | 0.047 | 26.29 | ldr | - | 0 | `385783a6` p::scalars::impl-PartialOrd-for-u64::partial_cmp_in_bulk+220 |
| STURB W, [X, #simm9] | 0.042 | 0.042 | 20.50 | str | - | 0 | `381713a6` p::scalars::impl-PartialOrd-for-u64::partial_cmp_in_bulk+224 |
| STUR W, [X, #simm9] | 0.041 | 0.041 | 25.09 | str | is_store | 0 | `b81203a6` os::lock::contend+704 |
| ADR X, label | 0.036 | 0.036 | 16.33 | adr | - | 0 | `100000c3` std::fmt::integer::show#a789f7689e3166d6+100 |
| BR X | 0.036 | 0.000 | 16.33 | br | is_br | 100 | `d61f00c0` std::fmt::integer::show#a789f7689e3166d6+120 |
| ANDS X, X, #mask | 0.035 | 0.035 | 18.71 | richer bitwise_constant | - | 0 | `f26ba8c6` heap::run::free_left+76 |
| SBCS X, X, X | 0.030 | 0.000 | 10.12 | sum | is_sbcs | 0 | `fa010042` heap::lent::hand_back+624 |
| UMULH X, X, X | 0.023 | 0.000 | 11.87 | umulh | is_umulh | 0 | `9bc37cd0` heap::alloc::kept::take_roomy+516 |
| LSLV X, X, X | 0.020 | 0.000 | 8.19 | shift_by | is_shift | 0 | `9ac320c6` alloc::alloc::take_zeroed+1152 |
| LDAR X, [X] | 0.016 | 0.016 | 12.81 | richer load_acquire | - | 0 | `c8dffc06` alloc::alloc::take_zeroed+3416 |
| CLZ X, X | 0.015 | 0.000 | 10.50 | clz | is_clz | 100 | `dac01226` heap::abandoned::visits::put+2876 |
| BFM X, X (insert at 0) | 0.014 | 0.000 | 2.28 | bfm | is_bfm | 100 | `b3401e21` types::items::id_lists::listings::writing::in_columns+1368 |
| RBIT X, X | 0.013 | 0.000 | 9.77 | rbit | is_rbit | 100 | `dac000d1` heap::abandoned::visits::put+2872 |
| STR X, [SP, #uimm12] | 0.013 | 0.013 | 7.46 | richer moves | - | 0 | `f90003e6` cli::steps::interface+2608 |
| STP X, X, [X, #imm7] | 0.012 | 0.012 | 21.92 | richer pair | - | 0 | `a93e03a1` alloc::alloc::impl-Allocator-for-Global::allocate_zeroed+28 |
| LDAR W, [X] | 0.011 | 0.011 | 10.98 | richer load_acquire | - | 0 | `88dffc06` heap::run::free_left+2508 |
| SUBS X, X, #imm12, LSL #12 | 0.009 | 0.009 | 6.16 | richer sum_constant | - | 0 | `f140fcdf` alloc::alloc::take_zeroed+144 |
| LDADDAL X, X, [X] | 0.008 | 0.008 | 7.42 | ldaddal | - | 0 | `f8e60010` heap::abandoned::visits::look+392 |
| SBFM X, X (ASR) | 0.007 | 0.007 | 5.18 | richer field | - | 0 | `937ffc42` pool::queue::impl-Queue::lend_place+192 |
| LDRH W, [X, #uimm12] | 0.007 | 0.007 | 3.74 | richer moves | - | 0 | `79404826` heap::allocate_first+1020 |
| ADD X, X, #imm12, LSL #12 | 0.006 | 0.006 | 3.26 | richer sum_constant | - | 0 | `91400c26` cli::steps::open_for_codegen+324 |
| FMOV D, X | 0.005 | 0.000 | 2.59 | fmov_to_d | is_to_xmm | 53 | `9e6700c0` interpreter::language::casts::constant_value+12284 |
| LDURH W, [X, #simm9] | 0.005 | 0.004 | 3.11 | ldr | is_load | 30 | `785403a6` core::slice::words::first_place+396 |
| SBFM X, X (low bits) | 0.005 | 0.000 | 5.73 | sbfm | is_sbfm | 100 | `93407cc6` std::sys::macos::raw::write+132 |
| CASAL W, W, [X] | 0.004 | 0.004 | 3.33 | casal | - | 0 | `88f0fc02` heap::run::free_left+2768 |
| SUBS W, W, W | 0.004 | 0.004 | 3.33 | richer sum | - | 0 | `6b1000df` heap::run::free_left+2772 |
| STRH W, [X, #uimm12] | 0.003 | 0.003 | 2.61 | richer moves | - | 0 | `79004806` heap::allocate_first+1076 |
| FMOV X, D | 0.003 | 0.000 | 2.61 | fmov_from_d | is_from_double | 14 | `9e660202` heap::alloc::kept::take_roomy+544 |
| CNT 8B, 8B | 0.002 | 0.002 | 2.59 | cnt_8b | - | 0 | `0e205a10` heap::alloc::kept::take_roomy+536 |
| ADDV B, 8B | 0.002 | 0.002 | 2.59 | addv_8b | - | 0 | `0e31ba10` heap::alloc::kept::take_roomy+540 |
| BLR X | 0.002 | 0.002 | 2.44 | richer call_register | - | 0 | `d63f00c0` pool::queue::Queue::impl-Drop::drop+520 |
| STUR X, [SP, #simm9] | 0.002 | 0.002 | 0.70 | str | - | 0 | `f81f83e3` types::items::id_lists::listings::writing::in_columns+2576 |
| LDUR X, [SP, #simm9] | 0.002 | 0.002 | 0.70 | ldr | - | 0 | `f85f83e3` types::items::id_lists::listings::writing::in_columns+2632 |
| STURH W, [X, #simm9] | 0.002 | 0.002 | 2.62 | str | is_store | 0 | `781383a6` core::slice::words::first_place+400 |
| ORR W, WZR, W | 0.002 | 0.002 | 3.72 | richer bitwise | - | 0 | `2a0003e0` core::num::bits::impl-u32::scatter+28 |
| CFINV | 0.001 | 0.000 | 0.70 | cfinv | is_cfinv | 100 | `d500401f` types::items::id_lists::listings::writing::in_columns+2800 |
| LDADDAL W, W, [X] | 0.001 | 0.001 | 2.08 | ldaddal | - | 0 | `b8e60010` pool::queue::impl-Queue::open+1268 |
| FCMP D, D | 0.001 | 0.000 | 0.16 | fcmp | is_compare | 100 | `1e612000` interpreter::language::casts::constant_value+12428 |
| CSINV X, X, X, cond | 0.001 | 0.001 | 0.16 | richer select | - | 0 | `da9f73f0` interpreter::language::casts::constant_value+12432 |
| AXFLAG | 0.001 | 0.001 | 0.16 | richer flags_of_floats | - | 0 | `d500405f` interpreter::language::casts::constant_value+12436 |
| RMIF X, #shift, #mask | 0.001 | 0.001 | 0.16 | richer set_flags | - | 0 | `ba000609` interpreter::language::casts::constant_value+12440 |
| SWPAL W, W, [X] | 0.001 | 0.001 | 1.65 | swpal | - | 0 | `b8e68010` std::io::shared_stream::impl-Stream::enter+668 |
| CASAL X, X, [X] | 0.001 | 0.001 | 0.60 | casal | - | 0 | `c8f0fc02` heap::alloc::kept::keep+152 |
| SWPAL X, X, [X] | 0.001 | 0.001 | 0.84 | swpal | - | 0 | `f8e68010` heap::alloc::kept::take+1604 |
| STLR X, [X] | 0.000 | 0.000 | 0.34 | richer store_release | - | 0 | `c89ffc01` heap::run::free_left+1776 |
| STLR W, [X] | 0.000 | 0.000 | 0.46 | richer store_release | - | 0 | `889ffc01` heap::run::free_left+2696 |
| FMOV W, S | 0.000 | 0.000 | 0.12 | fmov_from_s | is_from_single | 100 | `1e260006` interpreter::language::casts::constant_value+12520 |
| FCVT S, D | 0.000 | 0.000 | 0.12 | fcvt | is_convert | 100 | `1e624000` interpreter::language::casts::constant_value+12516 |
| FCVT D, S | 0.000 | 0.000 | 0.16 | fcvt | is_convert | 100 | `1e22c000` interpreter::language::casts::constant_value+12288 |
| SDIV X, X, X | 0.000 | 0.000 | 0.21 | sdiv | is_sdiv | 0 | `9ac30cd0` assembler::machine::pair_at+152 |
| LDARB W, [X] | 0.000 | 0.000 | 0.19 | richer load_acquire | - | 0 | `08dffc06` cli::steps::load+4140 |
| ADDS X, X, #imm12, LSL #12 | 0.000 | 0.000 | 0.18 | richer sum_constant | - | 0 | `b14200c6` heap::alloc::impl-Heaps::map+972 |
| STLRB W, [X] | 0.000 | 0.000 | 0.11 | richer store_release | - | 0 | `089ffc01` ry::layouts::impl-StoredUnit::load_all#c7c081ead7266537+1520 |
| AND X, X, X | 0.000 | 0.000 | 0.04 | logic | - | 0 | `8a1000c6` rpreter::denotation::expressions::impl-Evaluator::cast+11196 |
| FCVTZS X, D | 0.000 | 0.000 | 0.02 | fcvtzs | is_to_int | 100 | `9e780006` rpreter::denotation::expressions::impl-Evaluator::cast+11168 |
| ADD X, X, X | 0.000 | 0.000 | 0.02 | sum | is_add | 0 | `8b1100c6` rpreter::denotation::expressions::impl-Evaluator::cast+11184 |
| FCMEQ D, D, D | 0.000 | 0.000 | 0.02 | richer equal_floats | - | 0 | `5e60e410` rpreter::denotation::expressions::impl-Evaluator::cast+11188 |
| BIC X, X, X | 0.000 | 0.000 | 0.02 | richer bitwise | - | 0 | `8a300231` rpreter::denotation::expressions::impl-Evaluator::cast+11204 |
| FSUB D, D, D | 0.000 | 0.000 | 0.04 | arithmetic | is_float | 100 | `1e613800` interpreter::language::operators::float_binary+6352 |
| SCVTF D, X | 0.000 | 0.000 | 0.05 | scvtf | is_of_int | 100 | `9e6200c0` interpreter::language::operators::float_binary+18100 |
| ASRV X, X, X | 0.000 | 0.000 | 0.02 | shift_by | is_shift | 0 | `9ac328c6` runtime::macos_arm64::words::impl-Words::finish+1280 |
| FRINTZ D, D | 0.000 | 0.000 | 0.02 | single | is_float | 100 | `1e65c020` preter::denotation::expressions::impl-Evaluator::unary+30368 |
| FADD D, D, D | 0.000 | 0.000 | 0.02 | arithmetic | is_float | 100 | `1e612800` preter::denotation::expressions::impl-Evaluator::unary+30596 |
| SCVTF S, X | 0.000 | 0.000 | 0.04 | scvtf | is_of_int | 100 | `9e2200c0` rpreter::denotation::expressions::impl-Evaluator::cast+24328 |
| SWPALB W, W, [X] | 0.000 | 0.000 | 0.01 | swpal | - | 0 | `38e68010` link_prune::index::impl-Index-a::search+5024 |
| FMUL D, D, D | 0.000 | 0.000 | 0.01 | arithmetic | is_float | 100 | `1e610800` interpreter::language::operators::float_binary+8088 |
| ISB SY | 0.000 | 0.000 | 0.01 | richer barrier | - | 0 | `d5033fdf` os::lock::contend+184 |
| FMADD S, S, S, S | 0.000 | 0.000 | 0.01 | fmadd | is_fused | 100 | `1f020020` eter::denotation::expressions::impl-Evaluator::evaluate+5160 |
| FMADD D, D, D, D | 0.000 | 0.000 | 0.01 | fmadd | is_fused | 100 | `1f420020` eter::denotation::expressions::impl-Evaluator::evaluate+5324 |
| FSQRT D, D | 0.000 | 0.000 | 0.01 | single | is_float | 100 | `1e61c020` preter::denotation::expressions::impl-Evaluator::unary+28840 |
| FRINTM D, D | 0.000 | 0.000 | 0.01 | single | is_float | 100 | `1e654020` preter::denotation::expressions::impl-Evaluator::unary+30436 |
| FRINTP D, D | 0.000 | 0.000 | 0.01 | single | is_float | 100 | `1e64c020` preter::denotation::expressions::impl-Evaluator::unary+30504 |
| FRINTN D, D | 0.000 | 0.000 | 0.01 | single | is_float | 100 | `1e644020` preter::denotation::expressions::impl-Evaluator::unary+30680 |
| FDIV D, D, D | 0.000 | 0.000 | 0.01 | arithmetic | is_float | 100 | `1e611800` interpreter::language::operators::float_binary+9824 |
