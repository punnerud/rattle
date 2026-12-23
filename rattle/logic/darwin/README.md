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
| 1 | `_exit` | It ends the process, whose parent sees the status modulo 256. |
| 2 | `mmap` | For no given place, a size above 0, reading and writing, private pages without a file: either it gives the start of a page of 16 KiB, from which on that many bytes of zeros are the program's and were nobody's before, or it gives -1. |
| 3 | `munmap` | For whole pages: either it gives 0 and they are nobody's, or it gives -1 and they are as before. |
| 4 | `read` | It writes only into the buffer. It gives how many bytes it has read, which are the first ones there, or -1. For 2 GiB or more it gives -1 (`EINVAL`), says its manual page, and so it did in our trials on macOS 26. Nothing here relies on that. |
| 5 | `write` | It reads only the buffer. It gives how many bytes it has written, which are the first ones there, or -1. For 2 GiB or more, as `read`. |
| 6 | `sched_yield` | It comes back. |
| 7 | `os_sync_wait_on_address` | For 4 bytes in this process: the thread sleeps only if they hold the value, and with no gap between the look and the sleep. It may wake for no reason. It needs macOS 14.4. |
| 8 | `os_sync_wake_by_address_any` and `_all` | For 4 bytes in this process: one thread that sleeps there wakes, or all of them do. They need macOS 14.4. |
| 9 | `sigaction` | With signal 13, an action of 16 bytes that begins with the number 1 and is zero after that, and no place for the old action: either it gives 0 and SIGPIPE is ignored from then on, or it gives -1. It reads those 16 bytes. |

A call changes nothing else of the program's memory but `errno`, and nothing here says what `errno` holds. The modules
state the numbers. What happens to memory and to other threads is stated where the services are, in
`refinement/threads/src/Machine.antt`.

## Checking

`tests/run.py` takes the numbers from `src/` and makes the calls on this Mac. For each module it has wrong
descriptions, and with each of those the same trial has to fail. `Yield` says nothing that could be wrong. A trial shows that the function does so here and
now. It doesn't show that it always does.
