# Rattle's std on macOS

This page is for people who write programs with Rattle's std on a Mac (Apple M1 or newer, arm64). It says
what works, how std reaches the operating system there, and where macOS behaves differently from Linux.
The tests under "Testing a change" back it.

## Building a program

    tools/rattle-mac/build.sh PROGRAM.crates -o OUT

One build serves every Apple M1 and newer: the code uses the M1's instructions only. The executable links
against libSystem (the C library, the kernel's calls, pthreads) and nothing else.

## How std talks to macOS

There is one std, `library/std`, with the Mac's own files laid over it (`library/std/macos`,
`tools/rattle-mac/lay_std.py`). Where Linux's std makes a system call, the Mac's calls a row of the checked table of
macOS's calls (`std::os::macos`, `#[system_call = "read"]` and so on), and the link takes each row from libSystem by
name. There is no layer of C between them, and no `extern "C"` block, with one exception: `std::os::darwin::process`
starts programs with `posix_spawnp`, since the table has no row that starts one.

`build.sh` links each of the runtime's two C files, `runtime/darwin/shim.c` and `threads.c`, only if something names
one of its functions (`tools/rattle-mac/c_halves.py`), and says the route that the finished file got: `plain`, or what
it has of C. A program that calls no C, itself or through std, is plain: it has no symbol of the two files and no
thread-local section, and the proof's model of dyld accepts it (`macho_parse.py`, a transcription of `parse` in
`MachO.antt`). One that names a foreign function, in code or in data, or that exports one for C, gets the C files. A
link without them refuses a program that names any other function that it doesn't define.

## What is covered, and what isn't

The programs that this page describes are built without proofs. The trusted files that the Mac's std is stated against
are in `library/std/macos/specs`. std's theorem for macOS, and the theorems for the link by name and for the runtime,
are not accepted yet; this section will say what they cover when they are.

## Differences from Linux

See "What changes for a program" below. Further:

- **Pages are 16 KiB.** `unmap_pages` unmaps the 16 KiB pages that lie whole in the range, and never anything outside
  it. std's heap uses multiples of 16 KiB.
- **File names** must be UTF-8 on APFS: a name such as `b"\xff"` fails with `EILSEQ`, where Linux takes any bytes.

## Testing a change

    tests/rattle-mac/run.sh WORK                              # the Mac's examples
    python3 tools/arm64-port/upstream-tests/suite.py OUT      # upstream's tests; says which std it laid
    python3 tools/rattle-mac/std_items.py                     # the public items, against Linux's
    python3 tools/rattle-mac/std_specs.py                     # the trusted specs, against Linux's
    python3 tools/rattle-mac/std_allows.py                    # what each function may call
    cc -fsyntax-only tools/rattle-mac/std_numbers.c           # the specs' numbers, against the SDK

## What changes for a program

- A `File::read` or `read_vectored` with no room, of a socket, makes no read, since macOS's throws a waiting
  datagram away: it asks `fstat` what the descriptor is, and gives 0.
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
`library/std` as it is. The files under `library/std/macos/src` come from roscopeco/rattle (see NOTICE). Their
contracts had not been proved while they name macOS's calls, as far as we know: a proof needs what `specs.named` and
the layer give (below). This list is what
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
| `io.rt`, `io/filling.rt`, `io/seek.rt`, `io/session.rt` | calls; one read or write asks for at most 0x7ffff000 bytes (also `read_at`, `write_at` and a stream socket) |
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
