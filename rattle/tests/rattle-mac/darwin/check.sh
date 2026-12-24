#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
wrappers=
for mode in direct proved; do
  args=()
  if [ "$mode" = proved ]; then args+=(--prove); fi
  /opt/homebrew/bin/bash ../../../tools/rattle-mac/build.sh app.crates -o "$work/$mode" "${args[@]}"
  mkdir "$work/$mode.run"
  (cd "$work/$mode.run"
   status=0
   RATTLE_SHIM_LOG=2 perl -e 'alarm 60; exec @ARGV' "$work/$mode" > "$work/$mode.out" 2> "$work/$mode.log" || status=$?
   # process::exit(293) exposes the low byte of the requested code.
   if [ "$status" -ne 37 ]; then
     cat "$work/$mode.log" >&2
     echo "$mode exited with $status, expected 37" >&2
     exit 1
   fi)
  # It reads the direct program's object, so it needn't wait for the library's proof. The rest runs also if it fails.
  if [ "$mode" = direct ]; then
    if python3 -B ../../../tools/arm64-port/M7-darwin/native.py "$work/direct.build/parity.linked.o" --prove; then wrappers=ok; fi
  fi
done
printf 'file ok\nprocess ok\nthread ok\nsocket ok\n' > "$work/expected"
cmp "$work/expected" "$work/direct.out"
cmp "$work/direct.out" "$work/proved.out"
grep -q '^rattle-shim: write(0x1, ' "$work/proved.log"
if grep -q '^rattle-shim: write(0x1, ' "$work/direct.log"; then exit 1; fi
for call in openat unlinkat getpid pipe2 socket bind accept4 connect; do
  grep -q "^rattle-shim: $call(" "$work/proved.log"
  if grep -q "^rattle-shim: $call(" "$work/direct.log"; then exit 1; fi
done
echo "Darwin direct and proved programs agree"
if [ "$wrappers" != ok ]; then
  echo "M7-darwin/native.py failed. What it found is above, before the proof." >&2
  exit 1
fi
