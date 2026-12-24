# Edit and rebuild on Apple Silicon

Run from the inner `rattle/` directory with Python 3, Apple Command Line
Tools, Homebrew Bash and a native compiler matching the checkout.

```sh
export RATTLE_BIN=/absolute/path/to/rattle
python3 -B tests/rattle-mac/development/check.py
python3 -B tests/rattle-mac/development/callbacks.py --baseline
# With a compiler built with --proved-quick or --quick-arm64, also try its default mode
python3 -B tests/rattle-mac/development/callbacks.py
python3 -B tests/rattle-mac/development/proof.py
export RATTLE_PREVIOUS_BIN=/absolute/path/to/older/rattle
python3 -B tests/rattle-mac/development/compiler.py
python3 -B tests/rattle-mac/development/graph.py
```

The tests reuse one or both of the small [M4.3 source files](../../../tools/arm64-port/M4.3/crates)
in a private working directory. They run at low priority without the standard library.
A first proof run may need to
check the logic. Use the normal `RATTLE_PROVE_CACHE` to reuse checked logic.
If the compiler was built from a separate matching source tree, set
`RATTLE_PROVE_SOURCE` to that tree's inner `rattle/` directory for proof.py.

## C callbacks

The entry point calls C, which calls a Rattle export that has no Rattle callers.
The export depends on a second crate. In both incremental and watch mode,
compare the rebuilt program with a clean build after editing the dependency,
introducing a name error and repairing it. The expected exits are 42, 41,
a build failure and 42. The C object stays fixed across all rounds.

## Edit loop

`check.py` runs nine rounds with the compiler's stdin-driven `--incremental`
mode and eight with filesystem-driven `--watch`. Each round also starts a
fresh baseline build of the same inputs. Edits use atomic file replacement.
A contract-only edit weakens the postcondition and preserves 42.
A same-length change in a library body changes the answer from 42 to 41.
An unresolved name must fail in the library. Repairing it restores 42.
Changing only the caller gives 40. Renaming the public function must then
invalidate the caller, with a diagnostic at the caller's file. Updating
the caller restores 42. Incremental mode also tests a no-change rebuild.

For each successful build the test links the emitted Mach-O object with
the native runtime and executes it. It compares observable results against
an explicit oracle. Cached object bytes may differ. After an error it checks
the reported status, file and identifier and never runs stale output.
Each watcher response has a 90-second deadline. Cleanup signals the test's
own process group on success, timeout, interruption or failure.

## Crate graph and invocation changes

`graph.py` runs 16 more rounds in each mode with spaces and non-ASCII
characters in the compiler and source paths. It adds a library dependency,
changes the thread count, upgrades the compiler in place, renames the
dependency and removes it. Each configuration starts a new process because
the compiler binary, crate names and flags are startup inputs. Within
each session the test edits the caller or dependency and compares every
response to a fresh build and the expected exit code.

## Proof changes

`proof.py` runs the proof driver six times in the same output directory.
After the initial success it strengthens the library precondition from
`n < 42` to `n < 41` without changing the caller. The library must still
pass, but the caller must fail its theorem. Changing the argument to 40
repairs that proof. A false postcondition and an undefined proof term
must each fail at the library theorem with the expected diagnostic.
Finally both original crates must pass again. Rejections must leave no
success marker for the rejected crate. Each invocation has a ten-minute deadline.

## Compiler changes

`compiler.py` needs two different native compiler binaries that both support
this checkout's build commands. It replaces the executable at a fixed path,
keeping the same project, output path and private `RATTLE_STORE` root.
It checks that the compiler-specific store names follow the first twelve
hex digits of each binary's SHA-256. It links and runs after a clean build,
an upgrade, a dependency edit, a rollback with that edit still in place,
and restoration of the newer compiler and original source. Expected exit
codes are 42, 42, 41, 41 and 42. It checks build cache selection and program
behavior. Package installation and an in-process compiler upgrade are outside
this test.

These are separate workflows. The compiler's incremental modes are for
`build --unproved`; they do not produce proof verdicts, watch proof files,
or relink and restart the user's executable. The proof test stops at typing
with `--prove-only`. This fixture covers direct dependencies and baseline
code generation. It does not exercise Quick, O3, manifest changes or edits
to trait implementations for slices and strings. See the incremental
exceptions in [REFERENCE.md](../../../docs/REFERENCE.md).
