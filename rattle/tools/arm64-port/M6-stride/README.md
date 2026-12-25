# Skip unit scaling in ARM64 O3 addresses

**Retired.** The M6 experimental builds (`--m6-mir-arm64`, `--m6-native-arm64`) patched the compiler before it had `-O3` for ARM64. It has had it since 5d8158263, so the scripts no longer mean anything and are not checked. What this page asks for needs such a build, so it is a record, not instructions to follow.

[The staging patch](../M6-native/enable-stride.py) uses the existing
per-function native O3 switch, currently named `native_bools`. It runs in
a disposable archive before the compiler source hash is generated. The
ordinary source tree and baseline emission remain unchanged.

In `place.rt`, array indexing uses `scale_index` and slice indexing uses
`step_by`. For an immediate byte stride the count is already the offset.
Omitting IMUL removes the materialization of 1 into assembler scratch
register X17 and the multiply of X3 by X17. The base addition still writes
the address and NZCV. No code may rely on the temporary X17 value. A
register or memory operand, including a runtime value of one, still goes
through IMUL. The transformation precedes label resolution and linking.

Run from the arm64-port directory on Apple Silicon. Use a control build
with the same experimental options before enabling unit-stride removal.

```sh
python3 -B M6-stride/staging.py
python3 -B M6-stride/check.py /path/to/control /path/to/candidate
```

The probe supplies only the core language items needed for slice access.
It executes the same array read, slice read and mutable array write in
baseline, whole-program O3 and separate-object O3. Two- and four-byte
reads are controls. Baseline objects must match byte for byte. Every helper must retain the same instructions apart
from the two expected removals and the displacement of its overflow
branch. Three temporary Mach-O mutations force the index to zero and
must produce three distinct failures. Use `--work NEW_DIRECTORY` to keep
the objects. This is a differential test of unproved code generation.
