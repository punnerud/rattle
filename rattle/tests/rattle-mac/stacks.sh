#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# stacks.sh WORK: calls between C and Rattle on each kind of thread, a panic below C, and what happens past the end of
# a stack. Each case has the exit status that it must have: 132 is a panic, 133 our overflow, 138 a guard page.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
[ $# = 1 ] || { echo "usage: $0 WORK" >&2; exit 2; }
mkdir -p "$1"
work=$(cd "$1" && pwd -P)
"$here/../../tools/rattle-mac/build.sh" "$here/stacks.crates" -o "$work/stacks" --store "$work/store" > "$work/build.log" 2>&1 ||
  { cat "$work/build.log" >&2; echo 'FAIL: build' >&2; exit 1; }
# Only the proved encoder's programs have a stack for C beside their own, and promise it 512 KiB.
beside=0
case "$(nm "$work/stacks")" in *_rattle_foreign_borrow*) beside=1 ;; esac
failed=0
while read -r number wanted what; do
  if [ "$number" = 11 ] && [ $beside = 0 ]; then echo "skipped: $what"; continue; fi
  { STACKS_CASE=$number "$work/stacks" > "$work/$number.txt" 2>&1; } 2> /dev/null
  got=$?
  if [ "$got" = "$wanted" ]; then echo "PASS: $what"; else echo "FAIL: $what: exit $got, not $wanted"; failed=1; fi
done <<'END'
1 0 3,200 threads and 1,000 calls deep
2 0 a new thread's room for C
3 132 a panic below C on the main thread
4 132 a panic below C on our thread
5 132 a panic below C on C's thread
6 133 our stack ends below C on the main thread
7 133 our stack ends below C on our thread
8 133 our stack ends below C on C's thread
9 138 one C frame of 64 MiB on our thread
10 138 C goes past the end on our thread
11 0 512 KiB for C on a thread that asked for 1 byte
END
exit $failed
