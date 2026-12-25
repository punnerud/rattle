# Rattle's std on macOS

This page is for people who write programs with Rattle's std on a Mac (Apple M1 or newer, arm64). It says
what works, how std reaches the operating system there, and where macOS behaves differently from Linux.
P5.3 wrote it (tools/arm64-port/P5.3/); the matrix and the tests that back each statement are in that
folder's README.md.

## Building a program

    selfbuild --compile-target aarch64-macos --baseline ... --link --mac-link

One build serves every Apple M1 and newer: the code uses the M1's instructions only. The executable links
against libSystem (the C library, the kernel's calls, pthreads) and nothing else.

## How std talks to macOS

std is written against one interface, `crate::sys`, with Linux's meaning: each call answers its result or
minus a Linux errno, takes Linux's flag values and fills Linux's structures. `sys.rs` chooses the module
by `target_os`:

- on Linux, `sys/linux.rt`: each name is the same item as before (`os::linux`'s system call, or an
  intrinsic), so x86-64 builds of std are unchanged;
- on macOS, `sys/macos.rt` and its children `sys/macos/*.rt`: each call goes straight to libSystem through
  Rattle's C FFI (`unsafe extern "C"`), turns Linux's flags and structures into Darwin's and back, and turns
  Darwin's errno into Linux's (`sys::darwin::linux_errno`), so `io::Error::kind()` is the same on both.

The few calls that std makes without `sys` still go through the runtime's Darwin shim
(`compiler/backend/runtime/darwin/shim.c`), which takes Linux's system call numbers and makes the same
translations in C. See "What still uses the shim" below.

## What works

All of std's modules, with the differences listed below:

| module | on macOS |
|---|---|
| env, args | `env::args`, `env::vars`, `set_var`, `current_dir`, `set_current_dir`, `current_exe` (std reads Linux's `/proc/self/exe` on both; on macOS `sys`'s `readlink` answers that one path with `_NSGetExecutablePath` and `realpath`) |
| env::consts | the target's: `ARCH` `aarch64`, `OS` `macos`, `FAMILY` `unix`, `DLL_EXTENSION` `dylib`, `DLL_SUFFIX` `.dylib` (`env/consts.rs`, by `cfg(target_os)`; they were x86_64-linux's on every target before P5.3) |
| fs | files, directories (`read_dir` repacks Darwin's entries), metadata, links, permissions, owners, times, rename (`renameatx_np` for no-replace and exchange), locks, `sync_all` |
| io | stdin/out/err, buffered and vectored IO, pipes (`io::pipe`), terminals (`is_terminal`) |
| net | TCP and UDP over IPv4 and IPv6, Unix sockets, socket options, multicast, timeouts, non-blocking mode; DNS by std's own resolver |
| thread, sync | threads (pthreads), `sleep`, `available_parallelism`, Mutex, RwLock, Condvar, Once, channels, Barrier, atomics, thread-locals |
| time | `Instant` and `SystemTime` (`clock_gettime`) |
| process | `std::process::exit`, `id`, `ExitCode`; starting programs with `std::os::darwin::process` (below) |
| signal | `std::signal::Signals` (a kqueue, below) |
| collections, fmt, path, hash | no OS calls besides random seeds (`getentropy`) |

## Differences from Linux

- **Waiting and waking.** Darwin has no futex. std's locks and condition variables wait on a 32-bit word
  with the runtime's `wait` and `wake`, which call `__ulock_wait2` and `__ulock_wake` (as Rust's std and
  libc++ do on macOS). Their behaviour is a futex's; their speed under contention is about the same.
- **The monotonic clock** is `CLOCK_UPTIME_RAW`: like Linux's `CLOCK_MONOTONIC`, it stops while the Mac
  sleeps.
- **Pages are 16 KiB.** Rattle's language counts in pages of 4 KiB on every target, and lets a program unmap any
  of them with `core::operations::unmap_pages`. macOS can only unmap 16 KiB at a time. So `unmap_pages` unmaps
  the 16 KiB pages that lie whole in the range, and never anything outside it. A page that is only partly in the
  range stays mapped until the process ends, even once all its parts have been unmapped. To give back all of a
  mapping, make its size a multiple of 16 KiB. std's heap does, so ordinary programs lose nothing.
- **Number of CPUs.** `available_parallelism` is `hw.activecpu`. macOS has no CPU affinity.
- **Random bytes** come from `getentropy`, 256 bytes a call; it never blocks.
- **`File::sync_all` and `sync_data`** use `F_FULLFSYNC`, which asks the drive to write its cache, as Rust's
  std does; they are slower than a plain `fsync` and survive a power cut. So does the shim, for programs built with
  `--prove`. A file system that has no such call gets a plain `fsync`. Any other error is returned, also by a write with
  `RWF_SYNC` or `RWF_DSYNC`. `/dev/null` answers with an error too, as on Linux.
- **No `copy_file_range`.** `fs::copy` and `io::copy` read and write instead.
- **`O_PATH` and `O_TMPFILE`.** Darwin has neither. An `O_PATH` open becomes a read-only open (of the link
  itself, where Linux would open the link); `O_TMPFILE` fails with `Unsupported`.
- **`RWF_APPEND`** (`io::write_vectored_with`) opens the file again with `O_APPEND`, so that no other writer's bytes are
  written over. It fails with `EOPNOTSUPP` if the file has no path any more or can't be opened again. The process's
  `fcntl` record locks on that file are gone afterwards. A `File` opened with `append(true)` needs none of this.
- **`write_at` on a file opened to append** writes at the offset. Linux ignores the offset and appends.
- **`listen`'s backlog** is at most 128 (`SOMAXCONN`).
- **SIGPIPE.** The runtime's start ignores SIGPIPE, as on Linux, so a write to a closed pipe or socket is an
  `Err(BrokenPipe)` (`println!` then panics, as Rust's does). Linux's MSG_ flags, `MSG_NOSIGNAL` among them,
  become Darwin's. A child that `std::os::darwin::process` starts gets SIGPIPE back at its default.
- **Socket addresses** carry Darwin's `sin_len`; std's types don't show it. `AF_INET6` is 30 on Darwin and
  10 on Linux; the conversion is done in `sys`. A Unix socket path holds at most 103 bytes (104 with its
  zero), not 107.
- **Signals.** Darwin has no signalfd. `Signals` blocks its signals and watches them with a kqueue's
  `EVFILT_SIGNAL` filters; reading one takes it with `sigwait`. The numbers std shows are Linux's (as
  `std::signal`'s constants are); Darwin's differ (SIGUSR1 is 30 there), which matters only if you pass a
  number to another tool.
- **File names** must be UTF-8 on APFS: a name such as `b"\xff"` fails with `EILSEQ` (an `io::Error` of
  kind `Uncategorized`, code 84), where Linux takes any bytes.
- **IP_TTL on an IPv6 socket** (`TcpStream::set_ttl` on a `[::1]` connection) fails with `InvalidInput`;
  Linux takes it. IPv4 multicast sent from a socket bound to 127.0.0.1 fails with `AddrNotAvailable`.
- **Large memory blocks.** The runtime's mappings of 2 MiB or more start on a 2 MiB boundary, as the heap's
  segments want; Darwin's `mmap` places mappings upwards, so without that the heap would map twice the
  memory it needs.
- **Processes.** Rattle's `std::process` has `exit`, `id` and `ExitCode`, and no `Command` on any target. On
  macOS, `std::os::darwin::process::Command` starts programs, with the shape of Rust's `std::process::Command`: `new`, `arg`, `args`, `env`,
  `env_remove`, `env_clear`, `current_dir`, `stdin`/`stdout`/`stderr` with `Stdio::inherit/piped/null`,
  `spawn`, `output`, `status`; and `Child::wait`, `try_wait`, `kill`, `wait_with_output`, `id`. It starts
  the program with `posix_spawnp` (the `PATH` is searched), with only the three standard descriptors open
  in the child (`POSIX_SPAWN_CLOEXEC_DEFAULT`), SIGPIPE at its default and no signals blocked. A program
  that can't be started gives an `io::Error` from `spawn`, such as `NotFound`.

## What still uses the shim

`RATTLE_SHIM_LOG=2` makes the shim print each call it handles to stderr, and `RATTLE_SHIM_TRAP=N,...` makes
it abort on those numbers. In std after P5.3, only these reach it:

- `sendmsg` and `recvmsg` (`std::io::messages`: ancillary data and descriptor passing);
- the public wrappers in `std::os::linux` (for programs that call Linux's system calls by name);
Not the runtime: its start, threads, wait and wake and memory maps call libSystem themselves
(`runtime/darwin/threads.c`).

std and the shim also follow Linux where a datagram socket is given no room, in no buffer or only in empty ones. A
receive (`recv`, `recvfrom`, `recvmsg`) waits for a datagram and takes it, and a `read` or `readv` answers 0 and leaves
it. Darwin's own calls take one if it is there, and answer 0 at once if none is. The shim's `recvfrom` answers
`MSG_TRUNC` with the datagram's whole length. Its `recvmsg` does so only when there is no room. With room for a part it
answers with that part's length, as Darwin does, where Linux gives the whole.

The shim answers as Linux does for empty buffer lists (`readv`, `writev`, `sendmsg`, `recvmsg` with no
buffers), `pwritev2` with `RWF_APPEND`, `nanosleep(NULL)` (EFAULT) and on/off socket options (0 or 1). It
has no `signalfd4`: use `std::signal`. P5.3's README lists the calls with their counts.

## Testing a change

The runtime tests exercise real UDP peeks and consuming reads of Unix socket
descriptors on macOS 15 and 26. CI also peeks at queued `SCM_RIGHTS` on macOS 26.
That last case is open on macOS 15. Its runners stopped reporting in multiple
runs with the case enabled. The cause has not been established. CI sets
`RATTLE_TEST_CONSUME_ONLY=1` on 15 to skip those two live descriptor peeks.
Both versions separately check 15 synthetic replies with zero descriptor
placeholders, including the effects on file descriptor 0. This tests the
shim's conversion logic independently of what a given kernel returns.

    tools/arm64-port/P5.3/tools/probes.sh TREE STORE OUT          # the module probes, with shim counts
    tools/arm64-port/P5.3/tools/matrix.sh TREE STORE WORK         # 324 ladder programs, by module
    tools/arm64-port/P5.3/examples/*/test.sh EXE                  # the four end-to-end programs
    python3 tools/arm64-port/P5.3/tests/darwin/check.py library/std/src   # constants against the SDK

## What changes for a program

- `std::os::linux` isn't there; `std::os::macos` has the calls of macOS's table.
- A read or write of one buffer asks for at most 0x7ffff000 bytes, as Linux's kernel does, so a larger one does a part
  on both. A vectored one (`read_vectored`, `write_vectored`) whose buffers hold more than `INT_MAX` bytes together gives
  `InvalidInput` on a Mac, where Linux does a part.
- No `io::read_vectored_with` or `write_vectored_with`, and no `os::unix::net::SocketAddrExt` (see the table below).
- Numbers that the system gives are macOS's: errno values in `raw_os_error` (`ErrorKind` is the same on both), and signal
  numbers.
- `OpenOptionsExt::custom_flags` takes macOS's flag numbers, and a Unix socket's path holds 103 bytes, not 107.
- `MetadataExt::dev` and `rdev` give macOS's own device numbers. std's earlier Mac layer gave them in glibc's form.
- `File::sync_all` and `sync_data` return `F_FULLFSYNC`'s error where a file system or a device has no such call, such as
  `/dev/null`, as Rust's std does. std's earlier Mac layer used a plain `fsync` there.
- `Signals` reports only what is sent after `new`: a signal that was already pending isn't reported, where Linux reports
  it. It stays pending and blocked, and the descriptor can be polled but not read.

## What differs from upstream's std on a Mac

A Mac's std is `library/std` with `library/std/macos` in front of it (`tools/rattle-mac/lay_std.py`); Linux builds take
`library/std` as it is. The files under `library/std/macos/src` come from roscopeco/rattle (see NOTICE). This list is what
a later merge of the two has to bring together. Where a line says "calls", the file makes macOS's calls (`os::macos`, or
an intrinsic with macOS's name) where upstream makes Linux's, with contracts that speak of macOS's.
`tools/rattle-mac/std_items.py` checks that the public items outside `std::os` are the same, but for those that
`std_items.txt` lists.

| File under `src/` | What differs |
|---|---|
| `collections/hash_map/random_state.rt` | random seed from `getentropy`, not `getrandom` |
| `env.rt` | `consts` are aarch64 macOS's |
| `env/strings.rt` | calls |
| `fs/attributes.rt`, `fs/create.rt`, `fs/logged.rt`, `fs/links.rt`, `fs/metadata.rt`, `fs/ownership.rt`, `fs/options.rt`, `fs/tree.rt` | calls, and macOS's flag numbers |
| `fs/control.rt` | calls; `sync_all` and `sync_data` use `F_FULLFSYNC` and return its error where a file system has none; copying uses `fcopyfile` |
| `fs/directory.rt` | reads entries with `getattrlistbulk`, not `getdents64` |
| `fs/extended.rt` | status by `fstatat`; no `statx` to fall back from |
| `fs/file.rt`, `fs/file/access.rt`, `fs/file/calls.rt`, `fs/file/offsets.rt`, `fs/file/other_calls.rt` | `pread`, `pwrite`, `fcntl`; macOS's numbers for seeking and errors |
| `fs/path.rt` | macOS's longest name and path |
| `fs/remove.rt` | `AT_REMOVEDIR` is 0x80 |
| `fs/rename.rt` | `renameatx_np` |
| `fs/status.rt` | macOS's `struct stat` (144 bytes), with the time of creation |
| `fs/system.rt` | a path is at most 1024 bytes |
| `fs/times.rt` | `futimens` and `utimensat` with macOS's `UTIME_OMIT` and `timespec` |
| `fs/working.rt` | the working directory by `F_GETPATH`; the executable by `proc_pidpath` |
| `intrinsics.rt` | macOS's names; no `preadv2`, `pwritev2`, `fdatasync` |
| `io.rt`, `io/filling.rt`, `io/seek.rt`, `io/session.rt` | calls |
| `io/error.rt`, `io/error_kind.rt`, `third_party/llvm_libc/error_texts.rt` | errno numbers, their `ErrorKind`s and their texts are macOS's |
| `io/messages.rt` | macOS's `struct msghdr`: the flags are in the top half of the sixth word |
| `io/pipe.rt` | `pipe`, then `FD_CLOEXEC` by `fcntl` (not one step, as `pipe2` is) |
| `io/shared_stream.rt` | `EWOULDBLOCK` is 35 |
| `io/terminal.rt` | `TIOCGETA` |
| `io/vectored.rt` | no `read_vectored_with` or `write_vectored_with` (Linux's `RWF_` flags) |
| `net/dns/exchange.rt`, `net/encoding.rt`, `net/socket.rt`, `net/socket/address.rt`, `net/socket/options.rt`, `net/tcp.rt`, `net/udp.rt` | calls, macOS's socket numbers and addresses with `sin_len` |
| `os.rt` | `os::macos` in place of `os::linux`; `os::darwin` |
| `os/macos.rt`, `os/macos/fs.rt` | new: the rows of macOS's table that a program may call |
| `os/darwin/process.rt` | upstream has none (ours); errors keep macOS's numbers |
| `os/fd/owned.rt`, `os/unix.rt`, `os/unix/net.rt` | calls |
| `os/unix/net/address.rt` | no `SocketAddrExt`: macOS has no abstract names |
| `process.rt` | calls (`_exit`) |
| `signal.rt` | a kqueue in place of a signalfd; `Signal::number` and `from_number` use the system's numbers, which are macOS's (`SIGUSR1` 30, not 10) |
| `sys.rt` | new: the C declarations that `os::darwin` needs |
| `thread/builder.rt`, `thread/sleeping.rt` | macOS's errno numbers |
| `thread/parallelism.rt` | `sysconf`; no affinity mask |
| `time/clock.rt`, `time/instant.rt`, `time/system.rt` | `Instant` reads `CLOCK_UPTIME_RAW`, which stops in sleep as Linux's `CLOCK_MONOTONIC` does |
