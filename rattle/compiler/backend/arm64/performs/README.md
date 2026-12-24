# O3's instructions on ARM64

The original's O3 passes choose, allocate and order x86-shaped instructions, and prove what they do with `exec`. This crate
gives those instructions words of A64, with a proof that the words do what `exec` says. The passes and their proofs stay
as they are. A compiler built with `--proved-quick` uses it for `object -O3` and `build -O3`, and its Quick takes words from it too.

An instruction without words refuses its **whole function**, and so does a flag that is read but can't be supplied, such as PF
after integer arithmetic. The function then goes to Quick, and to the baseline if Quick refuses it as well. `-O3` says which functions, and why. In a proved build, a function that the baseline's proof
doesn't cover either is an error, `Unproved`, so none gets code without a proof.

O3 chooses no vectors of 256 bits here, as if for an x86-64 processor without AVX2: ARM64's registers have 128.

`build.sh --o3` is something else: it has LLVM write the code, and no proof here is about that.

## What is claimed, and what isn't yet

These crates have their theorems here, and together they say that every ARM64 word that O3 writes has a meaning in the
processor's model, and does what the instruction it stands for does:

| Crate | What it says on ARM64 |
| --- | --- |
| `arm64_performs` | the words of an instruction do what `exec` says of it |
| `o3_bytes` | loaded bytes that are `Relocated` do what the function's lines do |
| `o3_emission` | such lines do what O3's last graph means |
| `o3_emit` | what the assembling pass gives is `Relocated`, with every place, flag and relocation right |

`o3_given`, `o3_pipeline` and `o3` say that the code does what the MIR that O3 is given does, through every pass. They are the
original's own files, and are accepted for ARM64 too. The passes on MIR before that [aren't checked for it](../../../../tools/arm64-port/M7/UNCHECKED.md). `backend`, which joins the code of O3, Quick and the baseline
in one program, has a statement about an x86-64 process on Linux, so that isn't checked for ARM64 either.

| File | What it has |
| --- | --- |
| `specs/Shown.antt` | How an ARM64 processor shows the state that `exec` works on, and what it may access |
| `specs/Words.antt` | `words`: an instruction's words, or none |
| `lemmas/Encodes.antt` | `words_are_sound`: whatever has words, they do it |
| `src/lib.rt` | `try_encode`, which writes exactly those words |
| `lemmas/Stepping.antt`, `lemmas/Sites.antt` | What every family uses |
| `../over/.../emission/bytes` | From loaded bytes to `Behaves`, in place of x86-64's |

With those, `assembled_is_emitted` holds here from the same source as on x86-64.

## Families

A family of forms has a file in each of `specs/Forms`, `lemmas` and `src`, so that two people can each add one. `Integers`
is an example with flags, and `Moves` one without. To add one:

1. `specs/Forms/X.antt` gives the words, or `none`, for all arguments of its constructors.
2. `lemmas/X.antt` proves that they are `Sound`: they do what `exec` says, wherever they lie, and each fits in 32 bits.
3. `src/x.rt` returns the same words: up to four, or up to eight as a `Long`. An instruction has room for sixteen.
4. Each constructor gets one line in each of `Words.antt`, `Encodes.antt` and `lib.rt`, and one in `origin` if it changes flags.

## What has words

This list, and any count made from it, says which forms have words. It doesn't say that everything was checked at this commit:
see [Checking it](#checking-it). A count of x86 forms isn't ARM64 code that ran either.

- Moves between registers, 64 and 32 bits, and `movzx` of a register. The last two are `UXTW`, `UXTB` or `UXTH`.
- Constants.
- `add`, `or`, `and`, `sub`, `xor`, `cmp` and `test` on 64 and 32 bits, of a register and a register or a constant, with
  x86's flags but PF, or without flags. `ADD`, `SUB` and `CMP` have room for a constant below 4096. Any other goes in X16
  first, in one or two words.
- `adc` and `sbb` of a register and a register or a constant, on 64 and 32 bits. `sbb` is `SBCS`, as C has CF's opposite. `adc` is
  `ADCS` after a `CFINV`, with another after it where a flag is read later. A line with one has to claim that CF is right before it.
- `cmp` and `test` on 8 and 16 bits, of registers, memory and constants. The operands go to the top of a register of 32
  bits, whose flags are then those of their own width.
- `inc`, `dec`, `neg` and `not` of a register, and `inc` and `dec` of memory, on 64 and 32 bits. x86 keeps CF over `inc` and `dec` and these words don't, so
  a function that reads it after one is refused.
- `add`, `sub`, `and`, `or` and `xor` that write memory, with a register or a constant on the right, and `shl` and `shr` of
  memory by a constant. X17 holds the value between a load and a store. A constant that needs X16 takes the address's
  place there, so the address is worked out again before the store. On 8 and 16 bits, and for the shifts, no later code may
  read a flag: else they are refused.
- `cmp` and `test` on 64 and 32 bits with memory on either side, or with memory and a constant, and the other operations of
  a register with memory. The operand is loaded into X17 first.
- `shl` and `shr` of a register by a constant, on 64 and 32 bits: `EXTR` with zero on one side. Where flags are read the last
  place is a step of its own: a sum with itself on the way up, whose flags are the shift's, and on the way down an `EXTR`
  whose lost digit `RMIF` puts in C. By more than one place x86 leaves OF undefined.
- `imul` of two factors, on 64 and 32 bits, the second in a register or memory, and of a register or memory and a constant. `mul` of 64
  bits, of a register or memory. CF and OF are right after them: the words compare the upper half with what it is when the
  product has room. ZF and SF are undefined on x86, and nothing is claimed of them.
- `div` of 32 bits by a register. X16 has room for all of the dividend. x86 leaves every flag undefined, and nothing is claimed
  of them. Where x86 faults, `exec` gives no result, and neither do these words claim one.
- `div` of 64 bits by a register, with a dividend of 128, in 15 words: the baseline's, with its proof (`lemmas/LongDivision.antt`). Where
  RDX is zero they are a `UDIV`. Otherwise they take 64 steps in a loop.
- `cmov` of a register or memory, on 64 and 32 bits, and `set` of a register, with all 16 conditions.
- `movsx` to 64 bits and `movsxd`, of a register or memory. From memory they take a load and `SXTB`, `SXTH` or `SXTW`, one
  word more than `LDRSW` would.
- `shlx`, `shrx` and `sarx` of a register or memory by a register, on 64 and 32 bits: `LSLV`, `LSRV` and `ASRV`. And `sar` by a constant,
  `ASR`, where no later code reads a flag.
- `bswap` of a register, on 64 and 32 bits: `REV`.
- `lzcnt` and `tzcnt` of a register or memory, on 64 and 32 bits: `CLZ`, and `RBIT` before it. Where later code may read a flag,
  a `CMP` of the source with zero stands before them and a `CCMP` of the count after, for CF and ZF. x86 leaves the other flags undefined.
- `popcnt` of a register or memory, on 64 and 32 bits, where no later code reads a flag. A64 counts ones in a vector register, so the
  number goes by way of V16: `FMOV`, `CNT`, `ADDV` and `FMOV`.
- `blsi`, `blsr` and `andn` of registers, on 64 and 32 bits: `SUB` or `NEG` and then `AND`, and `BIC`. ARM64's words leave the
  flags alone, so these are refused where later code reads one.
- `mulx` of a register or memory, on 64 bits: `UMULH`, `MUL` and a move. `rorx` of a register, on 64 and 32 bits, by some places: `EXTR`.
- `bt` of registers, on 64 and 32 bits: `LSRV`, `RMIF` and `CFINV`. It sets CF, and the other flags are lost, as on x86-64.
- All of these leave the flags alone.
- `lea`, on 64 and 32 bits, with every form of address that loads have. An `ADD` or `SUB` stands where the access would.
- Stores of a constant of 8 to 64 bits. It goes in X17 first, in one or two words. Zero is stored from XZR.
- Loads of 8 to 64 bits that clear what is above, and stores of 8 to 64 bits, with every form of address. X16 takes an
  offset with no room in the access. With an index such an offset has at most 16 bits, or its low half fits in the
  access, as in a table that is a field of something large.
- Moves of 128 bits between vector registers, and from and to memory: `ORR`, `LDUR` and `STUR` of Q registers, with every
  form of address. And `xorps` of a register with itself, which is zero: `EOR`.
- `punpcklqdq` of registers, and `pshufd` with 0xEE, which takes the upper half twice: `ZIP1` and `ZIP2`.
- Sums, differences, products, the lesser, the greater and equality, each by lanes of two vector registers, and `AND`, `ORR`,
  `EOR` and `BIC` of all their bits. Also the lanes of both in turn, `ZIP1` and
  `ZIP2`, and four lanes of 32 bits in any order. A64 has no product and no lesser or greater of 64-bit lanes, and they are refused.
- Shifts of lanes of 32 and 64 bits, each by its own count, left and right without the sign: `USHL`, which looks at a count's lowest
  byte only. Where a count is the lane's size or more, x86 gives zero. So 32-bit lanes take `UMIN` of the count with 32 first, and 64-bit lanes
  are emptied by `UQSUB` with all ones. 64-bit lanes take their counts from a register only.
- `psadbw`, the sums of eight distances between bytes: `UABD` and `UADDLP` three times. `pmuludq`: two `XTN` and `UMULL`. `cvtdq2ps`: `SCVTF`.
- `pmovmskb`: each byte's highest bit, brought together in X16 and X17. And `vpblendvb` where the target is neither source: `SSHR` and `BSL`.
- `movd` and `movq` between a general register and a vector register: `FMOV`.
- Loads and stores of one float, single or double, with every form of address: `LDUR` and `STUR` of S and D registers.
- What gives one float and keeps the first operand's other bits, single and double, from a register: `addss`, `mulss`, `subss`, `divss`,
  `sqrtss`, `roundss` toward zero, down, up and to even, `cvtsi2ss` from 32 and 64 bits, `cvtss2sd` and `cvtsd2ss`, and `vfmadd` with the target as the
  number that is added. The float is made in V16, as A64 clears the rest of the register it writes, and `INS` then puts it into the target.
  The NaN that comes out is ARM64's choice, and `exec` has the same one here (`Arm64.Floats`). It holds where FPCR.DN is 0, as it is when macOS starts a thread.
- Comparisons of two floats in registers, single and double, as two `FCCMP`. x86-64 says "less, equal and unordered" for a NaN, and no single
  comparison of A64's does, so the second one sets those flags where the first found a NaN. ZF, CF and PF are right after it, SF and OF are lost.
- Each of these operations with VEX too, in the same words. VEX differs above bit 128 only, and there no register of A64 stands
  for anything (`lemmas/Coded.antt`).
- Atomic loads and stores of 8 to 64 bits, `LDAR` and `STLR`, and atomic swaps and additions of 32 and 64 bits, `SWPAL` and
  `LDADDAL`. X16 takes the address first. An addition leaves no flag. And `pause`, as `YIELD`.
- Compare-exchange of 32 and 64 bits, in six words after the address: `CASAL` with the expected number in X17, `CMP`, `B.EQ`, and
  where the exchange isn't made `DMB ISHLD` and a move to X0. X86-64 leaves RAX whole where it is made, so X0 isn't `CASAL`'s own.
- `push` and `pop` of a register, through X16, so that X4 may be the register.
- `ud2`, as `UDF #0`. `exec` gives it no result, so any word would do for that. `is_no_instruction` proves that the
  processor's model has no step from this one.
- `ret`, and jumps and calls to an address in a register. A call pushes the return address, as `exec` has it, and then
  goes with `BLR`. `ret` is `RET X16`, after the pop, so the processor predicts where each return goes.
- Jumps and branches to a label of the same function, with all 16 conditions: `specs/Branches.antt`. A branch takes one word
  and reaches 1 MB, or two and reaches as far as a jump, 128 MB. A longer way is refused.
- Calls, jumps and branches to a symbol, and its address in a register: `specs/Symbols.antt`. They take the baseline's
  words. A call has 3, and the last is a `BL`, which reaches 128 MB. The others have 5 or 6. There the last holds how far
  the symbol is from the line's end, and the code loads it, so it relies on code that may be read. That reaches 2 GB. The
  linker fills in the last word, and no stub is allowed. `Relocated` asks for a relocation there and nowhere else, and
  `lemmas/Linking.antt` of `o3_bytes` proves that linking changes only these words, and to what they should be.
  `--far-calls` means the baseline, so O3 has no longer call.
- The address of a label or of the function's constants in a register, as one `ADR`. It reaches 1 MB. Further is refused.
  An entry of a jump table is how far its label is from the table, in 4 bytes, as on x86-64. The jump itself is a load, an
  addition and a jump through a register, which are above. The constants follow the code.

Everything else is refused: other arithmetic on 8 and 16 bits, `adc` and `sbb` with memory, `neg` and `not` of memory, `set` of memory,
`movsx` to 32 bits, `sar` where a flag is read later, `rol` by one place where flags are kept, other multiplication, `div` by memory, `idiv`, operations
of one float from memory, a float as an integer, rounding halves away from zero, other operations on vectors, and atomic updates of 8 and 16 bits.

## How the state is shown

X0 to X15 are `rax` to `r15` by number, so SP is X4, and V0 to V15 are the vector registers. X16 and X17 are free inside
one instruction. N, Z and V are SF, ZF and OF. **C is the opposite of CF**, as after `SUBS`, so `CFINV` follows an
addition. PF is lost.

Only flags that later code reads have to be right. Whoever writes a function claims which those are, from each offset on, and
each line has to show that the claim follows from the next line's (`Flows`). A line that can't has no place in `Relocated`,
so its function is refused. That happens when PF is read after integer arithmetic.

**No flag is known in another function.** The statement about lines (`Behaves`) has a return, a call, and a line that names a
symbol leave every flag undefined on ARM64: see `outside` in `Processor.antt`. By our convention, as by AAPCS64, no flag has a
meaning at a call or a return, and after a call O3's own semantics gives the caller arbitrary flags (`clobber`). So neither
side can rely on one. This is what the statement promises, and it assumes nothing about the processor, which still has some
value in each flag. On x86-64 `outside` leaves the core as it is. The theory of emission is proved with it for both. So
these lines need no flag. A jump to an address in a register does, since it may be to a row of a table, whose code may read
one: before it, a flag that is read anywhere in the function has to be right.

**The pass that writes a function (`encode`, `relocate`) is proved.** What it claims is `Relocated`: every line's words are
where the pass says, each branch, table entry and address reaches its label, no flag that is read later is lost, and there is
a relocation for each symbol and for nothing else. `measure` finds the places and `reading` the flags, but nothing is
claimed of either. `write` holds every line against them, and refuses the function if one is wrong.

The processor may read a byte only where it has the right to read. So a byte that may only be written is no byte of
`exec`'s here. Otherwise no load, nor `ret`, could be proved.

## Not covered

- **Memory order.** These theorems are about one thread. The processor's model runs one and doesn't say in which order other
  threads see accesses. So what is
  proved of an atomic instruction is that it makes the one indivisible access that `exec` makes, with the same result. That
  `LDAR`, `STLR`, `SWPAL`, `LDADDAL`, and `CASAL` with its barrier also order memory as x86-64 does is argued by hand.
  **So the theorems don't catch a compare-exchange without its barrier.** With a `NOP` in its place in the code, the
  specification and the lemma, everything is accepted. That variant is in `prove.py` as `UNORDERED`, and has to be accepted until the order
  is proved. We expect the same of a plain load in the place of `LDAR`, and haven't tried it here.
  These five are all that `sync_words` has, and any other atomic form refuses its function. A new one needs a place in the
  memory model first. The order between threads needs a proof of its own, which is M7.4 and isn't done.
  A wrapper of a shared generic function reads the slot that says whether its table is filled with `LDAR` too. `to_mid`'s
  theorem names that instruction, and refused the plain load that was there at first.
- 13 modules that these crates have on x86-64: [`left_out.tsv`](left_out.tsv) names them. They are about x86's own bytes, such as its patches of
  distances, and files in `over/` stand in for those that O3's emission needs. `prove.py` says `accepted in part` of such a crate, and
  fails if the list differs.

## Checking it

    RATTLE=... ANTT=... performs/prove.py OUT --wrong [--about FILE…]

This proves everything that these theorems need, with no axiom, and has to see 364 wrong variants refused and three others
accepted: two controls, and the exchange without its barrier, which is wrong but which these theorems don't catch. The newer ones haven't all run on GitHub. The 239 that there were first were refused on 24 December 2026, at `184664777` and
`3d5c580ae`, and on GitHub at `5f1f21c37`. **But only 151 of the
refusals show that the variant is wrong**: 63 at the changed function's postcondition, 70 at a claim about what the
instruction does or needs, and 18 at which instruction the word is. The other 88 change a specification or a lemma, and were
refused only because a lemma still spells the old word, which shows nothing. Our first reading missed that. They have been rewritten since, and so have later ones with the same weakness. On a Mac, partly with
the proof store, each was then refused for a reason that shows the mistake, and none was accepted. That reading is ours, and GitHub hasn't run them yet.
[`refused.py`](../refused.py) now judges each refusal, and `prove.py` fails where one shows nothing. It reads one text alone, so it can still take a
refusal that is only about form.

`runs/main.rt` prints what `try_encode` writes, and `runs/compare.py` runs that on this Mac and compares X0 to X15, the
flags and which way each branch goes with C's answers. `runs/memory.rt` and
`runs/memory.py` do the same for loads, stores, addresses and arithmetic with memory, and `runs/symbols.rt` and
`runs/symbols.py` for lines that name a symbol, with the last word filled in by the assembler.

`lemmas/Stepping.antt` is after `performs/lemmas/Stepping.antt` of
[roscopeco/rattle](https://github.com/roscopeco/rattle), commit `da0d20e225849c26dda5ea91d905639adae91786`, Apache-2.0. The
processor's model and the lemmas about its steps, which this rests on, are from there too: see [`../README.md`](../README.md).
