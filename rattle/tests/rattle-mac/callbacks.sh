#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# callbacks.sh WORK: gives C functions of ours to call, in a program that `rattle build` makes in one step, by the
# baseline and by the default for development. The default refused it: "a value ... is too large". RATTLE_BIN is the compiler.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
[ $# = 1 ] || { echo "usage: $0 WORK" >&2; exit 2; }
rattle=${RATTLE_BIN:-$(command -v rattle)}
root=$here/../.. runtime=$here/../../compiler/backend/runtime/darwin
mkdir -p "$1"
work=$(cd "$(mktemp -d "$1/callbacks.XXXXXXXX")" && pwd)
for mode in baseline default; do
  options=(); [ $mode = default ] || options=(--baseline)
  "$rattle" build --unproved --threads 1 --target aarch64-macos --crate-name callbacks --library-crates core \
    --output "$work/$mode.o" ${options[@]+"${options[@]}"} "core=$root/library/core/src/lib.rt" \
    "callbacks=$here/callbacks/main.rt,core" < /dev/null
  cc -arch arm64 "$work/$mode.o" "$here/callbacks/keeps.c" "$runtime/entry.c" -Wl,-e,_rattle_darwin_main \
    "$runtime/shim.c" "$runtime/threads.c" -o "$work/$mode"
  status=0; "$work/$mode" || status=$?
  [ $status = 0 ] || { echo "callbacks: FAIL: $mode gave $status"; exit 1; }
  echo "callbacks: $mode passed"
done
