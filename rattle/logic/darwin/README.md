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
| 16 | `task_self_trap` | It gives the name of the process's task port, the same each time, and changes nothing of the program's memory. |
| 17 | `_kernelrpc_mach_vm_map_trap` | For the caller's own task, a size above 0, a mask of 16 KiB - 1 or 2 MiB - 1, `VM_FLAGS_ANYWHERE`, read and write, and 8 bytes that hold 0 for the address: either it gives 0, those 8 bytes hold a multiple of the mask + 1, and whole pages for the size are new there and zero, or it gives another number and nothing is mapped. |
| 18 | `pread` | Only for 0 bytes at offset 0: it changes none of the program's memory, and gives 0 or -1. |

A call changes nothing else of the program's memory but `errno`, and nothing here says what `errno` holds. For `read`, `pread` and
`write`, `compiler/backend/arm64/darwin/specs/System.antt` does (`tells`). The modules state the numbers. What happens to memory and to other threads is stated where the services are, in
`refinement/threads/src/Machine.antt`.

**`__ulock_wait2` and `__ulock_wake` aren't public API.** Apple's headers don't declare them, and Apple may change them.
The runtime uses them because it supports macOS 13.0. What 10 and 11 say is read from
[`sys_ulock.c`](https://github.com/apple-oss-distributions/xnu/blob/main/bsd/kern/sys_ulock.c) in the published XNU,
where the look at the word and the sleep are under the lock that a wake takes. That source isn't the binary that runs,
so the assumption rests on that reading and on the trials in `tests/run.py`, and on no promise from Apple.
The public functions of 7 and 8 could replace them once macOS 14.4 is the oldest supported.

**`_kernelrpc_mach_vm_map_trap` is a lower-level call.** Apple's `mach_traps.h` declares it and `task_self_trap`, without a
version, and the SDK's list for libSystem exports both. `mach_vm_map` makes this call itself for plain memory, but has arguments at SP,
which the runtime's routines never move. Both calls are in the published XNU of macOS 11 to 15 and 26.
`compiler/backend/runtime/darwin/tests/test_pages.c` compares the call with `mmap`. It has passed on macOS 26.7.1 (M1) and
26.7.2 (M3 Pro). It's part of the ordinary run on GitHub's macOS 15 and 26, and hasn't run there yet.

**`task_self_trap` counts its callers.** Each call adds a user reference to the same name. The count stops at 65,535 and
the call doesn't fail: in XNU's `ipc_right_copyout` the count stays at the most and the extra right is given
back. That was read in one source each of macOS 11, 12, 13, 14, 26 and two of 15. The test maps 240,000 times from
four threads and then 60,000 times past the limit: the name stayed the same, the count stayed at 65,535 and no mapping failed.
A process has one such count, so nothing more is kept for each call. A program that reads it with `mach_port_get_refs` sees it.

**On macOS a spawn may also be refused because the system wouldn't close the guard.** The runtime closes the pages
below a new thread's stack with `mprotect`. If that fails it starts no thread, and the program is told that the spawn
was refused. The model counts it with the threads that the system refused (`closes` in `Machine.antt`). So where the
claim says that a refused spawn was refused a thread or memory, on macOS "a thread" includes this. Linux closes
nothing, and there the words mean what they did.

Numbers 10 to 17 are used by `compiler/backend/arm64/darwin/specs/Threads.antt`, or will be. The proofs of the runtime's routines rest on them, and no program's theorem yet.
None of them says anything about memory order.

## Checking

`tests/run.py` takes the numbers from `src/` and makes the calls on this Mac. For each module it has wrong
descriptions, and with each of those the same trial has to fail. `Yield`, `PthreadDetach` and `PthreadExit` say nothing that could be wrong. A trial shows that the function does so here and
now. It doesn't show that it always does.
