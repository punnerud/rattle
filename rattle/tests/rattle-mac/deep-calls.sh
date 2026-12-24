#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# deep-calls.sh WORK [BUILD-OPTION]...: 10,000 calls deep, C's sort calls Rattle, which goes 3,000 deep in each of its
# comparisons. The answer has to be right, and a trace-back from the bottom has to find each call through both, with
# short calls and with --far-calls. Only the baseline has far calls and keeps a chain of its own, at x5. With --quick or
# --native-o3 the chain at x29 has to pass C's functions and end. No compiled function may name x29 (frame_pointer.py).
# RATTLE_BIN, STORE and JOBS are those of run.sh.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
[ $# -ge 1 ] || { echo "usage: $0 WORK [BUILD-OPTION]..." >&2; exit 2; }
mkdir -p "$1"
work=$(mktemp -d "$1/deep-calls.XXXXXXXX")
shift
options=(--jobs "${JOBS:-2}" "$@")
[ -z "${STORE:-}" ] || options+=(--store "$STORE")
failed=0
kinds="short far" only=()
case " $* " in *" --quick "* | *" --native-o3 "*) kinds=short only=(--only-c); export ONLY_C=1 ;; esac
for calls in $kinds; do
  far=()
  [ $calls = short ] || far=(--far-calls all)
  "$here/../../tools/rattle-mac/build.sh" "$here/deep-calls.crates" -o "$work/$calls" "${options[@]}" ${far[@]+"${far[@]}"} \
    > "$work/$calls.log" 2>&1 || { tail -40 "$work/$calls.log"; echo "deep-calls: FAIL: $calls wasn't built"; exit 1; }
  status=0
  "$work/$calls" > "$work/$calls.txt" || status=$?
  echo "$calls calls: exit $status"
  [ $status = 0 ] && python3 -B "$here/deep_calls.py" "$work/$calls" ${only[@]+"${only[@]}"} < "$work/$calls.txt" || failed=1
  python3 -B "$here/frame_pointer.py" "$work/$calls" || failed=1
done
[ $failed = 0 ] || { echo "deep-calls.sh: FAIL (the programs are in $work)"; exit 1; }
rm -rf "$work"
echo 'deep-calls.sh: PASS'
