# O3's instructions on ARM64

The original's O3 passes choose, allocate and order x86-shaped instructions, and prove what they do with `exec`. This crate
gives those instructions words of A64, with a proof that the words do what `exec` says. The passes and their proofs stay
as they are. **No build uses it yet.**

An instruction without words refuses its **whole function**. The compiler then has to take that function's code from the
proved baseline. It never falls back to an encoder without a proof, so "O3 is proved" can mean that each function in the
output is proved by one of the two. `try_encode`'s contract says when it refuses: exactly where `words` has none.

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
3. `src/x.rt` returns the same words, up to four.
4. Each constructor gets one line in each of `Words.antt`, `Encodes.antt` and `lib.rt`, and one in `origin` if it changes flags.

## What has words

- Moves between registers, 64 bits.
- Constants.
- `add`, `or`, `and`, `sub`, `xor` and `cmp` of two registers, 64 bits, with x86's flags but PF, or without flags.
- `ret`.

Everything else is refused: other widths, memory, shifts, division, branches, calls, floats, and atomic accesses.

## How the state is shown

X0 to X15 are `rax` to `r15` by number, so SP is X4, and V0 to V15 are the vector registers. X16 and X17 are free inside
one instruction. N, Z and V are SF, ZF and OF. **C is the opposite of CF**, as after `SUBS`, so `CFINV` follows an
addition. PF is lost.

Only flags that later lines read have to be right. So far nothing with words reads one, so `reads_of` is empty.

The processor may read a byte only where it has the right to read. So a byte that may only be written is no byte of
`exec`'s here. Otherwise no load, nor `ret`, could be proved.

## Not covered

- **Memory order.** The model doesn't say in which order other threads see accesses. On x86 a release store is a plain
  store, so its instruction can't be told from one here. When stores get words, a function with an atomic access has to be
  refused before encoding, or its accesses marked.
- The loop that writes a function's instructions, and its labels. `Relocated` says what it has to give, and
  `can_be_relocated` is an example in bytes that `try_encode` wrote.
- Constants in memory, and references to other functions.
- Flags that later lines read. `Behaves` lets `ret` go to any address, so also to a line that reads a flag. A flag that is
  read anywhere in the function therefore has to be right at each `ret`, or the function has to be refused.

## Checking it

    RATTLE=... ANTT=... performs/prove.py OUT --wrong

This proves everything that these theorems need, with no axiom, and sees 12 wrong variants refused and a changed comment
accepted. `runs/main.rt` prints what `try_encode` writes, and `runs/compare.py` runs that on this Mac and compares X0 to X15 and
the flags with C's answers.

`lemmas/Stepping.antt` is after `performs/lemmas/Stepping.antt` of
[roscopeco/rattle](https://github.com/roscopeco/rattle), commit `da0d20e225849c26dda5ea91d905639adae91786`, Apache-2.0. The
processor's model and the lemmas about its steps, which this rests on, are from there too: see [`../README.md`](../README.md).
