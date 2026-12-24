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
| 3 | `munmap` | For whole pages: either it gives 0 and they are nobody's, or it gives -1 and they are as before. For no pages at all it gives -1. |
| 4 | `read` | It writes only into the buffer. It gives how many bytes it has read, which are the first ones there, or -1. For 2 GiB or more it gives -1 (`EINVAL`), says its manual page, and so it did in our trials on macOS 26. Nothing here relies on that. |
| 5 | `write` | It reads only the buffer. It gives how many bytes it has written, which are the first ones there, or -1. For 2 GiB or more, as `read`. |
| 6 | `sched_yield` | It comes back. |
| 7 | `os_sync_wait_on_address` | For 4 bytes in this process: the thread sleeps only if they hold the value, and with no gap between the look and the sleep. It may wake for no reason. It needs macOS 14.4. |
| 8 | `os_sync_wake_by_address_any` and `_all` | For 4 bytes in this process: one thread that sleeps there wakes, or all of them do. They need macOS 14.4. |
| 9 | `sigaction` | With signal 13, an action of 16 bytes that begins with the number 1 and is zero after that, and no place for the old action: either it gives 0 and SIGPIPE is ignored from then on, or it gives -1. It reads those 16 bytes. |
| 10 | `__ulock_wait2` | As 7, with a timeout in nanoseconds, where 0 is none. |
| 11 | `__ulock_wake` | As 8. It gives a negative number if no thread sleeps there. |
| 12 | `pthread_self` and `pthread_detach` | A thread may detach itself. They come back and change nothing of the program's memory. |
| 13 | `pthread_create` | Without attributes, either it gives 0 and there is one new thread, which calls the routine once with the argument, or it gives another number and there is none. It writes at most the 8 bytes for the thread's ID, and only before it returns, whichever it gives. The new thread may have begun by then. POSIX says so, and it's the last statement of `_pthread_create` in Apple's [`pthread.c`](https://github.com/apple-oss-distributions/libpthread/blob/main/src/pthread.c). The thread's stack has room for what it calls of libSystem: macOS gives it 512 KiB. Measured once: 1,600 waiting threads reserved 875 MiB for these stacks with their guard pages, 560 KiB each, and used 25 MiB. |
| 14 | `mprotect` | With no rights, for whole pages: either it gives 0 and any access there ends the process, or it gives -1 and nothing is said about them. |
| 15 | `pthread_exit` | It doesn't come back, and the thread ends. |

A call changes nothing else of the program's memory but `errno`, and nothing here says what `errno` holds. For `read` and
`write`, `compiler/backend/arm64/darwin/specs/System.antt` does (`tells`). The modules state the numbers. What happens to memory and to other threads is stated where the services are, in
`refinement/threads/src/Machine.antt`.

**`__ulock_wait2` and `__ulock_wake` aren't public API.** Apple's headers don't declare them, and Apple may change them.
The runtime uses them because it supports macOS 13.0. What 10 and 11 say is read from
[`sys_ulock.c`](https://github.com/apple-oss-distributions/xnu/blob/main/bsd/kern/sys_ulock.c) in the published XNU,
where the look at the word and the sleep are under the lock that a wake takes. That source isn't the binary that runs,
so the assumption rests on that reading and on the trials in `tests/run.py`, and on no promise from Apple.
The public functions of 7 and 8 could replace them once macOS 14.4 is the oldest supported.

**On macOS a spawn may also be refused because the system wouldn't close the guard.** The runtime closes the pages
below a new thread's stack with `mprotect`. If that fails it starts no thread, and the program is told that the spawn
was refused. The model counts it with the threads that the system refused (`closes` in `Machine.antt`). So where the
claim says that a refused spawn was refused a thread or memory, on macOS "a thread" includes this. Linux closes
nothing, and there the words mean what they did.

Numbers 10 to 15 are used by `compiler/backend/arm64/darwin/specs/Threads.antt`, or will be. No proof rests on them yet.
None of them says anything about memory order.

## Checking

`tests/run.py` takes the numbers from `src/` and makes the calls on this Mac. For each module it has wrong
descriptions, and with each of those the same trial has to fail. `Yield`, `PthreadDetach` and `PthreadExit` say nothing that could be wrong. A trial shows that the function does so here and
now. It doesn't show that it always does.
