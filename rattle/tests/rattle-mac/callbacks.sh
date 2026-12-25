#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# callbacks.sh WORK: gives C functions of ours to call, in a program that `rattle build` makes in one step, by the
# baseline, by the default for development, and with long calls, or checks that long calls are refused. The default refused it: "a value ... is too large". RATTLE_BIN is the compiler.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
[ $# = 1 ] || { echo "usage: $0 WORK" >&2; exit 2; }
rattle=${RATTLE_BIN:-$(command -v rattle)}
root=$here/../.. runtime=$here/../../compiler/backend/runtime/darwin
mkdir -p "$1"
work=$(cd "$(mktemp -d "$1/callbacks.XXXXXXXX")" && pwd)
for mode in baseline default far; do
  case $mode in
    baseline) options=(--baseline) ;;
    default) options=() ;;
    far) options=(--far-calls) ;;
  esac
  built=0
  "$rattle" build --unproved --threads 1 --target aarch64-macos --crate-name callbacks --library-crates core \
    --output "$work/$mode.o" ${options[@]+"${options[@]}"} "core=$root/library/core/src/lib.rt" \
    "callbacks=$here/callbacks/main.rt,core" < /dev/null 2> "$work/$mode.err" || built=$?
  cat "$work/$mode.err" >&2
  if [ $built != 0 ]; then
    # A compiler with the older ARM64 encoder has only short calls, and has to say so instead of building them.
    [ $mode = far ] && /usr/bin/grep -qF 'error: this compiler has no `--far-calls`' "$work/$mode.err" ||
      { echo "callbacks: FAIL: $mode did not build"; exit 1; }
    echo "callbacks: far passed: refused, as this compiler has the older encoder, with no far calls"
    continue
  fi
  cc -arch arm64 "$work/$mode.o" "$here/callbacks/keeps.c" "$runtime/entry.c" -Wl,-e,_rattle_darwin_main \
    "$runtime/shim.c" "$runtime/threads.c" -o "$work/$mode"
  status=0; "$work/$mode" || status=$?
  [ $status = 0 ] || { echo "callbacks: FAIL: $mode gave $status"; exit 1; }
  # The other generators have only short calls, so `--far-calls` alone has to give the baseline's.
  [ $mode != far ] || python3 -B "$here/call_kinds.py" --far --far-in callbacks "$work/$mode"
  echo "callbacks: $mode passed"
done
