# Native O3 on the zlib examples

**Retired.** The M6 experimental builds (`--m6-mir-arm64`, `--m6-native-arm64`) patched the compiler before it had `-O3` for ARM64. It has had it since 5d8158263, so the scripts no longer mean anything and are not checked. What this page asks for needs such a build, so it is a record, not instructions to follow.

From this directory on Apple Silicon, set RATTLE_BIN to a compiler built
with `--m6-native-arm64` and run both commands.

```sh
python3 -B check.py "$RATTLE_BIN"
python3 -B check.py "$RATTLE_BIN" --streams
```

Each run retains its build directory and prints its path first. Both
modes use the unmodified faster codec, all seven standard library crates,
the Darwin runtime and the Apple linker. They compare unproved baseline
and whole-program O3. The reported size counts the Mach-O text section.

* The 18-crate round_trip program checks seven byte strings at levels
  0 through 10. The command line cannot carry embedded zero bytes.
* The 19-crate compress program reads stdin, adding an eighth case with
  all 256 byte values. For each input and level, Python's zlib must
  recover the original bytes from a single complete stream with no
  trailing data. The two builds must also emit identical bytes.
  Levels 0 and 9 must differ on the repetitive input.

Use `--timing` on a quiet machine for six alternating samples after two
warmups. Each sample includes two process launches. The round_trip
program exercises all levels and decompression. The stream test times
compression at level 6. Neither test establishes general speed or a
proof of the generated code.

On 22 December 2026 the archive built from cb431d27b passed 77 round
trips per mode. The text section was 794,548 bytes for baseline and
674,564 bytes for O3. Whole-function selection took only the two
core scatter conversions out of 153 functions. The trace reported
local rewrites in 101 other functions. The test requires evidence of
both paths without pinning the counts.

To repeat validation without rebuilding, replace the compiler argument
with `--recheck /path/to/retained/directory`. Keep `--streams` for the
compress program. The driver checks the entry point, selection trace
and signatures before running both programs again.

The 19-crate compress program exposed a missing hosted link step.
With a live Darwin import, the experimental compiler previously failed
to write a Mach-O object even though direct executable output supported
the same crossing. With a46e8b2f9, Apple linked both objects and
all 88 streams per mode passed twice on 22 December 2026. Text sizes
were 724,884 bytes for baseline and 646,580 for O3. The merged O3
object reported 19 selected bodies, 724 local rewrites by function
and 210 baseline bodies before linking. Six negative controls check
that corrupt, incomplete, concatenated and incorrect output is rejected.
