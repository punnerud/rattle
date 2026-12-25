#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# inputs-room.sh WORK: the start's room for the arguments and the environment, above the main stack's top. Nearly the
# most that macOS passes on (1 MiB) arrives whole, and the program may write to it.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
[ $# = 1 ] || { echo "usage: $0 WORK" >&2; exit 2; }
mkdir -p "$1"
work=$(cd "$1" && pwd -P)
"$here/../../tools/rattle-mac/build.sh" "$here/inputs-room.crates" -o "$work/room" --store "$work/store" > "$work/build.log" 2>&1 ||
  { cat "$work/build.log" >&2; echo 'FAIL: build' >&2; exit 1; }
failed=0
check() {  # NAME WANTED GOT
  if [ "$2" = "$3" ]; then echo "PASS: $1"; else echo "FAIL: $1: $3"; failed=1; fi
}
long=$(printf '%0100000d' 0)
check 'no environment' '2 '$((${#work} + 8))' X' "$(env -i "$work/room" abc)"
check 'a megabyte' '11 '$((${#work} + 5 + 500000 + 5 * 100004))' X' \
  "$(env -i "BIG0=$long" "BIG1=$long" "BIG2=$long" "BIG3=$long" "BIG4=$long" "$work/room" "$long" "$long" "$long" "$long" "$long")"
exit $failed
