#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export OUT_DIR="$work/library output"
testdir=$PWD
mac=$(cd ../../../tools/rattle-mac && pwd)
if "$mac/library.sh" collision collision/src/lib.rt "$work/rejected" 2>"$work/conflict"; then
    echo "reserved symbol was accepted" >&2
    exit 1
fi
grep -Fq 'reserved runtime symbol' "$work/conflict"
test ! -e "$work/rejected"

../../../tools/rattle-mac/library.sh kit ../../../tools/cargo/tests/boundary/rattle/kit/src/lib.rt "$OUT_DIR"
cd "$work"
lib="$OUT_DIR/librattle_build_objects.a"
lipo "$lib" -verify_arch arm64
clang -arch arm64 -Wall -Werror -I"$OUT_DIR" "$testdir/consumer.c" "$lib" -o c-test
"${RUSTC:-rustc}" --edition 2021 "$testdir/consumer.rs" -L "$OUT_DIR" -l static=rattle_build_objects -o rust-test
for consumer in c-test rust-test; do
    perl -e 'alarm 30; exec @ARGV or die $!' "./$consumer"
    echo "$consumer passed"
done

if "$mac/library.sh" kit missing.rt "$OUT_DIR" 2>existing.log; then
    echo "output directory reused" >&2
    exit 1
fi
grep -q 'output already exists' existing.log

if "${RUSTC:-rustc}" --edition 2021 --emit=metadata "$testdir/unsafe.rs" 2>unsafe.log; then
    echo "unproved export called without unsafe" >&2
    exit 1
fi
grep -F 'E0133' unsafe.log | grep -Fq 'kit_count'

for failure in early_return create_failure; do
    flags=(-arch arm64)
    if [ "$failure" = create_failure ]; then
        flags+=(-DNO_THREAD -Dpthread_create=fail_create)
    fi
    clang -Wall -Werror -I"$OUT_DIR" "${flags[@]}" \
        "$mac/library/start.c" "$mac/library/panic.c" "$testdir/failure.c" -o "$failure"
    perl -e 'alarm 10; exec @ARGV or die $!' "./$failure"
    echo "$failure passed"
done

clang -arch arm64 -Wall -Werror -I"$OUT_DIR" "$mac/library/count.c" "$lib" -o count
test "$(./count 'one two  three')" = 3
test "$(./count '')" = 0
echo "count example passed"

# A separate archive shares one runtime between two dependent Rattle crates.
export OUT_DIR="$work/multi output"
"$mac/library.sh" --crates "$testdir/multi/library.crates" "$OUT_DIR"
multi_lib="$OUT_DIR/librattle_build_objects.a"
lipo "$multi_lib" -verify_arch arm64
clang -arch arm64 -Wall -Werror -I"$OUT_DIR" "$testdir/multi/consumer.c" "$multi_lib" -o multi-c
"${RUSTC:-rustc}" --edition 2021 "$testdir/multi/consumer.rs" -L "$OUT_DIR" \
    -l static=rattle_build_objects -o multi-rust
for consumer in multi-c multi-rust; do
    perl -e 'alarm 30; exec @ARGV or die $!' "./$consumer"
    echo "$consumer passed"
done
printf 'top %s std base\n' "$testdir/multi/top/src/lib.rt" >invalid.crates
if "$mac/library.sh" --crates invalid.crates "$work/bad-deps" 2>bad-deps.log; then
    echo "unknown dependency was accepted" >&2
    exit 1
fi
grep -Fq 'top depends on base' bad-deps.log
test ! -e "$work/bad-deps"
echo "missing dependency rejected"

# The same C consumer against a dylib, then two dylibs in one process.
dyn="$work/dynamic output"
"$mac/library.sh" --dynamic kit "$testdir/../../../tools/cargo/tests/boundary/rattle/kit/src/lib.rt" "$dyn"
"$mac/library.sh" --dynamic --crates "$testdir/multi/library.crates" "$work/dynamic multi"
clang -arch arm64 -Wall -Werror -I"$dyn" "$testdir/consumer.c" "$dyn/libkit.dylib" \
    -Wl,-rpath,"$dyn" -o dynamic-c
clang -arch arm64 -Wall -Werror "$testdir/dynamic.c" -o dynamic-load
otool -L dynamic-c | grep -Fq '@rpath/libkit.dylib'
if nm -gUj "$dyn/libkit.dylib" | grep -Ev '^_(kit_.*|rattle_library_init)$'; then
    echo "the dylib exports runtime symbols" >&2
    exit 1
fi
perl -e 'alarm 30; exec @ARGV or die $!' ./dynamic-c
perl -e 'alarm 30; exec @ARGV or die $!' ./dynamic-load "$dyn/libkit.dylib" "$work/dynamic multi/libtop.dylib"
echo "dylibs passed"

# A dylib whose panics can be caught, from C. A trap that is expected ends its child process quietly.
catch="$work/catch output"
"$mac/library.sh" --dynamic --catch-panics panics \
    "$testdir/../../../tools/python/tests/crates/panics/src/lib.rt" "$catch"
clang -arch arm64 -Wall -Wextra -Werror -O2 -I"$catch" "$testdir/catch.c" "$catch/libpanics.dylib" \
    -Wl,-rpath,"$catch" -o catch-test
perl -e 'alarm 120; exec @ARGV or die $!' ./catch-test 2>panics.log
echo "caught panics passed"
if "$mac/library.sh" --catch-panics panics missing.rt "$work/no-dylib" 2>/dev/null; then
    echo "--catch-panics was accepted without --dynamic" >&2
    exit 1
fi
"$testdir/several/check.sh" "$work/several"
echo "several libraries passed"
