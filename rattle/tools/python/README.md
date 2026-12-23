<!-- SPDX-License-Identifier: Apache-2.0 -->
# rattle-native

Write a function in Rattle, build it on your Mac and call it from Python.

> **Only Apple Silicon Macs work today** (arm64 macOS 13 or later, CPython 3.9 or later). On any other
> system, `pip install` and `import rattle_native` stop with an error that says so.

[Rattle](https://github.com/anthropics/rattle) is a Rust-like language whose contracts can be proved.
This package comes from [an independent port of it to arm64 macOS](https://github.com/punnerud/rattle-mpe)
and is not an Anthropic product. It is experimental.

**By default nothing is proved.** A build compiles the crate and checks no contract, and unproved Rattle
code checks no index and no overflow at run time. With `verify=True` the prover checks the crate first.
That covers the crate's intermediate code (MIR), and not the machine code, the dylib, the C ABI or this
package. See [What is proved](#what-is-proved).

## Install

```sh
pip install rattle-native
```

To build crates you also need the compiler, rustc and Apple's command line tools. Nothing here downloads
them for you.

```sh
brew install punnerud/rattle/rattle-macos rust
xcode-select --install
python -m rattle_native doctor      # names whatever is missing
```

People who install a wheel that you made need none of these.

## Call a function

Save this as `text.rt`:

```rust
/// How many times `what` is in `bytes`.
#[unsafe(no_mangle)]
pub extern "C" fn count_byte(bytes: &[u8], what: u8) -> usize {
    let mut n = 0;
    for &x in bytes {
        if x == what {
            n += 1;
        }
    }
    n
}
```

```python
import rattle_native

text = rattle_native.build("text.rt").load()
print(text.count_byte(b"one two  three", ord(" ")))  # 3
text.count_byte(b"", 256)  # OverflowError
```

`build()` takes a `.rt` file, a crate's folder (with `src/lib.rt`), a
[`.crates` file](https://github.com/punnerud/rattle-mpe/tree/arm64-macos/rattle/tools/rattle-mac#standalone-arm64-static-library-for-c-and-rust)
or `source="..."` with `name="..."`. A single `.rt` file is a crate of its own. The files beside it are not
read.

Results are kept in `~/Library/Caches/rattle-native` (or `RATTLE_NATIVE_CACHE`), under a hash of the sources,
the options, the compiler and the tools. Delete the folder to start again. Don't share it with people that
you don't trust: its files are code.

### Import a .rt file

```python
rattle_native.install_import_hook()
import text  # builds text.rt from sys.path
```

This is off until you call it. An import then compiles files that it finds on `sys.path`.

## Change a program while it runs

```sh
python -m rattle_native live new counter
cd counter
python -m rattle_native live
```

This is experimental. It needs the compiler from Homebrew, but not rustc. It runs a Rattle program with a page on 127.0.0.1, and swaps in each change that you save, with
the state kept. `python -m rattle_native trace` gives the source line of what you marked on the page. Both print JSON with
`--json`. Saving a file runs its code. It works only for programs with the crate `traceable`, and nothing about these
tools is proved. [More, and its limits](https://github.com/punnerud/rattle-mpe/tree/arm64-macos/rattle/tools/trace-back#write-your-own-program).

## Types

The functions come from the crate's `extern "C"` exports, as rattle-build reads them. A type that isn't in
this table stops the build.

| Rattle | Python |
|---|---|
| `u8`..`u64`, `i8`..`i64`, `usize`, `isize` | `int`. Out of range raises `OverflowError`. |
| `f32`, `f64` | `float`. A number too large for `f32` raises `OverflowError`. `f32` rounds. |
| `bool` | `bool`, and not 0 or 1 |
| `char` | a `str` of one character |
| `&[T]` | a buffer: `bytes`, `bytearray`, `memoryview`, `array.array`, a NumPy array |
| `&mut [T]` | the same, if it can be written |
| `&[char]` | `str` |
| a `#[repr(C)]` struct | a class with checked fields |
| `&[Struct]`, `&mut [Struct]` | `(Struct * n)()`. A list works for `&[Struct]`. |
| `&mut u32` and the like | an out-parameter: pass `ctypes.c_uint32()` and read `.value` |
| `&mut Struct` | the struct object, which is changed |
| `Option<&T>` | `None` or the value |
| `*mut T`, `*const T` | an address as an `int`, or `None`. Nobody checks it. |
| `*mut T` as a result, T not `#[repr(C)]` | a handle, or `None` for null |

A buffer has to have one dimension, no gaps, the right item type and the right alignment. Anything else
raises `TypeError` or `BufferError`, and nothing is copied behind your back. A buffer that is written can't
overlap another argument. Not supported: callbacks, `&str` (use `text.encode()`), `&mut [char]`, tuples,
arrays and generic types.

### Handles

If Rattle returns a `*mut Counter`, Python gets a `Counter` that owns it:

```python
with kit.kit_counter_new() as counter:
    kit.kit_counter_push(counter, 5)
```

The end of the `with` block, `close()` or garbage collection frees it, once. The free function is the export
that takes only a `*mut Counter`, returns nothing and has a name that ends in `_free`, `_drop`, `_destroy`,
`_delete`, `_close` or `_release`. If yours has another name, say so: `build(..., free={"Counter":
"counter_done"})`. With no such function the value is never freed. A function that returns a pointer it still
owns must not return `*mut T`, because Python would free it.

## What can go wrong

- **A panic** raises `RattlePanic`. See [below](#panics).
- **A stack overflow or a bad address ends the whole Python process.** `try`/`except` can't catch it, and
  `finally` blocks and buffered output are lost. `python -X faulthandler` shows which Python line made the call.
  A [worker process](#isolated-calls) keeps this away from your program.
- **Fork.** The Rattle runtime has a thread that a forked child doesn't get. If the parent has made a call,
  a call in the child raises `RattleError`. Use the `spawn` start method, or make the first call after the
  fork.
- **Threads.** Any thread can call, and calls run without the GIL. Don't change a buffer in one thread while
  a call in another uses it. Calls that use the same handle run one at a time.
- **Struct objects** made with ctypes methods such as `from_buffer` skip the field checks.
- A library stays loaded until the process ends.

### Panics

```python
try:
    text.check(data)
except rattle_native.RattlePanic as error:
    print(error)  # panicked at text/src/lib.rt:12:5: ...
```

This is a safety net, and not a way to report ordinary errors. **After a panic the library can't be used
again in this process.** Every later call raises `RattlePanic` with `error.refused` set, and so does one that
waits for a lock at that moment. Other libraries go on working.

- No destructor runs. The memory of the library is lost, once, its locks stay held, and its files and threads stay
  open. Freeing one of its handles does nothing. A buffer that the call borrowed stays borrowed, so a
  `bytearray` can't be resized.
- The message also goes to standard error. A crate that isn't in the Rust dialect prints none for `panic!`
  and `assert!`, and then the exception says only that it panicked.
- `std::process::abort()` raises `RattlePanic` too, because it is the same machine code.
- If you need the memory back, or the library again, use [isolated calls](#isolated-calls): a new worker has both.
- A panic still ends the process, with SIGILL, on a thread that Rattle started, and in a call that came from
  a callback of another Rattle call.
- Nothing about this is proved.
- It adds about 0.08 µs to a call (Apple M3 Pro). `build(..., catch_panics=False)`, or `catch_panics = false`
  in pyproject.toml, leaves it out. Then every panic ends the process.

### Isolated calls

This is off unless you ask for it. The module's calls then run in a worker process, so nothing that the
library does can end your program:

```python
with rattle_native.isolated("kit", rattle_native.Isolation(timeout=5)) as kit:
    kit.kit_count(b"a b", 32)
```

The functions, their checks and their errors are the same. To switch a program without changing it, set
`RATTLE_NATIVE_ISOLATED=1`, or name the modules: `RATTLE_NATIVE_ISOLATED=kit,my_package._rattle`.

- If the worker ends for any reason, the call raises `RattleCrashed` with the `signal` or the `exitcode`. The
  next call starts a new worker. After `timeout` seconds the worker is killed, and `timed_out` is set.
- **Nothing is ever repeated.** The call may have done part of its work, such as writing half a file.
- A panic raises `RattlePanic`, and the next call works, because a new worker has a new library.
- Handles stay in the worker and are lost with it. Using one after that raises an error, and closing it does
  nothing. `handle.address` and `handle.release()` don't work, and neither do functions with raw pointers.
- Buffers are copied to memory that the worker shares, and `&mut` ones back after the call. If the call raises, yours is unchanged.
- One call runs at a time. All calls run on the same thread of the worker, which has its own standard library
  state and gets the environment and folder of the moment that it starts.
- A worker that crashes can still make macOS show a crash dialog.

#### Checksums and copies

These settings look for random errors, such as a flipped bit, while a call runs. They cost time and memory:

```python
settings = rattle_native.Isolation(timeout=5, copies=3, repeatable=["digest"], on_mismatch=print)
kit = rattle_native.isolated("kit", settings)
```

| Setting | What it does |
|---|---|
| `checksums=True` | A CRC-32 of the arguments and the result, checked on the other side of each copy. Your arguments are checked again after the call. |
| `copies=2` | Two workers run the call at the same time, each with its own copy of the arguments. If the answers aren't the same, bit for bit, the call raises `ResultMismatch`. |
| `copies=3` | The same, and if they differ, or one crashes or is late, a third worker decides. The answer that two agree on is returned. Checksums are on. |
| `repeatable=[...]` | The functions that `copies` is for, or `True` for all. |
| `on_mismatch=f` | `f` gets a `Mismatch` with the function, the time, the copy that was wrong, the reason and the count. It has no arguments or results. If `f` raises, your call raises that. |
| `max_corrections=N` | After N corrections, raise `ResultMismatch` instead. With 0, never correct. |

- **`copies` is wrong for a function that does anything but compute.** It would write, send or count twice.
  Nothing checks this, so you name the functions. Those with handles or raw pointers are refused. The others
  run once, in a worker of their own.
- A correction gives a `MismatchWarning`. `warnings.simplefilter("error", rattle_native.MismatchWarning)`
  makes it an exception. By default Python shows a warning only once for each line of code.
- **If a wrong answer matters, set `on_mismatch` or `max_corrections`,** and don't let corrections pass
  unseen. Repeated ones suggest bad memory or a function that doesn't always give the same answer.
  `mismatch_count(kit)` tells how many there were.
- After a mismatch the worker that was wrong is replaced. `&mut` buffers are part of the answer: yours is
  written only after the copies agree.

What this finds is an error that hits one worker, or one copy of the data. It doesn't find a bug, which all
copies share, an argument that was wrong before the call, an error in your own process while it compares, or
an attack that aims at several copies. CRC-32 is for random errors only. macOS decides which cores run the
workers. It normally spreads them, and there is no way to ask for it.

#### What it costs

Waiting time for one call, the median in µs, on an Apple M3 Pro with other work running
([tests/measure.py](https://github.com/punnerud/rattle-mpe/tree/arm64-macos/rattle/tools/python/tests/measure.py)):

| | A tiny call | One pass over 1 MB | A 40 ms computation | Workers |
|---|---:|---:|---:|---:|
| direct | 0.7 | 5,643 | 38,597 | 0 |
| isolated | 20 | 5,744 | 39,026 | 1 |
| `checksums` | 21 | 5,952 | 38,773 | 1 |
| `copies=2` | 36 | 6,041 | 41,170 | 2 |
| `copies=3`, no mismatch | 43 | 6,324 | 42,179 | 2 |

`copies=3` waits for the slower of two workers, and one of two runs had a median of 233,611 for the
computation. A mismatch costs a new worker, about 0.1 s. Each worker takes about 25 MB, and keeps a block of
shared memory as large as its largest call. Arguments under 64 KB go through a socket instead.

### Which one to use

1. `#[never_panics]` in Rattle, where the prover accepts it.
2. `Option` or a result code for errors that you expect.
3. `RattlePanic` as a safety net.
4. Isolated calls for the rest.

What stays:

- `#[never_panics]` doesn't rule out that the stack or the heap runs out. Every proof assumes that the
  hardware, macOS and the C code work.
- Proved code may have no checks at run time, so a flipped bit can give a wrong answer and no error. Neither
  `RattlePanic` nor a plain worker process detects that. It takes checksums, or computing twice.
- On arm64 the proofs reach the MIR, and not the machine code.

## Put a crate in a wheel

```sh
python -m rattle_native new my-package
pip wheel ./my-package
```

It writes an ordinary setuptools project. The part that matters:

```toml
[build-system]
requires = ["setuptools>=77", "rattle-native>=0.1.0"]
build-backend = "setuptools.build_meta"

[project]
name = "my-package"
version = "0.1.0"
dependencies = ["rattle-native>=0.1.0"]

[[tool.rattle-native.crates]]
path = "rattle/my_package"          # a folder, a .rt file or a .crates file
module = "my_package._rattle"       # the module to make
# deps = ["std"]  name = "..."  verify = true  free = { Counter = "counter_done" }

[tool.rattle-native.macos]
minimum = "13.0"
```

The wheel is tagged `py3-none-macosx_13_0_arm64`: one wheel for every Python 3. The macOS version is read
from the finished dylib. It holds the module, a `.pyi` stub and the dylib, and needs only `rattle-native` at
run time. Rattle's standard library is linked into the dylib, so ship the
[NOTICE](https://github.com/punnerud/rattle-mpe/blob/arm64-macos/rattle/NOTICE) and license with it. The
linker signs the dylib ad hoc. Sign it again if your app needs that.

`python -m rattle_native build CRATE -o DIR` writes the same three files without a wheel.

[examples/checksums](https://github.com/punnerud/rattle-mpe/tree/arm64-macos/rattle/tools/python/examples/checksums)
is a whole project.

## What is proved

```sh
python -m rattle_native check examples/bounds --deps core
```

`check`, `build --verify` and `build(verify=True)` run `rattle-prove` and refuse a crate whose contracts it
can't prove. The first run also proves the library crates that yours uses, and keeps the result in
`~/.cache/rattle-prove`. That is slow and large: `core` alone took 71 minutes with
2 threads on an Apple M3 Pro with other work running, and 3.4 GB. `std` takes more. After that, `examples/bounds`
took under a minute.

A crate with contracts needs a folder, with `src/lib.rt` and `proofs/Lib.antt`. That file names a tactic or
answers the goals; see [examples/bounds](https://github.com/punnerud/rattle-mpe/tree/arm64-macos/rattle/tools/python/examples/bounds). A crate that needs
only `core` says so with `--deps core` and waits less.

| | |
|---|---|
| Proved, with `verify=True` | The crate's MIR meets its contracts, for every input that meets its types and its `requires`. |
| Assumed | Python passes valid values and meets each `requires`. The wrappers check types, not `requires`. |
| Tested, not proved | The arm64 code generator, the linker, the runtime, the C ABI, the dylib and this package. |

Each module says how it was made: `module.__rattle__["proved"]`.

## Develop

```sh
cd rattle/tools/python
python -m unittest discover -s tests
tests/versions.sh 3.9 3.14 3.14t
```

Two tests crash a child process on purpose, and macOS then shows a dialog. They run only with
`RATTLE_NATIVE_CRASH_TESTS=1`. The prover's tests run only with `RATTLE_NATIVE_PROVER_TESTS=1`.
