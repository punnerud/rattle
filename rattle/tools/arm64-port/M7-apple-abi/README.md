# M7.6 · What C expects of a call on Apple's ARM64

`ANTT=/path/to/antt python3 -B check.py` checks [the rules](src/Lib.antt) for where values go against this Mac's clang.
[beside-c](../../../tests/rattle-mac/beside-c/) runs the rules for registers. This is a spec. **No proof says yet that
[our adapters](../../../compiler/backend/abi/ffi/adapters/src/aapcs.rt) follow it.**

It covers the forms that `extern "C"` has in Rattle: numbers, `bool`, pointers, C function pointers, and `repr(C)` structs and
enums of these, aligned to at most 16. Vectors, `long double`, `__fp16` and C++ classes aren't among them.

## Sources

- **Arm**: [Procedure Call Standard for the Arm 64-bit Architecture](https://github.com/ARM-software/abi-aa/blob/main/aapcs64/aapcs64.rst), release 2026Q3.
- **Apple**: [Writing ARM64 code for Apple platforms](https://developer.apple.com/documentation/xcode/writing-arm64-code-for-apple-platforms), read 2026-12-23. It follows Arm's but for the differences that it lists.
- **clang**: Apple clang 21.0.0, by [gen_table.py](../P4.1/gen_table.py), which reads the assembly of caller and callee.

## Where a value goes

| Rule | Source | Row that shows it |
| --- | --- | --- |
| A number or pointer takes the next of x0 to x7 | Arm C.9 | `ints` |
| A float takes the next of v0 to v7 | Arm C.1 | `floats` |
| One to four floats of one size in a struct take as many v registers, all or none | Arm C.2, C.3 | `F4`, `double6_D3_double` |
| Any other struct up to 16 bytes takes one or two x registers, all or none | Arm C.12, C.13 | `long7_DL_long` |
| **A pair may start at an odd register** | Apple, "Pass arguments to functions correctly". Arm's C.10 rounds up | `int_i128`, `int_A16` |
| After a value that didn't fit, no later one of its kind takes a register | Arm C.3, C.13 | `long7_i128_long` |
| **On the stack a number, a float or an aggregate of floats takes only its own bytes**, at its own alignment | Apple, the same. Arm's C.3, C.5, C.14 and C.16 round up to 8 | `packed_ints`, `packed_floats`, `double8_F3_float` |
| On the stack another struct still takes a multiple of 8 bytes, aligned to 8 or 16 | Arm B.5, C.14. Apple's text doesn't say that structs differ from numbers | `long8_C3_C3` |
| A larger struct is copied by the caller, and the copy's address passed as a number | Arm B.4 | `long8_L3` |
| **Each variadic argument goes on the stack in 8-byte slots**, aligned to 8 or 16 | Apple, "Update code that passes arguments to variadic functions" | `printf_mix`, `variadic_i128` |
| A large variadic struct is still copied, but an aggregate of floats isn't | clang. Apple says only that this stage is as usual | `variadic_L3`, `variadic_D4` |
| A value of no bytes takes nothing | Apple, "Pass arguments to functions correctly" | none: our adapters skip it |
| A result goes where a first argument would, or else where x8 points | Arm, "Result return" | `ret_D4`, `ret_L3` |

## Registers and the stack

| Rule | Source | Checked |
| --- | --- | --- |
| **The caller extends a number of fewer than 32 bits to 32** | Apple, "Pass arguments to functions correctly". Arm leaves it to the callee | Rows; `call_with_noise` |
| The callee extends such a result to 32 bits | clang. Neither document says it | Rows; `give_minus_128` |
| The bits above 32 are anything | Arm, stage C | The same two, which put noise there |
| x19 to x29, sp and the low halves of v8 to v15 are kept | Arm, "General-purpose Registers", "SIMD and Floating-Point registers" | `keeps_registers`, `float-callbacks`. The older encoder has no name for v8 to v15. The proved one has, so `_enter` and the other ways in save them |
| x0 to x17 and the flags may change, also between a call and its target | Arm, the same, and "Use of IP0 and IP1 by the linker" | By `_call_c`, which keeps what our code needs |
| **x18 is never used** | Apple, "Respect the purpose of specific CPU registers" | One program's code has no instruction with it |
| x29 points to a frame record, or a leaf leaves the caller's | Apple, the same | By reading `_call_c` and `_enter` |
| sp is a multiple of 16 at a call | Arm, "The Stack" | The processor faults otherwise |
| The rounding mode is kept | Arm, "SIMD and Floating-Point registers" | `keeps_registers` |
| The 128 bytes below sp stay as they are at a signal | Apple, "Respect the stack's red zone" | Not used: no code of ours keeps anything below sp |

Our adapters extend each small number themselves, whichever side it comes from. So neither the second nor the third row is relied on.

## Wrong rules

`check.py` also puts Arm's rule in place of each of Apple's, and makes a few other changes. AnTT has to refuse a row that the
change makes false. It prints which.
