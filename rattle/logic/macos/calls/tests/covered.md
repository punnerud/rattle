# What each covered row leaves unsaid

`Behaves` assumes of libSystem what a row of `../src/Calls.antt` says, for the rows of `rows` but `read` and `write`. A row
that says less than macOS does makes a false assumption. This is what was looked at, row by row.

**How it was looked at.** Widths and pointers against the SDK's headers (`headers.py`). On a successful call of every row,
on one Mac, `rowtest.py` sees what is stored around each pointer argument, and in a page that the structures given to the
call point at, which no row's kinds say: whether the call stores there, or fails or answers otherwise when the page is
closed. It does not see stores elsewhere in the process, what a failing call stores, or anything inside the kernel. The
rest is from the manual pages, and from XNU only where this says so. Nothing here is proved.

## Memory

| Rows | Besides what the kinds say |
| --- | --- |
| Rows of numbers alone: `close dup2 lseek fsync ftruncate flock fchmod fchown fchdir listen shutdown socket kqueue getpid getuid sysconf`, `fcntl_getfd fcntl_setfd fcntl_getfl fcntl_setfl fcntl_fullfsync fcntl_dupfd_cloexec` | Nothing. The `fcntl` commands that take a pointer are only `fcntl_getpath`; others aren't rows. |
| Rows whose pointers are paths: `openat fchmodat fchownat mkdirat unlinkat renameat renameatx_np linkat symlinkat chdir` | Each path is read up to its first 0. |
| `pread pwrite` | Nothing: `count` bytes. |
| `fstat fstatat` | 144 bytes of `struct stat`, which the headers agree on. |
| `futimens utimensat` | Two `timespec`s are read. |
| `readlinkat getentropy proc_pidpath` | At most the size passed. |
| `getattrlistbulk` | Reads the 24-byte `attrlist` and stores entries within the size passed. References inside an entry are offsets, not pointers. |
| `fcntl_getpath` | At most 1024 bytes (`MAXPATHLEN`). |
| `ioctl_tiocgeta ioctl_fionbio` | 72 bytes of `termios` stored, 4 read. The request is fixed, so no other `ioctl`'s pointers come in. |
| `pipe socketpair` | Two `int`s. |
| `fcopyfile_data` | With a null state and `COPYFILE_DATA`: no memory of the program's. |
| `poll` | The array is read, and `revents` in it stored. |
| `kevent` | The timeout is read; at most `nevents` 32-byte events are stored. `udata` is handed back, not followed. |
| `kevent_change` | The changes are read; nothing is stored (XNU, `kern_event.c`, see the row). `udata` is kept, not followed; `ident` is a number. `EVFILT_MACHPORT` with `MACH_RCV_MSG` would receive into `ext[0]`, which this call has 0 (XNU's `ipc_pset.c` not read). |
| `bind connect sendto` | The address is read, at most the length passed. |
| `accept getsockname getpeername recvfrom getsockopt_*` | The 4-byte length is read and stored: it may come back larger than the buffer, which is then truncated. At most the old length is stored in the buffer. |
| `recvfrom` | Its data: at most the length passed. |
| `setsockopt_*` | The value is read, and its size is fixed by the row. |
| `clock_gettime nanosleep` | 16 bytes; `nanosleep` stores the time that remains only when interrupted. |
| `sigprocmask_block` | 4 bytes read; the old set is null. |

## Lasting effects that the row doesn't say

`Behaves` says of a call only what it sends, fills and answers, so nothing that a later call does can be concluded from it.
What the program's memory sees of it:

- No row installs a signal handler, maps or unmaps memory that the program holds, or starts a thread (`fcopyfile` allocates
  for itself). `fcntl_setfl` refuses `O_ASYNC`, so no descriptor starts to send signals.
- A write to a closed pipe or socket (`pwrite`, `sendto`) raises `SIGPIPE`, and a write past a file-size limit `SIGXFSZ`,
  which end the process unless ignored. `close` or `dup2` on a descriptor that macOS guards ends it.
- State in the kernel changes: the descriptor table (`../../descriptors/src/Table.antt`), files and directories, the working
  directory (`chdir fchdir`), socket options and memberships, the events of a queue, and the blocked signals
  (`sigprocmask_block`).

## Answers

The row's `result`: 0, a descriptor or a count, with -1 and `errno` when the call fails. `proc_pidpath` answers 0 when it
fails. The widths are the headers'. `getpid` and `getuid` don't fail. `lseek` and `sysconf` answer words that nothing else
limits, so `SystemCalls` allows no success of 2^64 - 1.

## Left out

`read` and `write` (`IsDarwin` speaks of them), `pread` of no bytes at offset 0 (the same), and `readv writev preadv
pwritev sendmsg recvmsg`, whose memory is a list's buffers: `rowtest.py` shows each of those six using the page that no
row's kinds say.
