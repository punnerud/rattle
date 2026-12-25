# ARM64 separate objects with C callers

**Retired.** The M6 experimental builds (`--m6-mir-arm64`, `--m6-native-arm64`) patched the compiler before it had `-O3` for ARM64. It has had it since 5d8158263, so the scripts no longer mean anything and are not checked. What this page asks for needs such a build, so it is a record, not instructions to follow.

Use a native ARM64 compiler staged with [per-crate O3](../M6-native/enable-object.py)
and Xcode command line tools.

```sh
python3 -B check.py /path/to/rattle-aarch64-macos
```

The app calls C. C calls four functions exported by a second Rattle
crate, including an indirect signed callback and a function exported
under a different name. No Rattle call reaches those functions.
The test checks the optimized shift, a negative i32 callback result,
division fallback and a ninth argument passed on the stack. The last
argument has a different weight so exchanging it with a register argument
changes the result.

Baseline, dev and per-crate O3 each run with both Apple's linker and
Rattle's signed executable writer. Both must detect an incorrect
expectation in the C caller. An additional O3 program has exports but
no C imports. Its Mach-O object must still define the four external
symbols. This checks executable linking with internal `.rto` files.
It does not produce a standalone dynamic library or verify the C ABI.

The C client and both Darwin runtime objects must be supplied. A
successful signature check alone says nothing about symbol resolution.
The archive17 executable writer accepts an omitted client as an
unresolved libSystem import. The test checks for unresolved fixture
symbols before executing any image.

For compilers staged with [enable.py](../M6-native/enable.py), run
`python3 -B check.py /path/to/rattle-aarch64-macos --direct-o3`.
The five separate links and one direct `build -O3 --whole-program`
must produce byte-identical signed images with the check on and off.
The direct build must select ledger's optimized fee function and execute
the callback through C. Both `build` and `link` must diagnose `_price_batch`
before writing an executable when client.o is omitted. The option also requires `--executable`.

The check looks up the remaining imports in the running Mac's already
loaded libSystem and its reexports. It trusts Darwin's dynamic loader.
It cannot establish ABI compatibility, deployment on older systems,
or whether a user intended a different function with the same name.
Cross-host builds retain their existing behavior without the option.

## Transitive callbacks

Run these from this directory with the experimental compiler.

```sh
python3 -B transitive.py "$RATTLE_BIN"
python3 -B transitive.py "$RATTLE_BIN" --library-crates
python3 -B standard.py "$RATTLE_BIN"
```

The first two runs vary whether the helper is a library crate. Two wrappers
can share the same external C symbol. The live wrapper must retain the
symbol even when the other wrapper is removed. Omitting the C definition
must still fail before the linker writes a file.

The third run builds all seven standard library crates. The app passes
21 and 7 from a vector through a helper and C back into Rattle, checking
42 and 14. The unused import has no definition. Apple links the baseline
with dead stripping. Rattle links whole-program O3 with import checks.
Both signed programs must exit with 42 and produce no output.

With `--direct-o3`, the test also requests a whole-program O3
Mach-O object without `--executable`. The object must retain its C
exports and leave `_price_batch` undefined until Apple links the C
client. This case also occurs with [standard library I/O](../M6-zlib/).
