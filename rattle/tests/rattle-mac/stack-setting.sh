#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# stack-setting.sh WORK: what a program's start makes of RATTLE_STACK_BYTES. The setting is a number of bytes in
# decimal digits up to 2^40, and empty is as unset. Anything else ends the program with a message (status 133).
# threads.c took hexadecimal, a sign and leading spaces too, with strtoull: the four such values below are refused
# on purpose. So this isn't for a compiler with the older encoder, whose programs start in threads.c.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
[ $# = 1 ] || { echo "usage: $0 WORK" >&2; exit 2; }
mkdir -p "$1"
work=$(cd "$1" && pwd -P)
"$here/../../tools/rattle-mac/build.sh" "$here/stack-setting.crates" -o "$work/setting" --store "$work/store" > "$work/build.log" 2>&1 ||
  { cat "$work/build.log" >&2; echo 'FAIL: build' >&2; exit 1; }
failed=0
check() {  # STATUS VALUE
  { env "RATTLE_STACK_BYTES=$2" "$work/setting" > "$work/out.txt" 2>&1; } 2> /dev/null
  got=$?
  said=$(cat "$work/out.txt")
  wanted=
  [ "$1" = 0 ] || wanted='rattle start: RATTLE_STACK_BYTES is not a number of bytes up to 2^40'
  if [ "$got" = "$1" ] && [ "$said" = "$wanted" ]; then echo "PASS: '$2'"; else echo "FAIL: '$2': exit $got, $said"; failed=1; fi
}
for value in '' 0 007 1048576 1099511627776; do check 0 "$value"; done
for value in 0x100000 ' 77777' +77777 ' -18446744073709551615'; do check 133 "$value"; done
for value in abc 0x -1 12a '8388608 ' 1099511627777 18446744073709551616; do check 133 "$value"; done
exit $failed
