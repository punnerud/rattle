#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
#
# interpret.sh WORK: what `rattle interpret` does with calls of libSystem's functions. RATTLE_BIN is the compiler. Needs
# bash 4. WORK is made anew, except the library's crates in WORK/library-TARGET, which are kept while their sources and the
# compiler are the same.
#
#   calls      calls the six functions that it has, mostly in ways that fail. This Mac prints the same.
#   missing    a call of any other function stops it, and it names that function. For x86_64-linux it has none of the six.
#   constant   a constant that calls one of the six is refused, by the same message for both targets and for MIR.
set -euo pipefail
work=$(mkdir -p "${1:?usage: interpret.sh WORK}" && cd "$1" && pwd)
rattle=${RATTLE_BIN:?the compiler}
tree=$(cd "$(dirname "$0")/../.." && pwd)
here=$tree/tests/rattle-mac/interpret
library=(core os access global alloc heap std)
declare -A needs=([core]="" [os]=core [access]="core os" [global]=core [alloc]="core global" [heap]="core access os"
  [std]="core access alloc global heap os")

fail() { echo "interpret: FAIL: $*" >&2; exit 1; }

# compile STEP TARGET CRATE ROOT OUT DEPENDENCY...
compile() {
  local step=$1 target=$2 crate=$3 root=$4 out=$5 words=() of=$work/library-$2 it
  shift 5
  for it in "$@"; do words+=(--interface "$of/$it.interface" --codegen-interface "$of/$it.rtc"); done
  "$rattle" "$step" --library-crates "$(IFS=,; echo "${library[*]}")" --crate-name "$crate" --target "$target" "${words[@]}" \
    ${codegen:+--codegen-output "$codegen"} --output "$out" "$root"
}

for target in aarch64-macos x86_64-linux; do
  of=$work/library-$target
  key=$( (cd "$tree/library" && find . -path '*/src/*' -type f -print0 | sort -z | xargs -0 shasum -a 256; shasum -a 256 < "$rattle") | shasum -a 256)
  [ "$(cat "$of/key" 2> /dev/null)" != "$key" ] || continue
  rm -rf "$of"; mkdir "$of"
  for crate in "${library[@]}"; do
    root=$tree/library/$crate/src/lib.rt
    # shellcheck disable=SC2086
    codegen=$of/$crate.rtc compile interface $target "$crate" "$root" "$of/$crate.interface" ${needs[$crate]}
    # shellcheck disable=SC2086
    compile mir $target "$crate" "$root" "$of/$crate.mir" ${needs[$crate]}
  done
  echo "$key" > "$of/key"
done

# interpret NAME TARGET: leaves NAME-TARGET.stdout, .stderr and .outcome
interpret() {
  local at=$work/$1-$2 below=() it
  for it in "${library[@]}"; do below+=("$work/library-$2/$it.mir"); done
  rm -f "$at".*
  compile mir "$2" "$1" "$here/$1.rt" "$at.mir" core std
  "$rattle" interpret --crate-name "$1" --output "$at.outcome" "${below[@]}" "$at.mir" \
    < /dev/null > "$at.stdout" 2> "$at.stderr"
}

# --- calls
echo "calls calls.rt std" > "$work/calls.crates"; cp "$here/calls.rt" "$work/calls.rt"
"$tree/tools/rattle-mac/build.sh" "$work/calls.crates" -o "$work/calls" > "$work/calls.log" 2>&1 || { tail -20 "$work/calls.log"; fail "calls doesn't build"; }
status=0; "$work/calls" < /dev/null > "$work/calls.native" || status=$?
[ $status = 7 ] || fail "calls ended with $status on this Mac"
interpret calls aarch64-macos
[ "$(head -1 "$work/calls-aarch64-macos.outcome")" = "exited with status 7" ] || fail "calls: $(cat "$work/calls-aarch64-macos.outcome")"
diff "$work/calls.native" "$work/calls-aarch64-macos.stdout" || fail "calls prints other answers in the interpreter (>) than on this Mac (<)"

# --- missing
interpret missing aarch64-macos
[ "$(cat "$work/missing-aarch64-macos.stdout")" = w ] || fail "missing didn't write"
grep -qF 'no foreign function `getpid`' "$work/missing-aarch64-macos.outcome" || fail "missing: $(cat "$work/missing-aarch64-macos.outcome")"
interpret missing x86_64-linux
[ ! -s "$work/missing-x86_64-linux.stdout" ] || fail "missing wrote for Linux"
grep -qF 'no foreign function `write`' "$work/missing-x86_64-linux.outcome" || fail "missing: $(cat "$work/missing-x86_64-linux.outcome")"

# --- constant
for target in aarch64-macos x86_64-linux; do
  for step in interface mir; do
    ! compile $step $target constant "$here/constant.rt" "$work/constant.out" core std 2> "$work/constant-$target-$step" || fail "a constant calls write ($step, $target)"
    grep -qF 'only a `const fn` can be called here' "$work/constant-$target-$step" || fail "constant: $(cat "$work/constant-$target-$step")"
  done
done
echo "interpret: PASS"
