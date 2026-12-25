#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Compares --unproved-o3 with the baseline on a program that calls C, and checks what it refuses.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
build=$here/../../tools/rattle-mac/build.sh
[ $# = 1 ] || { echo "usage: $0 WORK" >&2; exit 2; }
mkdir -p "$1"
work=$(mktemp -d "$1/unproved-o3.XXXXXXXX")
programs=$here/llvm-c

cat > "$work/expected" <<'END'
narrow -969999
many -975
mix 4
call_back -2
exported -3
imported -7
static -4 -5
libSystem true
variadic 234 256
boxed -874
END
"$build" "$programs/app.crates" -o "$work/baseline"
[ ! -e "$work/baseline.build/llvm" ] || { echo 'FAIL: LLVM without the option' >&2; exit 1; }
# The lowering must not take a proof's facts, even if the environment asks for that.
MIR2LL_FLAGS=--proved "$build" "$programs/app.crates" -o "$work/optimized" --unproved-o3 2>&1 | tee "$work/optimized.log"
for mode in baseline optimized; do
  "$work/$mode" > "$work/$mode.txt"
  diff "$work/expected" "$work/$mode.txt" || { echo "FAIL: $mode" >&2; exit 1; }
done
grep -q '^rattle-mac: unproved: .* no verdict covers it' "$work/optimized.log"
ir=$work/optimized.build/llvm/optimized.ll
grep -q '^define ' "$ir"
if grep -qE ' (nsw|nuw) ' "$ir"; then echo "FAIL: LLVM was told a proof's facts" >&2; exit 1; fi

# Another build takes the library's MIR from the store, and is the same.
"$build" "$programs/app.crates" -o "$work/again/optimized" --unproved-o3 2>&1 | tee "$work/again.log"
grep -q 'phase mir .*(from the store: core os access global alloc heap std)' "$work/again.log"
for file in "$work"/optimized.build/llvm/*.mir "$ir"; do
  cmp "$file" "$work/again/optimized.build/llvm/$(basename "$file")" || { echo 'FAIL: the store changed the build' >&2; exit 1; }
done

refuses() { # MESSAGE CRATES OPTION...
  local message=$1 crates=$2
  shift 2
  if "$build" "$crates" -o "$work/refused" "$@" > "$work/refused.log" 2>&1; then
    echo "FAIL: built with $*" >&2; exit 1
  fi
  grep -qF -- "$message" "$work/refused.log" || { cat "$work/refused.log" >&2; exit 1; }
  [ ! -e "$work/refused" ] || { echo "FAIL: left an executable" >&2; exit 1; }
}
refuses 'a struct or slice by value' "$programs/struct.crates" --unproved-o3
for option in --o3 --prove --quick; do
  refuses 'cannot be combined' "$programs/app.crates" --unproved-o3 $option
done
echo 'PASS: --unproved-o3'
