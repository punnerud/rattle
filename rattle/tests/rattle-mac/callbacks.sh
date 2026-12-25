#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# callbacks.sh [--older-encoder] WORK: gives C functions of ours to call, in a program that `rattle build` makes in one
# step, by the baseline, by the default for development, and with long calls. The default refused it: "a value ... is too
# large". RATTLE_BIN is the compiler. The older ARM64 encoder has no long calls: say --older-encoder for a compiler that
# has it, and building with them then has to be refused with that reason. Without the option they have to build.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
older=0
[ "${1-}" != --older-encoder ] || { older=1; shift; }
[ $# = 1 ] && [ "${1#-}" = "$1" ] || { echo "usage: $0 [--older-encoder] WORK" >&2; exit 2; }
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
  if [ $mode = far ] && [ $older = 1 ]; then
    [ $built != 0 ] && /usr/bin/grep -qF 'error: this compiler has no `--far-calls`' "$work/$mode.err" ||
      { echo "callbacks: FAIL: the older encoder has no long calls, and the compiler did not refuse them as that"; exit 1; }
    echo "callbacks: far passed: refused, as this compiler has the older encoder, with no long calls"
    continue
  fi
  [ $built = 0 ] || { echo "callbacks: FAIL: $mode did not build"; exit 1; }
  cc -arch arm64 "$work/$mode.o" "$here/callbacks/keeps.c" "$runtime/entry.c" -Wl,-e,_rattle_darwin_main \
    "$runtime/shim.c" "$runtime/threads.c" -o "$work/$mode"
  status=0; "$work/$mode" || status=$?
  [ $status = 0 ] || { echo "callbacks: FAIL: $mode gave $status"; exit 1; }
  # The other generators have only short calls, so `--far-calls` alone has to give the baseline's.
  [ $mode != far ] || python3 -B "$here/call_kinds.py" --far --far-in callbacks "$work/$mode"
  echo "callbacks: $mode passed"
done
