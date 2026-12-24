#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# call-kinds.sh WORK [baseline|far|mixed|quick|o3]...: builds beside-c.crates, which calls C, is called by it and starts
# threads, with each part of the compiler that writes ARM64 code (all of them unless some are named). In each program,
# calls have to link and returns to be RET (see call_kinds.py), in the runtime's own routines too. `far` is the baseline
# with --far-calls, and `mixed` has that in its own crates but not in the library. Both have to run right. RATTLE_BIN,
# STORE and JOBS are those of run.sh. The compiler has to have the proved encoder, and the proved Quick for quick and o3.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
rattle=$(cd "$here/../.." && pwd)
[ $# -ge 1 ] || { echo "usage: $0 WORK [baseline|far|mixed|quick|o3]..." >&2; exit 2; }
mkdir -p "$1"
work=$(mktemp -d "$1/call-kinds.XXXXXXXX")
shift
[ $# -gt 0 ] || set -- baseline far mixed quick o3
options=(--jobs "${JOBS:-2}")
[ -z "${STORE:-}" ] || options+=(--store "$STORE")

build() {
  local out=$1
  shift
  "$rattle/tools/rattle-mac/build.sh" "$here/beside-c.crates" -o "$work/$out" "${options[@]}" "$@" > "$work/$out.log" 2>&1 \
    || { tail -40 "$work/$out.log"; echo "call-kinds: FAIL: $out wasn't built"; exit 1; }
}

# The others are compared with the baseline's, and O3's with Quick's, since each leaves some functions to those.
build baseline
failed=0
for writer in "$@"; do
  beside=()
  case $writer in
    baseline) ;;
    far | mixed)
      which=all; [ $writer = far ] || which=own
      build $writer --far-calls $which
      beside=(--beside "$work/baseline" --far)
      "$here/beside-c.sh" "$work/$writer" || failed=1 ;;
    quick) [ -e "$work/quick" ] || build quick --quick
      beside=(--beside "$work/baseline") ;;
    o3) [ -e "$work/quick" ] || build quick --quick
      build o3 --native-o3
      beside=(--beside "$work/baseline" --beside "$work/quick") ;;
    *) echo "call-kinds: no writer is named $writer" >&2; exit 2 ;;
  esac
  python3 -B "$here/call_kinds.py" --seen _call_c --seen _enter --seen _spawn ${beside[@]+"${beside[@]}"} "$work/$writer" \
    || failed=1
done
[ $failed = 0 ] || { echo "call-kinds.sh: FAIL (the programs are in $work)"; exit 1; }
rm -rf "$work"
echo 'call-kinds.sh: PASS'
