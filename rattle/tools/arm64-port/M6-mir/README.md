# Whole-program MIR optimization on Apple Silicon

**Retired.** The M6 experimental builds (`--m6-mir-arm64`, `--m6-native-arm64`) patched the compiler before it had `-O3` for ARM64. It has had it since 5d8158263, so the scripts no longer mean anything and are not checked. `build-native.sh` refuses both options. The rest of this page is a record of what was done, not instructions to follow.

Build a separate compiler from the repository root. Set STAGE1B to the
native bootstrap compiler and choose an empty work directory.

```sh
work=$(mktemp -d)
bash rattle/tools/release/build-native.sh --compiler "$STAGE1B" \
  --work "$work" --m6-mir-arm64 --no-bundle
export RATTLE_BIN="$work/dist/rattle-aarch64-macos"
python3 -B rattle/tools/arm64-port/M6-mir/check.py
python3 -B rattle/tools/arm64-port/M6-differential/check.py --backend mir
```

The build stages changes in its source archive. With this compiler,
use `build --unproved --target aarch64-macos -O3 --whole-program --notes`
with the usual crate inputs. The compiler runs the MIR optimizer and
emits an ARM64 Mach-O object with the baseline generator. The note counts
rewrite runs. It does not count changed functions or imply a speedup.

The test checks flag order, rejected modes, architecture and the exported
entry point. It links with Clang and compares exit status and both output
streams against baseline. The second test compares integer results with Rust.

The [O3 machine instruction selector](../M6-o3/) is still separate.
This experiment rejects forced native selection with `--no-fallback`,
profile input, separate compilation and the object and verdict commands
for ARM64 O3. It provides no proof of the optimized program.
