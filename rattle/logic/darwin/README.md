# libSystem

What this port assumes of the functions that macOS gives programs. On macOS a program calls libSystem and not the
kernel, so this stands where `logic/linux` has the kernel's calls.

`src/` has a module for each function: what its arguments ask for, as numbers, which bytes it reads and writes, and
what it may give back. Nothing there is about registers or MIR. Two sides use the modules:

- `compiler/backend/arm64/darwin/specs/System.antt` says how arm64 code calls them: where the arguments and the result
  are, and what a call keeps.
- The declarations of the standard library's `extern "C"` functions, once they are verified, say how MIR's values are
  those numbers.

A module only says what a proof uses. It says nothing about any other use of the function.

## What is assumed

| # | Function | Assumption |
|---|---|---|
| 1 | `sigaction` | With signal 13, an action of 16 bytes that begins with the number 1 and is zero after that, and no place for the old action: either it gives 0 and SIGPIPE is ignored from then on, or it gives -1. It reads those 16 bytes, and of the program's memory it changes nothing but `errno`. |

The other functions that `System.antt` calls are still described there.

## Checking

`tests/run.py` takes the numbers from `src/` and makes the calls on this Mac. For each module it has wrong
descriptions, and with each of those the same trial has to fail. A trial shows that the function does so here and
now. It doesn't show that it always does.
