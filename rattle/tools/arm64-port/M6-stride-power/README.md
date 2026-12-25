# Power-of-two ARM64 address scaling

**Retired.** The M6 experimental builds (`--m6-mir-arm64`, `--m6-native-arm64`) patched the compiler before it had `-O3` for ARM64. It has had it since 5d8158263, so the scripts no longer mean anything and are not checked. What this page asks for needs such a build, so it is a record, not instructions to follow.

[The staging step](../M6-native/enable-powers.py) runs immediately after
[unit-stride removal](../M6-native/enable-stride.py) in an isolated native
compiler build. It replaces constant setup and multiplication of X3
with one LSL for byte strides 2, 4, 8, 16, 32, 64 and 128. The same
ADDS establishes NZCV and computes the address. X17 is temporary
assembler storage. The staged rule assumes it is dead after address
formation. See [the local instruction checks](../M7-stride-power).

A stride of one still omits the scale operation. Other immediates and
all memory or register operands retain IMUL. Baseline emission keeps
its original instruction sequence. No changes are applied after layout.

Run from the arm64-port directory on Apple Silicon. The control is the
native archive that already removes byte-stride multiplies. The candidate
adds the power-of-two step.

```sh
python3 -B M6-stride-power/check.py /path/to/control /path/to/candidate
```

The fixture uses the small [slice library](../M6-stride/core.rt) and
checks 30 helpers through array reads, slice reads and array writes.
Whole-program and separate-object O3 must each produce exactly 21
shortened helper bodies and nine unchanged controls for 3, 24 and 256
bytes. The comparison covers each body up to RET, allowing the overflow
branch displacement to move. Baseline objects must match byte for byte.
The six executables must return 42. Three separate temporary object
mutations halve the stride, keeping all accesses inside the array. Each
must fail its own check. Use `--work NEW_DIRECTORY` to keep the artifacts.

## Linked assembler

In the 17-crate assembler on Apple Silicon, 240 materialize-and-multiply
sequences followed by ADDS became LSL followed by ADDS. The observed
strides were 4 bytes (66 sites), 8 (137), 32 (4) and 128 (33).
The Apple-linked text section shrank from 714,640 to 713,776 bytes
including alignment. This counts static sites, not executions.
